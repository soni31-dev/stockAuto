import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/card'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs'
import { Loader2, AlertCircle } from 'lucide-react'
import type { BacktestJob } from '@/lib/types'
import { BacktestStatusBadge } from './BacktestStatusBadge'

function formatPnl(value: number): string {
  const sign = value >= 0 ? '+' : ''
  return `${sign}${value.toLocaleString('en-IN')}`
}

interface BacktestResultsProps {
  job: BacktestJob | null
}

export default function BacktestResults({ job }: BacktestResultsProps) {
  if (!job) {
    return (
      <Card>
        <CardContent className="py-12">
          <p className="text-sm text-muted-foreground text-center">
            Select a backtest job or submit a new one to see results
          </p>
        </CardContent>
      </Card>
    )
  }

  const isPending = job.status === 'PENDING' || job.status === 'RUNNING'
  const isFailed = job.status === 'FAILED'
  const r = job.results

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle className="text-base">{job.name}</CardTitle>
          <BacktestStatusBadge status={job.status} />
        </div>
      </CardHeader>
      <CardContent>
        {isPending && (
          <div className="flex flex-col items-center justify-center py-12 gap-3">
            <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
            <p className="text-sm text-muted-foreground">
              {job.status === 'RUNNING' ? 'Backtest running...' : 'Job queued, waiting to start...'}
            </p>
          </div>
        )}

        {isFailed && (
          <div className="flex flex-col items-center justify-center py-12 gap-3">
            <AlertCircle className="h-8 w-8 text-loss" />
            <p className="text-sm text-loss">{job.error_message || 'Backtest failed'}</p>
          </div>
        )}

        {r && job.status === 'COMPLETED' && (() => {
          // Results may be nested under 'overall' or flat at top level
          const o = r.overall || r
          const perPattern = r.per_pattern || r.by_pattern || {}
          const perSymbol = r.per_timeframe || r.by_symbol || {}
          return (
          <Tabs defaultValue="summary">
            <TabsList>
              <TabsTrigger value="summary">Summary</TabsTrigger>
              <TabsTrigger value="equity">Equity Curve</TabsTrigger>
              <TabsTrigger value="patterns">By Pattern</TabsTrigger>
              <TabsTrigger value="symbols">By Symbol</TabsTrigger>
            </TabsList>

            {/* Summary Tab */}
            <TabsContent value="summary">
              <div className="grid grid-cols-2 gap-3 pt-4">
                <MetricCard label="Total Trades" value={String(o.total_trades ?? 0)} />
                <MetricCard
                  label="Win Rate"
                  value={`${(o.win_rate ?? 0).toFixed(1)}%`}
                  color={(o.win_rate ?? 0) >= 50 ? 'text-profit' : 'text-loss'}
                />
                <MetricCard
                  label="Total P&L"
                  value={formatPnl(o.total_pnl ?? 0)}
                  color={(o.total_pnl ?? 0) >= 0 ? 'text-profit' : 'text-loss'}
                />
                <MetricCard label="Avg P&L / Trade" value={formatPnl(o.avg_pnl_per_trade ?? o.avg_pnl ?? 0)} />
                <MetricCard
                  label="Max Drawdown"
                  value={`${(o.max_drawdown_pct ?? o.max_drawdown ?? 0).toFixed(1)}%`}
                  color="text-loss"
                />
                <MetricCard label="Sharpe Ratio" value={(o.sharpe_ratio ?? 0).toFixed(2)} />
                <MetricCard label="Max Consec. Wins" value={String(o.max_consecutive_wins ?? 0)} />
                <MetricCard label="Max Consec. Losses" value={String(o.max_consecutive_losses ?? 0)} />
              </div>
            </TabsContent>

            {/* Equity Curve Tab */}
            <TabsContent value="equity">
              <div className="pt-4">
                {r.equity_curve && r.equity_curve.length > 0 ? (
                  <div className="border border-border rounded-md p-4 h-[300px] flex items-center justify-center text-muted-foreground text-sm">
                    Equity curve: {r.equity_curve.length} data points available.
                  </div>
                ) : (
                  <p className="text-sm text-muted-foreground text-center py-8">
                    No equity curve data available
                  </p>
                )}
              </div>
            </TabsContent>

            {/* By Pattern Tab */}
            <TabsContent value="patterns">
              <div className="pt-4">
                {Object.keys(perPattern).length > 0 ? (
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b border-border text-xs text-muted-foreground">
                        <th className="text-left py-2 px-2">Pattern</th>
                        <th className="text-right py-2 px-2">Trades</th>
                        <th className="text-right py-2 px-2">Win Rate</th>
                        <th className="text-right py-2 px-2">Avg P&L</th>
                        <th className="text-right py-2 px-2">Total P&L</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(perPattern).map(([pattern, ps]: [string, any]) => (
                        <tr key={pattern} className="border-b border-border/50 hover:bg-muted/50">
                          <td className="py-1.5 px-2">{pattern}</td>
                          <td className="text-right py-1.5 px-2">{ps.total_trades ?? ps.trades ?? 0}</td>
                          <td className={`text-right py-1.5 px-2 ${(ps.win_rate ?? 0) >= 50 ? 'text-profit' : 'text-loss'}`}>
                            {(ps.win_rate ?? 0).toFixed(1)}%
                          </td>
                          <td className={`text-right py-1.5 px-2 ${(ps.avg_pnl ?? ps.avg_pnl_per_trade ?? 0) >= 0 ? 'text-profit' : 'text-loss'}`}>
                            {formatPnl(ps.avg_pnl ?? ps.avg_pnl_per_trade ?? 0)}
                          </td>
                          <td className={`text-right py-1.5 px-2 ${(ps.total_pnl ?? 0) >= 0 ? 'text-profit' : 'text-loss'}`}>
                            {formatPnl(ps.total_pnl ?? 0)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <p className="text-sm text-muted-foreground text-center py-8">No pattern statistics available</p>
                )}
              </div>
            </TabsContent>

            {/* By Symbol Tab */}
            <TabsContent value="symbols">
              <div className="pt-4">
                {Object.keys(perSymbol).length > 0 ? (
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b border-border text-xs text-muted-foreground">
                        <th className="text-left py-2 px-2">Symbol</th>
                        <th className="text-right py-2 px-2">Trades</th>
                        <th className="text-right py-2 px-2">Win Rate</th>
                        <th className="text-right py-2 px-2">Avg P&L</th>
                        <th className="text-right py-2 px-2">Total P&L</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(perSymbol).map(([symbol, ss]: [string, any]) => (
                        <tr key={symbol} className="border-b border-border/50 hover:bg-muted/50">
                          <td className="py-1.5 px-2 font-mono">{symbol}</td>
                          <td className="text-right py-1.5 px-2">{ss.total_trades ?? ss.trades ?? 0}</td>
                          <td className={`text-right py-1.5 px-2 ${(ss.win_rate ?? 0) >= 50 ? 'text-profit' : 'text-loss'}`}>
                            {(ss.win_rate ?? 0).toFixed(1)}%
                          </td>
                          <td className={`text-right py-1.5 px-2 ${(ss.avg_pnl ?? ss.avg_pnl_per_trade ?? 0) >= 0 ? 'text-profit' : 'text-loss'}`}>
                            {formatPnl(ss.avg_pnl ?? ss.avg_pnl_per_trade ?? 0)}
                          </td>
                          <td className={`text-right py-1.5 px-2 ${(ss.total_pnl ?? 0) >= 0 ? 'text-profit' : 'text-loss'}`}>
                            {formatPnl(ss.total_pnl ?? 0)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <p className="text-sm text-muted-foreground text-center py-8">No symbol statistics available</p>
                )}
              </div>
            </TabsContent>
          </Tabs>
          )
        })()}
      </CardContent>
    </Card>
  )
}

function MetricCard({
  label,
  value,
  color,
}: {
  label: string
  value: string
  color?: string
}) {
  return (
    <div className="bg-muted/30 rounded-md p-3">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className={`text-lg font-bold ${color || ''}`}>{value}</div>
    </div>
  )
}
