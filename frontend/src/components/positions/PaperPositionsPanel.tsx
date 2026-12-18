import { useState, useEffect, useCallback } from 'react'
import { usePolling } from '@/hooks/usePolling'
import { isRateLimited } from '@/lib/utils'
import api from '@/lib/api'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Loader2 } from 'lucide-react'
import { API_BASE_URL } from '@/lib/constants'
import type { PaperPosition, PaperPositionListResponse } from '@/lib/types'
import { PaperStopLoss } from '@/components/positions/StopLossCell'

function formatPrice(value: number | null): string {
  if (value === null || value === undefined) return '-'
  return value.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function formatPnl(value: number | null): string {
  if (value === null || value === undefined) return '-'
  const prefix = value >= 0 ? '+' : ''
  return `${prefix}${value.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

function DirectionBadge({ direction }: { direction: string }) {
  return direction === 'LONG' ? (
    <Badge className="bg-profit/20 text-profit border-profit/30 text-xs">LONG</Badge>
  ) : (
    <Badge className="bg-loss/20 text-loss border-loss/30 text-xs">SHORT</Badge>
  )
}

function ModeBadge({ mode }: { mode: 'paper' | 'live' }) {
  return mode === 'live' ? (
    <Badge className="bg-amber-600/20 text-amber-400 border-amber-600/30 text-xs">LIVE</Badge>
  ) : (
    <Badge className="bg-blue-600/20 text-blue-400 border-blue-600/30 text-xs">PAPER</Badge>
  )
}

interface PaperPositionRowProps {
  position: PaperPosition
}

function PaperPositionRow({ position: p }: PaperPositionRowProps) {
  const pnlColor = p.pnl !== null ? (p.pnl >= 0 ? 'text-profit' : 'text-loss') : ''
  return (
    <tr className="border-b border-border/50 hover:bg-muted/30">
      <td className="px-3 py-2 font-medium">
        <span className="flex items-center gap-1.5">
          {p.symbol}
          <ModeBadge mode="paper" />
        </span>
      </td>
      <td className="px-3 py-2">
        <DirectionBadge direction={p.direction} />
      </td>
      <td className="px-3 py-2 text-right font-mono">{formatPrice(p.entry_price)}</td>
      <td className="px-3 py-2 text-right font-mono">{formatPrice(p.current_price)}</td>
      <td className="px-3 py-2 text-right">{p.quantity}</td>
      <td className={`px-3 py-2 text-right font-mono ${pnlColor}`}>
        {p.pnl === null ? 'unknown' : formatPnl(p.pnl)}
      </td>
      <td className="px-3 py-2 text-right"><PaperStopLoss planned={p.stop_loss} /></td>
      <td className="px-3 py-2 text-center">{p.timeframe}</td>
      <td className="px-3 py-2 text-xs text-muted-foreground">{p.pattern_name ?? '-'}</td>
    </tr>
  )
}

export default function PaperPositionsPanel() {
  const [positions, setPositions] = useState<PaperPosition[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const fetchPositions = useCallback(async () => {
    try {
      const response = await api.get<PaperPositionListResponse>(
        `${API_BASE_URL}/paper-trading/positions?status=OPEN&limit=100`
      )
      setPositions(response.data.positions)
      setError(null)
    } catch (err) {
      if (!isRateLimited(err)) setError('Failed to load paper positions')
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchPositions()
  }, [fetchPositions])
  usePolling(fetchPositions, 30_000)

  if (isLoading) {
    return (
      <Card className="bg-card border-border">
        <CardHeader className="pb-3">
          <CardTitle className="text-lg">Paper Positions</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex items-center justify-center py-8 text-muted-foreground">
            <Loader2 className="h-5 w-5 animate-spin mr-2" />
            Loading paper positions...
          </div>
        </CardContent>
      </Card>
    )
  }

  return (
    <Card className="bg-card border-border">
      <CardHeader className="flex flex-row items-center justify-between pb-3">
        <CardTitle className="text-lg">
          Paper Positions
          {positions.length > 0 && (
            <span className="ml-2 text-sm font-normal text-muted-foreground">
              ({positions.length} open)
            </span>
          )}
        </CardTitle>
        <ModeBadge mode="paper" />
      </CardHeader>
      <CardContent className="p-0">
        {error && (
          <p className="px-4 py-3 text-sm text-loss">{error}</p>
        )}
        {positions.length === 0 ? (
          <div className="text-center py-10 text-muted-foreground">
            No open paper positions
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-muted-foreground">
                  <th className="px-3 py-2 text-left font-medium">Symbol</th>
                  <th className="px-3 py-2 text-left font-medium">Dir</th>
                  <th className="px-3 py-2 text-right font-medium">Entry</th>
                  <th className="px-3 py-2 text-right font-medium">Current</th>
                  <th className="px-3 py-2 text-right font-medium">Qty</th>
                  <th className="px-3 py-2 text-right font-medium">P&amp;L</th>
                  <th className="px-3 py-2 text-right font-medium">Stop-Loss</th>
                  <th className="px-3 py-2 text-center font-medium">TF</th>
                  <th className="px-3 py-2 text-left font-medium">Pattern</th>
                </tr>
              </thead>
              <tbody>
                {positions.map((p) => (
                  <PaperPositionRow key={p.id} position={p} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
