import { useState, useCallback } from 'react'
import { Button } from '@/components/ui/button'
import { ChevronLeft, ChevronRight, ChevronDown, ChevronUp } from 'lucide-react'
import ConfidenceChart from '@/components/positions/ConfidenceChart'
import type { Trade, TradeDetail, ConfidenceBreakdownResponse } from '@/lib/types'

interface TradeTableProps {
  trades: Trade[]
  page: number
  totalPages: number
  totalCount: number
  onPageChange: (page: number) => void
  fetchDetail: (id: number) => Promise<TradeDetail | null>
}

function formatDuration(seconds: number | null): string {
  if (!seconds) return '-'
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  if (h > 0) return `${h}h ${m}m`
  return `${m}m`
}

export default function TradeTable({
  trades,
  page,
  totalPages,
  totalCount,
  onPageChange,
  fetchDetail,
}: TradeTableProps) {
  const [expandedId, setExpandedId] = useState<number | null>(null)
  const [detail, setDetail] = useState<TradeDetail | null>(null)
  const [loadingDetail, setLoadingDetail] = useState(false)

  const toggleExpand = useCallback(
    async (id: number) => {
      if (expandedId === id) {
        setExpandedId(null)
        setDetail(null)
        return
      }
      setExpandedId(id)
      setLoadingDetail(true)
      const d = await fetchDetail(id)
      setDetail(d)
      setLoadingDetail(false)
    },
    [expandedId, fetchDetail]
  )

  const startIdx = (page - 1) * 50 + 1
  const endIdx = Math.min(page * 50, totalCount)

  return (
    <div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-border text-left text-xs text-muted-foreground">
              <th className="py-2 px-2 w-8"></th>
              <th className="py-2 px-2">Date</th>
              <th className="py-2 px-2">Symbol</th>
              <th className="py-2 px-2">Pattern</th>
              <th className="py-2 px-2">TF</th>
              <th className="py-2 px-2 text-right">Entry</th>
              <th className="py-2 px-2 text-right">Exit</th>
              <th className="py-2 px-2 text-right">Gross</th>
              <th className="py-2 px-2 text-right">Charges</th>
              <th className="py-2 px-2 text-right">Net P&L</th>
              <th className="py-2 px-2 text-right">P&L%</th>
              <th className="py-2 px-2 text-right">Conf</th>
              <th className="py-2 px-2">Duration</th>
              <th className="py-2 px-2">Exit Reason</th>
            </tr>
          </thead>
          <tbody>
            {trades.map((trade) => {
              const isExpanded = expandedId === trade.id
              const pnlColor = trade.net_pnl !== null && trade.net_pnl > 0 ? 'text-profit' : 'text-loss'
              const dateStr = trade.closed_at
                ? new Date(trade.closed_at).toLocaleDateString('en-IN', {
                    day: '2-digit',
                    month: 'short',
                    year: 'numeric',
                  })
                : '-'

              return (
                <tr key={trade.id} className="border-b border-border/30">
                  <td colSpan={14} className="p-0">
                    <div
                      className="flex items-center cursor-pointer hover:bg-muted/30 transition-colors"
                      onClick={() => toggleExpand(trade.id)}
                      role="button"
                      tabIndex={0}
                      aria-expanded={isExpanded}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault()
                          toggleExpand(trade.id)
                        }
                      }}
                    >
                      <div className="py-2 px-2 w-8 text-muted-foreground">
                        {isExpanded ? (
                          <ChevronUp className="h-3.5 w-3.5" />
                        ) : (
                          <ChevronDown className="h-3.5 w-3.5" />
                        )}
                      </div>
                      <div className="py-2 px-2 min-w-[100px]">{dateStr}</div>
                      <div className="py-2 px-2 min-w-[80px] font-medium">{trade.symbol}</div>
                      <div className="py-2 px-2 min-w-[120px] text-muted-foreground">
                        {trade.pattern_detected ?? '-'}
                      </div>
                      <div className="py-2 px-2 min-w-[40px]">{trade.timeframe}</div>
                      <div className="py-2 px-2 min-w-[80px] text-right font-mono">
                        {trade.entry_price.toFixed(2)}
                      </div>
                      <div className="py-2 px-2 min-w-[80px] text-right font-mono">
                        {trade.exit_price?.toFixed(2) ?? '-'}
                      </div>
                      <div className="py-2 px-2 min-w-[80px] text-right font-mono">
                        {trade.pnl?.toFixed(2) ?? '-'}
                      </div>
                      <div className="py-2 px-2 min-w-[70px] text-right font-mono text-muted-foreground">
                        {trade.charges?.toFixed(2) ?? '-'}
                      </div>
                      <div className={`py-2 px-2 min-w-[80px] text-right font-mono font-medium ${pnlColor}`}>
                        {trade.net_pnl !== null ? `${trade.net_pnl > 0 ? '+' : ''}${trade.net_pnl.toFixed(2)}` : '-'}
                      </div>
                      <div className={`py-2 px-2 min-w-[60px] text-right font-mono ${pnlColor}`}>
                        {trade.pnl_pct !== null ? `${trade.pnl_pct > 0 ? '+' : ''}${trade.pnl_pct.toFixed(1)}%` : '-'}
                      </div>
                      <div className="py-2 px-2 min-w-[50px] text-right">
                        {trade.confidence_score !== null ? `${trade.confidence_score}%` : '-'}
                      </div>
                      <div className="py-2 px-2 min-w-[60px]">
                        {formatDuration(trade.duration_seconds)}
                      </div>
                      <div className="py-2 px-2 min-w-[80px] text-muted-foreground">
                        {trade.exit_reason ?? '-'}
                      </div>
                    </div>

                    {/* Expanded detail */}
                    <div
                      className="overflow-hidden transition-all duration-300"
                      style={{ maxHeight: isExpanded ? '400px' : '0' }}
                    >
                      {isExpanded && (
                        <div className="px-10 py-4 bg-muted/10 border-t border-border/20">
                          {loadingDetail ? (
                            <p className="text-sm text-muted-foreground">Loading details...</p>
                          ) : detail ? (
                            <div className="grid grid-cols-2 gap-6">
                              <div>
                                <h4 className="text-xs font-medium text-muted-foreground mb-2">
                                  CONFIDENCE BREAKDOWN
                                </h4>
                                {detail.dimension_breakdown ? (
                                  <ConfidenceChart
                                    breakdown={{
                                      position_id: detail.id,
                                      final_score: detail.confidence_score ?? 0,
                                      dimension_breakdown: detail.dimension_breakdown,
                                      dimension_weights: { order_flow: 0.30, ema: 0.20, rsi: 0.15, macd: 0.15, sr_vwap: 0.10, fii_dii: 0.10 },
                                      raw_scores: detail.dimension_breakdown,
                                      dimensions_available: 6,
                                      dimensions_missing: [],
                                      pattern_detected: detail.pattern_detected,
                                      entry_reasoning: detail.entry_reasoning,
                                    } as ConfidenceBreakdownResponse}
                                    isLoading={false}
                                    error={null}
                                  />
                                ) : (
                                  <p className="text-sm text-muted-foreground">No breakdown available</p>
                                )}
                              </div>
                              <div>
                                <h4 className="text-xs font-medium text-muted-foreground mb-2">
                                  ENTRY REASONING
                                </h4>
                                <p className="text-sm text-foreground/80">
                                  {detail.entry_reasoning ?? 'No reasoning recorded'}
                                </p>
                              </div>
                            </div>
                          ) : (
                            <p className="text-sm text-muted-foreground">No details available</p>
                          )}
                        </div>
                      )}
                    </div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      {/* Pagination */}
      {totalCount > 0 && (
        <div className="flex items-center justify-between pt-3 px-1">
          <span className="text-xs text-muted-foreground">
            Showing {startIdx}–{endIdx} of {totalCount} trades
          </span>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => onPageChange(page - 1)}
              disabled={page <= 1}
              className="h-7"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </Button>
            <span className="text-xs text-muted-foreground">
              Page {page} of {totalPages}
            </span>
            <Button
              variant="outline"
              size="sm"
              onClick={() => onPageChange(page + 1)}
              disabled={page >= totalPages}
              className="h-7"
            >
              <ChevronRight className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      )}

      {trades.length === 0 && (
        <div className="text-center py-12 text-muted-foreground text-sm">
          No trades found. Try adjusting date range or clearing filters.
        </div>
      )}
    </div>
  )
}
