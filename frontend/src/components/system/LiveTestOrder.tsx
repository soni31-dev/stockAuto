import { useState } from 'react'
import api from '@/lib/api'
import { getErrorDetail } from '@/lib/utils'
import { useAccounts } from '@/hooks/useAccounts'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'

interface Step {
  step: string
  ok: boolean
  [key: string]: unknown
}

/**
 * Admin only. One real share through the whole cycle at FYERS: buy, fill,
 * stop-loss, cancel it, sell, fill. Every order tagged and journaled.
 */
export default function LiveTestOrder() {
  const { accounts } = useAccounts()
  const [accountId, setAccountId] = useState('')
  const [symbol, setSymbol] = useState('NSE:SBIN-EQ')
  const [typed, setTyped] = useState('')
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState<{ passed: boolean; steps: Step[] } | null>(null)
  const [error, setError] = useState<string | null>(null)

  const short = symbol.replace('NSE:', '').replace('-EQ', '')
  const phrase = `BUY 1 ${short}`
  const account = accountId || accounts[0]?.id || ''

  const run = async () => {
    setRunning(true)
    setError(null)
    setResult(null)
    try {
      const res = await api.post('/api/v1/orders/live-test', {
        account_id: account,
        symbol,
        confirm: typed,
      })
      setResult(res.data)
    } catch (err) {
      setError(getErrorDetail(err) ?? 'Not run')
    } finally {
      setRunning(false)
      setTyped('')
    }
  }

  return (
    <Card className="bg-card border-loss" aria-label="Live test order">
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-medium text-loss">LIVE TEST ORDER (real money)</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <p className="text-muted-foreground">
          Buys 1 share at market on real FYERS, confirms the fill, places its stop-loss and
          confirms it, cancels it, sells the share and confirms that. Needs ALLOW_LIVE_TRADING on
          the server, and the kill switch off. If a step fails, the share is kept as a managed
          position and shown on the dashboard.
        </p>
        <div className="flex flex-wrap gap-3 items-end">
          <label>
            Account
            <select
              value={account}
              onChange={(e) => setAccountId(e.target.value)}
              className="block mt-1 rounded-md border border-border bg-background px-2 py-1"
            >
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>{a.account_name}</option>
              ))}
            </select>
          </label>
          <label>
            Symbol
            <input
              value={symbol}
              onChange={(e) => setSymbol(e.target.value.toUpperCase())}
              className="block mt-1 w-44 rounded-md border border-border bg-background px-2 py-1 font-mono"
            />
          </label>
          <label>
            Type <strong className="font-mono">{phrase}</strong>
            <input
              aria-label="Test order confirmation"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              className="block mt-1 w-44 rounded-md border border-border bg-background px-2 py-1 font-mono"
            />
          </label>
          <Button
            variant="destructive"
            onClick={run}
            disabled={running || !account || typed !== phrase}
          >
            {running ? 'Running… (up to a minute)' : 'Run live test order'}
          </Button>
        </div>
        {error && <p role="alert" className="text-loss">{error}</p>}
        {result && (
          <div>
            <p className={result.passed ? 'text-profit font-bold' : 'text-loss font-bold'}>
              {result.passed ? 'PASSED: the whole order cycle works' : 'FAILED: see the steps, and FYERS'}
            </p>
            <ol className="list-decimal pl-5">
              {result.steps.map((s, i) => (
                <li key={i} className={s.ok ? '' : 'text-loss'}>
                  {s.ok ? '✓' : '✗'} {s.step}
                  {typeof s.tag === 'string' ? ` · tag ${s.tag}` : ''}
                  {typeof s.message === 'string' && !s.ok ? ` · ${s.message}` : ''}
                </li>
              ))}
            </ol>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
