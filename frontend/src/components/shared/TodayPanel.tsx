import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import api from '@/lib/api'
import { usePolling } from '@/hooks/usePolling'
import { formatINR, getErrorDetail, isRateLimited } from '@/lib/utils'
import type { AccountToday } from '@/lib/types'

/** Today's net P&L, loss limit and trades used, per account. */
export default function TodayPanel() {
  const [accounts, setAccounts] = useState<AccountToday[]>([])
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const res = await api.get<{ accounts: AccountToday[] }>('/api/v1/trading-settings/today')
      setAccounts(res.data.accounts)
      setError(null)
    } catch (err) {
      if (!isRateLimited(err)) setError(getErrorDetail(err) ?? "Failed to load today's figures")
    }
  }, [])

  useEffect(() => {
    // Sets state only after the network answers.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    load()
  }, [load])
  usePolling(load, 15_000)

  if (error) return <div role="alert" className="text-sm text-loss">{error}</div>

  return (
    <div className="space-y-3">
      {accounts.map((a) => (
        <div key={a.account_id} className={`border rounded-lg p-4 ${a.halted ? 'border-loss' : 'border-border'}`}>
          {a.halted && (
            <div role="alert" className="mb-3 px-3 py-2 rounded bg-loss/20 text-loss font-bold text-sm">
              Trading stopped for today: {a.halt_reason ?? 'loss limit hit'}
            </div>
          )}
          {!a.pnl_known && (
            <div role="alert" className="mb-3 text-sm text-yellow-400">
              No live price for {a.without_price.map(shortSymbol).join(', ')}: P&L is unknown.
            </div>
          )}
          {a.stopped_symbols.length > 0 && (
            <div className="mb-3 text-sm text-yellow-400">
              Not traded again today (no live price): {a.stopped_symbols.map(shortSymbol).join(', ')}
            </div>
          )}
          {a.settings_missing && (
            <div role="alert" className="mb-3 text-sm text-loss">
              No {a.mode} trading settings, so no new trades will open.{' '}
              <Link to="/trading-settings" className="underline">Set them up</Link>
            </div>
          )}
          <div className="flex flex-wrap items-baseline gap-x-8 gap-y-2">
            <span className="text-sm font-semibold">
              Today · {a.account_name} <span className="text-muted-foreground">({a.mode})</span>
            </span>
            <Figure label="P&L after charges">
              {a.net_pnl === null ? (
                'unknown'
              ) : (
                <span className={a.net_pnl >= 0 ? 'text-profit' : 'text-loss'}>{formatINR(a.net_pnl)}</span>
              )}
            </Figure>
            <Figure label="Charges">{a.charges === null ? 'unknown' : formatINR(a.charges)}</Figure>
            <Figure label="Loss limit used">
              {a.loss_limit_used === null ? 'unknown' : formatINR(a.loss_limit_used)} /{' '}
              {a.loss_limit !== null ? formatINR(a.loss_limit) : '—'}
            </Figure>
            <Figure label="Trades">{a.trades_today} / {a.max_trades ?? '—'}</Figure>
            <Figure label="Open">{a.open_positions} / {a.max_open_positions ?? '—'}</Figure>
          </div>
        </div>
      ))}
    </div>
  )
}

function shortSymbol(symbol: string) {
  return symbol.replace('NSE:', '').replace('-EQ', '')
}

function Figure({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <span className="text-sm">
      <span className="text-muted-foreground">{label}: </span>
      <span className="font-medium">{children}</span>
    </span>
  )
}
