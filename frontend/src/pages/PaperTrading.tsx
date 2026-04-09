import { useEffect, useState } from 'react'
import api from '@/lib/api'

interface PaperPosition {
  id: string
  symbol: string
  direction: string
  entry_price: number
  current_price: number
  stop_loss: number
  pnl: number
  pnl_percent: number
  confidence_score: number
  pattern_name: string
  status: string
  entry_time: string
  account_id: string
}

interface PaperSummary {
  total_trades: number
  win_rate: number
  total_pnl: number
  max_drawdown: number
  profit_factor: number
  winning_trades: number
  losing_trades: number
}

interface Criterion {
  name: string
  target: string
  current: string
  passed: boolean
}

export default function PaperTrading() {
  const [positions, setPositions] = useState<PaperPosition[]>([])
  const [summary, setSummary] = useState<PaperSummary | null>(null)
  const [criteria, setCriteria] = useState<Criterion[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const fetchData = async () => {
      try {
        const [posRes, sumRes, critRes] = await Promise.all([
          api.get('/api/v1/paper-trading/positions'),
          api.get('/api/v1/paper-trading/summary'),
          api.get('/api/v1/paper-trading/success-criteria'),
        ])
        setPositions(posRes.data.positions || [])
        setSummary(sumRes.data)
        setCriteria(critRes.data.criteria || [])
      } catch (err) {
        console.error('Failed to fetch paper trading data', err)
      } finally {
        setLoading(false)
      }
    }
    fetchData()
    const interval = setInterval(fetchData, 5000)
    return () => clearInterval(interval)
  }, [])

  const allPassed = criteria.length > 0 && criteria.every(c => c.passed)

  if (loading) {
    return <div className="p-6 text-muted-foreground">Loading paper trading data...</div>
  }

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Paper Trading</h1>
        <span className={`px-3 py-1 rounded text-sm font-medium ${
          allPassed ? 'bg-profit/20 text-profit' : 'bg-warning/20 text-warning'
        }`}>
          {allPassed ? 'Ready for Live' : 'Validation In Progress'}
        </span>
      </div>

      {/* Summary Cards */}
      {summary && (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
          <SummaryCard label="Total Trades" value={summary.total_trades ?? 0} />
          <SummaryCard label="Win Rate" value={`${(summary.win_rate ?? 0).toFixed(1)}%`} />
          <SummaryCard
            label="Total P&L"
            value={`₹${(summary.total_pnl ?? 0).toLocaleString('en-IN')}`}
            color={(summary.total_pnl ?? 0) >= 0 ? 'text-profit' : 'text-loss'}
          />
          <SummaryCard label="Max Drawdown" value={`${(summary.max_drawdown ?? 0).toFixed(1)}%`} />
          <SummaryCard label="Profit Factor" value={(summary.profit_factor ?? 0).toFixed(2)} />
          <SummaryCard label="W/L" value={`${summary.winning_trades ?? 0}/${summary.losing_trades ?? 0}`} />
        </div>
      )}

      {/* Success Criteria */}
      <div className="border border-border rounded-lg p-4">
        <h2 className="text-lg font-semibold mb-3">Success Criteria (all must pass for live trading)</h2>
        <div className="space-y-2">
          {criteria.map((c, i) => (
            <div key={i} className="flex items-center justify-between py-2 border-b border-border last:border-0">
              <div className="flex items-center gap-2">
                <span className={c.passed ? 'text-profit' : 'text-loss'}>
                  {c.passed ? '✓' : '✗'}
                </span>
                <span className="text-sm">{c.name}</span>
              </div>
              <div className="flex items-center gap-4 text-sm">
                <span className="text-muted-foreground">Target: {c.target}</span>
                <span className={c.passed ? 'text-profit font-medium' : 'text-loss font-medium'}>
                  Current: {c.current}
                </span>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Open Paper Positions */}
      <div className="border border-border rounded-lg overflow-hidden">
        <div className="px-4 py-3 border-b border-border">
          <h2 className="text-lg font-semibold">Open Positions ({positions.filter(p => p.status === 'OPEN').length})</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b border-border bg-muted/50">
              <tr>
                <th className="text-left px-4 py-2">Symbol</th>
                <th className="text-left px-4 py-2">Direction</th>
                <th className="text-right px-4 py-2">Entry</th>
                <th className="text-right px-4 py-2">Current</th>
                <th className="text-right px-4 py-2">P&L</th>
                <th className="text-right px-4 py-2">SL</th>
                <th className="text-left px-4 py-2">Pattern</th>
                <th className="text-right px-4 py-2">Confidence</th>
              </tr>
            </thead>
            <tbody>
              {positions.filter(p => p.status === 'OPEN').map((p) => (
                <tr key={p.id} className="border-b border-border hover:bg-muted/30">
                  <td className="px-4 py-2 font-medium">{p.symbol}</td>
                  <td className="px-4 py-2">
                    <span className={p.direction === 'LONG' ? 'text-profit' : 'text-loss'}>
                      {p.direction}
                    </span>
                  </td>
                  <td className="px-4 py-2 text-right">{p.entry_price.toFixed(2)}</td>
                  <td className="px-4 py-2 text-right">{p.current_price.toFixed(2)}</td>
                  <td className={`px-4 py-2 text-right font-medium ${p.pnl >= 0 ? 'text-profit' : 'text-loss'}`}>
                    ₹{p.pnl.toFixed(2)}
                  </td>
                  <td className="px-4 py-2 text-right">{p.stop_loss.toFixed(2)}</td>
                  <td className="px-4 py-2">{p.pattern_name}</td>
                  <td className="px-4 py-2 text-right">{p.confidence_score}%</td>
                </tr>
              ))}
              {positions.filter(p => p.status === 'OPEN').length === 0 && (
                <tr><td colSpan={8} className="px-4 py-8 text-center text-muted-foreground">No open paper positions</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

function SummaryCard({ label, value, color }: { label: string; value: string | number; color?: string }) {
  return (
    <div className="border border-border rounded-lg p-3">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className={`text-lg font-bold ${color || ''}`}>{value}</div>
    </div>
  )
}
