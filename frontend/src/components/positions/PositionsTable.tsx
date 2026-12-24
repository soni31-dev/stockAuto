import { useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { usePositions } from '@/hooks/usePositions'
import { useConfidenceBreakdown } from '@/hooks/useConfidenceBreakdown'
import ConfidenceChart from '@/components/positions/ConfidenceChart'
import { LiveStopLoss } from '@/components/positions/StopLossCell'
import type { Position } from '@/lib/types'
import type { ConnectionStatus } from '@/hooks/useWebSocket'
// PnlFlash type available from '@/hooks/usePositions' if needed
import { AlertCircle, Wifi, WifiOff, Loader2, ChevronDown } from 'lucide-react'

function formatPrice(value: number | null): string {
  if (value === null || value === undefined) return '-'
  return value.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function formatPnl(value: number | null): string {
  if (value === null || value === undefined) return '-'
  const prefix = value >= 0 ? '+' : ''
  return `${prefix}${value.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

function StatusBadge({ status }: { status: string }) {
  switch (status) {
    case 'OPEN':
    case 'ACTIVE':
      return <Badge className="bg-blue-600/20 text-blue-400 border-blue-600/30">OPEN</Badge>
    case 'PARTIAL_EXIT':
      return <Badge className="bg-amber-600/20 text-amber-400 border-amber-600/30">PARTIAL</Badge>
    case 'CLOSED':
      return <Badge className="bg-gray-600/20 text-gray-400 border-gray-600/30">CLOSED</Badge>
    default:
      return <Badge variant="outline">{status}</Badge>
  }
}

function ConnectionIndicator({ status }: { status: ConnectionStatus }) {
  switch (status) {
    case 'connected':
      return (
        <span className="flex items-center gap-1.5 text-xs text-green-400">
          <Wifi className="h-3 w-3" /> Live
        </span>
      )
    case 'connecting':
      return (
        <span className="flex items-center gap-1.5 text-xs text-yellow-400">
          <Loader2 className="h-3 w-3 animate-spin" /> Connecting...
        </span>
      )
    case 'polling':
      return (
        <span className="flex items-center gap-1.5 text-xs text-amber-400">
          <WifiOff className="h-3 w-3" /> Polling
        </span>
      )
    default:
      return (
        <span className="flex items-center gap-1.5 text-xs text-red-400">
          <WifiOff className="h-3 w-3" /> Disconnected
        </span>
      )
  }
}

function PnlCell({ value, flash }: { value: number | null; flash: 'profit' | 'loss' | null }) {
  if (value === null || value === undefined) return <td className="px-3 py-2 text-right text-muted-foreground">-</td>

  const colorClass = value >= 0 ? 'text-[var(--color-profit)]' : 'text-[var(--color-loss)]'
  const flashClass = flash === 'profit' ? 'flash-profit' : flash === 'loss' ? 'flash-loss' : ''

  return (
    <td className={`px-3 py-2 text-right font-mono ${colorClass} ${flashClass}`}>
      {formatPnl(value)}
    </td>
  )
}

interface ExpandedContentProps {
  position: Position
  breakdown: ReturnType<typeof useConfidenceBreakdown>['breakdown']
  isLoading: boolean
  error: string | null
}

function ExpandedContent({ position, breakdown, isLoading, error }: ExpandedContentProps) {
  return (
    <div className="px-6 py-4 bg-muted/10 border-t border-border/30">
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Entry Details */}
        <div className="space-y-2">
          <h4 className="text-sm font-medium text-muted-foreground">Entry Details</h4>
          <div className="space-y-1 text-sm">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Entry Price</span>
              <span className="font-mono">{formatPrice(position.entry_price)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Direction</span>
              <span>{position.direction}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Timeframe</span>
              <span>{position.timeframe}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Pattern</span>
              <span>{position.pattern_detected ?? '-'}</span>
            </div>
            {breakdown?.entry_reasoning && (
              <div className="pt-2">
                <span className="text-muted-foreground">Reasoning</span>
                <p className="mt-1 text-xs text-muted-foreground/80 leading-relaxed">
                  {breakdown.entry_reasoning}
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Confidence Chart */}
        <div>
          <ConfidenceChart breakdown={breakdown} isLoading={isLoading} error={error} />
        </div>
      </div>
    </div>
  )
}

interface PositionRowProps {
  position: Position
  flash: 'profit' | 'loss' | null
  isExpanded: boolean
  onToggle: () => void
  confidenceData: {
    breakdown: ReturnType<typeof useConfidenceBreakdown>['breakdown']
    isLoading: boolean
    error: string | null
  }
}

function PositionRow({ position: p, flash, isExpanded, onToggle, confidenceData }: PositionRowProps) {
  return (
    <>
      <tr
        className="border-b border-border/50 hover:bg-muted/30 cursor-pointer select-none"
        onClick={onToggle}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            onToggle()
          }
        }}
        tabIndex={0}
        role="row"
        aria-expanded={isExpanded}
      >
        <td className="px-3 py-2 font-medium">
          <span className="flex items-center gap-1.5">
            <ChevronDown
              className={`h-3.5 w-3.5 text-muted-foreground transition-transform duration-300 ${isExpanded ? 'rotate-180' : ''}`}
            />
            {p.symbol}
          </span>
        </td>
        <td className="px-3 py-2 text-right font-mono">{formatPrice(p.entry_price)}</td>
        <td className="px-3 py-2 text-right font-mono">{formatPrice(p.current_price)}</td>
        <td className="px-3 py-2 text-right">{p.quantity}</td>
        <PnlCell value={p.unrealized_pnl} flash={flash} />
        <PnlCell value={p.realized_pnl} flash={null} />
        <td className="px-3 py-2 text-right">
          <LiveStopLoss planned={p.sl_price} live={p.stop_loss_live} orderId={p.stop_loss_order_id} manual={p.stop_loss_manual} type={p.stop_loss_type} limit={p.stop_loss_limit} />
        </td>
        <td className="px-3 py-2 text-right">{p.confidence_score !== null ? `${p.confidence_score.toFixed(1)}%` : '-'}</td>
        <td className="px-3 py-2 text-center">{p.timeframe}</td>
        <td className="px-3 py-2">{p.pattern_detected ?? '-'}</td>
        <td className="px-3 py-2 text-center"><StatusBadge status={p.status} /></td>
      </tr>
      <tr>
        <td colSpan={11} className="p-0">
          <div
            className="overflow-hidden transition-all duration-300"
            style={{ maxHeight: isExpanded ? '500px' : '0px' }}
          >
            {isExpanded && (
              <ExpandedContent
                position={p}
                breakdown={confidenceData.breakdown}
                isLoading={confidenceData.isLoading}
                error={confidenceData.error}
              />
            )}
          </div>
        </td>
      </tr>
    </>
  )
}

export default function PositionsTable() {
  const { positions, outsideOrders, pnlFlashes, isLoading, connectionStatus } = usePositions()
  const [expandedId, setExpandedId] = useState<number | null>(null)
  const { breakdown, isLoading: confidenceLoading, error: confidenceError, fetchBreakdown, clearBreakdown } = useConfidenceBreakdown()

  const toggleExpand = (id: number) => {
    setExpandedId((prev) => {
      if (prev === id) {
        clearBreakdown()
        return null
      }
      fetchBreakdown(id)
      return id
    })
  }

  return (
    <Card className="bg-card border-border">
      <CardHeader className="flex flex-row items-center justify-between pb-3">
        <CardTitle className="text-lg">Positions</CardTitle>
        <ConnectionIndicator status={connectionStatus} />
      </CardHeader>
      <CardContent className="p-0">
        {connectionStatus === 'polling' && (
          <Alert className="mx-4 mb-3 border-amber-600/30 bg-amber-600/10">
            <AlertCircle className="h-4 w-4 text-amber-400" />
            <AlertDescription className="text-amber-400">
              Live updates paused — falling back to polling every 5 seconds.
            </AlertDescription>
          </Alert>
        )}

        {isLoading ? (
          <div className="flex items-center justify-center py-12 text-muted-foreground">
            <Loader2 className="h-5 w-5 animate-spin mr-2" />
            Loading positions...
          </div>
        ) : positions.length === 0 ? (
          <div className="text-center py-12 text-muted-foreground">
            No open positions
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-muted-foreground">
                  <th className="px-3 py-2 text-left font-medium">Symbol</th>
                  <th className="px-3 py-2 text-right font-medium">Entry</th>
                  <th className="px-3 py-2 text-right font-medium">Current</th>
                  <th className="px-3 py-2 text-right font-medium">Qty</th>
                  <th className="px-3 py-2 text-right font-medium">Unrealized P&L</th>
                  <th className="px-3 py-2 text-right font-medium">Realized P&L</th>
                  <th className="px-3 py-2 text-right font-medium">Stop-loss (planned / at FYERS)</th>
                  <th className="px-3 py-2 text-right font-medium">Confidence</th>
                  <th className="px-3 py-2 text-center font-medium">TF</th>
                  <th className="px-3 py-2 text-left font-medium">Pattern</th>
                  <th className="px-3 py-2 text-center font-medium">Status</th>
                </tr>
              </thead>
              <tbody>
                {positions.map((p) => (
                  <PositionRow
                    key={p.id}
                    position={p}
                    flash={pnlFlashes[p.id] ?? null}
                    isExpanded={expandedId === p.id}
                    onToggle={() => toggleExpand(p.id)}
                    confidenceData={{
                      breakdown: expandedId === p.id ? breakdown : null,
                      isLoading: expandedId === p.id ? confidenceLoading : false,
                      error: expandedId === p.id ? confidenceError : null,
                    }}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}

        {outsideOrders.length > 0 && (
          <div className="border-t border-border px-4 py-3 text-sm">
            <p className="mb-1 text-amber-400">Orders at FYERS not placed by this app (left alone)</p>
            {outsideOrders.map((o) => (
              <p key={`${o.account_id}:${o.order_id}`} className="font-mono text-muted-foreground">
                {o.symbol} {o.side} {o.quantity}
                {o.price !== null && ` @ ${formatPrice(o.price)}`} · {o.order_id}
              </p>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
