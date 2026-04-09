import { useEffect, useState } from 'react'
import api from '@/lib/api'

interface OrbRange {
  symbol: string
  orb_high: number
  orb_low: number
  range_pct: number
  is_valid: boolean
  breakout_direction?: string
}

export default function OrbRanges() {
  const [ranges, setRanges] = useState<OrbRange[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api.get('/api/v1/orb-ranges')
      .then(res => setRanges(res.data.ranges || []))
      .catch(console.error)
      .finally(() => setLoading(false))
  }, [])

  if (loading) return <div className="p-6 text-muted-foreground">Loading ORB data...</div>

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">ORB Ranges</h1>
        <span className="text-sm text-muted-foreground">Capture window: 9:15 - 9:45 AM IST</span>
      </div>

      <div className="grid grid-cols-3 gap-4">
        <div className="border border-border rounded-lg p-3">
          <div className="text-xs text-muted-foreground">Total Symbols</div>
          <div className="text-lg font-bold">{ranges.length}</div>
        </div>
        <div className="border border-border rounded-lg p-3">
          <div className="text-xs text-muted-foreground">Valid Ranges</div>
          <div className="text-lg font-bold text-profit">{ranges.filter(r => r.is_valid).length}</div>
        </div>
        <div className="border border-border rounded-lg p-3">
          <div className="text-xs text-muted-foreground">Breakouts</div>
          <div className="text-lg font-bold text-primary">{ranges.filter(r => r.breakout_direction).length}</div>
        </div>
      </div>

      <div className="border border-border rounded-lg overflow-hidden">
        <table className="w-full text-sm">
          <thead className="border-b border-border bg-muted/50">
            <tr>
              <th className="text-left px-4 py-2">Symbol</th>
              <th className="text-right px-4 py-2">ORB High</th>
              <th className="text-right px-4 py-2">ORB Low</th>
              <th className="text-right px-4 py-2">Range %</th>
              <th className="text-center px-4 py-2">Valid</th>
              <th className="text-center px-4 py-2">Breakout</th>
            </tr>
          </thead>
          <tbody>
            {ranges.map((r, i) => (
              <tr key={i} className="border-b border-border hover:bg-muted/30">
                <td className="px-4 py-2 font-medium">{r.symbol}</td>
                <td className="px-4 py-2 text-right">{r.orb_high.toFixed(2)}</td>
                <td className="px-4 py-2 text-right">{r.orb_low.toFixed(2)}</td>
                <td className="px-4 py-2 text-right">{r.range_pct.toFixed(2)}%</td>
                <td className="px-4 py-2 text-center">{r.is_valid ? '✓' : '—'}</td>
                <td className="px-4 py-2 text-center">
                  {r.breakout_direction ? (
                    <span className={r.breakout_direction === 'LONG' ? 'text-profit' : 'text-loss'}>
                      {r.breakout_direction}
                    </span>
                  ) : '—'}
                </td>
              </tr>
            ))}
            {ranges.length === 0 && (
              <tr><td colSpan={6} className="px-4 py-8 text-center text-muted-foreground">No ORB ranges captured yet</td></tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="text-xs text-muted-foreground">
        Entry cutoff: 11:00 AM IST — Volume confirmation required for breakout signals
      </div>
    </div>
  )
}
