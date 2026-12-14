import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import api from '@/lib/api'
import { usePolling } from '@/hooks/usePolling'
import { getErrorDetail, isRateLimited } from '@/lib/utils'
import type { ConfigParameter, TradingSettingsAccount, TradingSettingsResponse } from '@/lib/types'

interface LiveReadiness {
  allow_live_trading: boolean
  telegram_configured: boolean
}

interface ModeStatus {
  live_trading_enabled: boolean
  live_entry_start: string
  live_entry_end: string
  scan_universe_mode: string
}

export default function ModeBanner() {
  const [status, setStatus] = useState<ModeStatus | null>(null)
  const [toggling, setToggling] = useState(false)
  const [togglingUniverse, setTogglingUniverse] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)
  const [accounts, setAccounts] = useState<TradingSettingsAccount[]>([])
  const [readiness, setReadiness] = useState<LiveReadiness | null>(null)
  const [testing, setTesting] = useState(false)

  // The limits each account would trade live with, and what else live needs.
  useEffect(() => {
    if (!showConfirm) return
    api
      .get<TradingSettingsResponse>('/api/v1/trading-settings')
      .then((res) => setAccounts(res.data.accounts))
      .catch(() => setAccounts([]))
    api
      .get<LiveReadiness>('/api/v1/paper-trading/live-readiness')
      .then((res) => setReadiness(res.data))
      .catch(() => setReadiness(null))
  }, [showConfirm])

  const sendTestAlert = async () => {
    setTesting(true)
    try {
      const res = await api.post<{ delivered: boolean }>('/api/v1/system/alerts/test')
      if (res.data.delivered) toast.success('Test alert sent: check Telegram')
      else toast.error('Test alert NOT delivered: check the Telegram bot token and chat id')
    } catch (e) {
      toast.error(`Test alert not sent: ${getErrorDetail(e) ?? 'request failed'}`)
    } finally {
      setTesting(false)
    }
  }

  const fetchStatus = async () => {
    try {
      const res = await api.get<{ categories?: Record<string, ConfigParameter[]> }>(
        '/api/v1/config'
      )
      const cats = res.data?.categories ?? {}
      const liveParams = cats.live_trading ?? []
      const paperParams = cats.paper_trading ?? []
      const getLive = (name: string): string | undefined =>
        liveParams.find((p: ConfigParameter) => p.parameter_name === name)?.parameter_value
      const getPaper = (name: string): string | undefined =>
        paperParams.find((p: ConfigParameter) => p.parameter_name === name)?.parameter_value
      setStatus({
        live_trading_enabled: getLive('live_trading_enabled') === 'true',
        live_entry_start: getLive('live_entry_start') ?? '09:30',
        live_entry_end: getLive('live_entry_end') ?? '14:45',
        scan_universe_mode: getPaper('scan_universe_mode') ?? '80',
      })
    } catch (err) {
      if (!isRateLimited(err)) setStatus(null)
    }
  }

  useEffect(() => {
    fetchStatus()
  }, [])
  usePolling(fetchStatus, 30_000)

  const handleToggleLive = async () => {
    setToggling(true)
    setShowConfirm(false)
    try {
      await api.post('/api/v1/paper-trading/toggle-live',
        status?.live_trading_enabled ? {} : { confirm: 'ENABLE LIVE TRADING' })
      await fetchStatus()
    } catch (e) {
      toast.error(`Trading mode not changed: ${getErrorDetail(e) ?? 'request failed'}`)
    } finally {
      setToggling(false)
    }
  }

  const handleToggleUniverse = async () => {
    setTogglingUniverse(true)
    try {
      await api.post('/api/v1/paper-trading/toggle-universe')
      await fetchStatus()
    } catch (e) {
      toast.error(`Scan universe not changed: ${getErrorDetail(e) ?? 'request failed'}`)
    } finally {
      setTogglingUniverse(false)
    }
  }

  const isLive = status?.live_trading_enabled ?? false
  const isMidcapOnly = status?.scan_universe_mode === '30'

  return (
    <>
      {/* Confirmation modal for going LIVE */}
      {showConfirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
          <div className="bg-gray-900 border border-red-500 rounded-xl p-6 max-w-md w-full mx-4 shadow-2xl">
            <h2 className="text-red-400 font-bold text-lg mb-2">⚠ Enable LIVE Trading?</h2>
            <p className="text-gray-300 text-sm mb-4">
              Real broker orders will be placed on <strong>all authenticated accounts</strong>.
              Real money is at risk. Confirm only if the system has been validated.
            </p>
            <div className="text-xs text-gray-400 mb-4 space-y-1">
              {accounts.map((a) => (
                <div key={a.account_id}>
                  <strong>{a.account_name}</strong>:{' '}
                  {a.live
                    ? `₹${a.live.total_capital.toLocaleString('en-IN')} capital, max ₹${a.live.max_capital_per_trade.toLocaleString('en-IN')}/trade, loss limit ₹${a.live.daily_loss_limit.toLocaleString('en-IN')}/day`
                    : 'no live settings, so it will not trade'}
                </div>
              ))}
              <div>Trading window: {status?.live_entry_start}–{status?.live_entry_end} IST</div>
            </div>
            <div className="text-xs mb-4 space-y-1 border-t border-gray-700 pt-3">
              <div className={readiness?.allow_live_trading ? 'text-green-400' : 'text-red-400'}>
                Server master switch ALLOW_LIVE_TRADING:{' '}
                <strong>{readiness ? (readiness.allow_live_trading ? 'ON' : 'OFF') : '?'}</strong>
                {readiness && !readiness.allow_live_trading && ' (set it in the server .env first)'}
              </div>
              <div className={readiness?.telegram_configured ? 'text-gray-300' : 'text-red-400'}>
                Telegram: {readiness?.telegram_configured ? 'configured' : 'NOT configured'}.
                Going live first sends a Telegram message, and is refused if it can't.
              </div>
              <button
                onClick={sendTestAlert}
                disabled={testing}
                className="px-3 py-1 rounded-md bg-gray-700 text-gray-100 hover:bg-gray-600 disabled:opacity-40"
              >
                {testing ? 'Sending…' : 'Send test alert'}
              </button>
            </div>
            <div className="flex gap-3">
              <button
                onClick={() => setShowConfirm(false)}
                className="flex-1 px-4 py-2 rounded-lg bg-gray-700 text-gray-200 hover:bg-gray-600 text-sm font-medium"
              >
                Cancel
              </button>
              <button
                onClick={handleToggleLive}
                disabled={readiness !== null && !readiness.allow_live_trading}
                className="flex-1 px-4 py-2 rounded-lg bg-red-600 text-white hover:bg-red-700 text-sm font-bold disabled:opacity-40"
              >
                Yes, Go LIVE
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Universe toggle bar — always visible above the mode banner */}
      <div className="bg-gray-900 border-b border-gray-700/50 px-4 py-1 text-xs">
        <div className="flex items-center justify-end gap-3 max-w-7xl mx-auto">
          <span className="text-gray-400">Scan universe:</span>
          <span className={isMidcapOnly ? 'text-gray-500' : 'text-blue-300 font-medium'}>
            80 stocks (Nifty 50 + F&O)
          </span>
          {/* Toggle switch */}
          <button
            onClick={handleToggleUniverse}
            disabled={togglingUniverse || !status}
            className={`relative inline-flex h-5 w-9 items-center rounded-full transition-colors disabled:opacity-40 ${
              isMidcapOnly ? 'bg-amber-500' : 'bg-gray-600'
            }`}
            title={isMidcapOnly ? 'Switch to 80 stocks' : 'Switch to 30 F&O mid-caps only'}
          >
            <span
              className={`inline-block h-3.5 w-3.5 transform rounded-full bg-white transition-transform ${
                isMidcapOnly ? 'translate-x-4' : 'translate-x-1'
              }`}
            />
          </button>
          <span className={isMidcapOnly ? 'text-amber-300 font-medium' : 'text-gray-500'}>
            30 stocks (F&O mid-caps)
          </span>
        </div>
      </div>

      {/* Live / Paper mode banner */}
      {!isLive ? (
        <div className="bg-blue-500/10 border-b border-blue-500/30 px-4 py-1.5 text-xs">
          <div className="flex items-center justify-between max-w-7xl mx-auto">
            <div className="flex items-center gap-2">
              <span className="px-1.5 py-0.5 rounded bg-blue-500/30 text-blue-300 font-bold tracking-wide">
                PAPER
              </span>
              <span className="text-blue-300/80">
                Simulated fills only — no real orders placed.
              </span>
            </div>
            <button
              onClick={() => setShowConfirm(true)}
              disabled={toggling || !status}
              className="px-3 py-1 rounded text-xs font-semibold bg-gray-700 text-gray-300 hover:bg-gray-600 disabled:opacity-40 transition-colors"
            >
              {toggling ? 'Switching…' : 'Switch to LIVE'}
            </button>
          </div>
        </div>
      ) : (
        <div className="bg-red-600/20 border-b-2 border-red-500 px-4 py-2">
          <div className="flex items-center justify-between max-w-7xl mx-auto">
            <div className="flex items-center gap-3 text-sm">
              <span className="px-2 py-0.5 rounded bg-red-600 text-white font-extrabold tracking-wider animate-pulse">
                ⚠ LIVE
              </span>
              <span className="font-bold text-red-200">REAL MONEY</span>
              {status && (
                <span className="text-xs text-red-200/80 hidden md:inline">
                  | {status.live_entry_start}–{status.live_entry_end} IST
                </span>
              )}
            </div>
            <button
              onClick={handleToggleLive}
              disabled={toggling}
              className="px-3 py-1 rounded text-xs font-bold bg-gray-800 text-red-300 hover:bg-gray-700 border border-red-500 disabled:opacity-40 transition-colors"
            >
              {toggling ? 'Switching…' : 'Switch to PAPER'}
            </button>
          </div>
        </div>
      )}
    </>
  )
}
