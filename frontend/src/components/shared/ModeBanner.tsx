import { useEffect, useState } from 'react'
import api from '@/lib/api'

interface ModeStatus {
  live_trading_enabled: boolean
  live_max_position_value: number
  live_daily_loss_cap: number
  live_min_confidence: number
  live_entry_start: string
  live_entry_end: string
}

export default function ModeBanner() {
  const [status, setStatus] = useState<ModeStatus | null>(null)
  const [toggling, setToggling] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)

  const fetchStatus = async () => {
    try {
      const res = await api.get('/api/v1/config?category=live_trading')
      const params = res.data?.categories?.live_trading ?? []
      const get = (name: string): string | undefined =>
        params.find((p: any) => p.parameter_name === name)?.parameter_value
      setStatus({
        live_trading_enabled: get('live_trading_enabled') === 'true',
        live_max_position_value: parseFloat(get('live_max_position_value') ?? '0'),
        live_daily_loss_cap: parseFloat(get('live_daily_loss_cap') ?? '0'),
        live_min_confidence: parseInt(get('live_min_confidence') ?? '65'),
        live_entry_start: get('live_entry_start') ?? '09:30',
        live_entry_end: get('live_entry_end') ?? '14:45',
      })
    } catch {
      setStatus(null)
    }
  }

  useEffect(() => {
    fetchStatus()
    const id = setInterval(fetchStatus, 30000)
    return () => clearInterval(id)
  }, [])

  const handleToggle = async () => {
    setToggling(true)
    setShowConfirm(false)
    try {
      await api.post('/api/v1/paper-trading/toggle-live')
      await fetchStatus()
    } catch (e) {
      console.error('Toggle failed', e)
    } finally {
      setToggling(false)
    }
  }

  const isLive = status?.live_trading_enabled ?? false

  return (
    <>
      {/* Confirmation modal */}
      {showConfirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
          <div className="bg-gray-900 border border-red-500 rounded-xl p-6 max-w-md w-full mx-4 shadow-2xl">
            <h2 className="text-red-400 font-bold text-lg mb-2">⚠ Enable LIVE Trading?</h2>
            <p className="text-gray-300 text-sm mb-4">
              Real broker orders will be placed on <strong>all authenticated accounts</strong>.
              Real money is at risk. Confirm only if the system has been validated.
            </p>
            <div className="text-xs text-gray-400 mb-4 space-y-1">
              <div>Max per trade: ₹{(status?.live_max_position_value ?? 0).toLocaleString('en-IN')}</div>
              <div>Daily loss cap: ₹{(status?.live_daily_loss_cap ?? 0).toLocaleString('en-IN')}</div>
              <div>Min confidence: {status?.live_min_confidence}%</div>
              <div>Trading window: {status?.live_entry_start}–{status?.live_entry_end} IST</div>
            </div>
            <div className="flex gap-3">
              <button
                onClick={() => setShowConfirm(false)}
                className="flex-1 px-4 py-2 rounded-lg bg-gray-700 text-gray-200 hover:bg-gray-600 text-sm font-medium"
              >
                Cancel
              </button>
              <button
                onClick={handleToggle}
                className="flex-1 px-4 py-2 rounded-lg bg-red-600 text-white hover:bg-red-700 text-sm font-bold"
              >
                Yes, Go LIVE
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Banner */}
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
                  | Max ₹{status.live_max_position_value.toLocaleString('en-IN')}/trade
                  | Loss cap ₹{status.live_daily_loss_cap.toLocaleString('en-IN')}
                  | Min conf {status.live_min_confidence}%
                  | {status.live_entry_start}–{status.live_entry_end} IST
                </span>
              )}
            </div>
            <button
              onClick={handleToggle}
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
