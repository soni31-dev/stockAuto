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

        {r && job.status === 'COMPLETED' && (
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
                <MetricCard label="Total Trades" value={String(r.total_trades)} />
                <MetricCard
                  label="Win Rate"
                  value={`${r.win_rate.toFixed(1)}%`}
                  color={r.win_rate >= 50 ? 'text-profit' : 'text-loss'}
                />
                <MetricCard
                  label="Total P&L"
                  value={formatPnl(r.total_pnl)}
                  color={r.total_pnl >= 0 ? 'text-profit' : 'text-loss'}
                />
                <MetricCard label="Avg P&L / Trade" value={formatPnl(r.avg_pnl)} />
                <MetricCard
                  label="Max Drawdown"
                  value={`${r.max_drawdown_pct.toFixed(1)}%`}
                  color="text-loss"
                />
                <MetricCard label="Sharpe Ratio" value={r.sharpe_ratio.toFixed(2)} />
                <MetricCard label="Max Consec. Wins" value={String(r.max_consecutive_wins)} />
                <MetricCard label="Max Consec. Losses" value={String(r.max_consecutive_losses)} />
              </div>
            </TabsContent>

            {/* Equity Curve Tab */}
            <TabsContent value="equity">
              <div className="pt-4">
                {r.equity_curve && r.equity_curve.length > 0 ? (
                  <div className="border border-border rounded-md p-4 h-[300px] flex items-center justify-center text-muted-foreground text-sm">
                    Equity curve chart will be rendered with Recharts when backtesting engine (Epic 15) provides data.
                    <br />
                    {r.equity_curve.length} data points available.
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
                {r.pattern_stats && r.pattern_stats.length > 0 ? (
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
                      {r.pattern_stats.map((ps) => (
                        <tr key={ps.pattern} className="border-b border-border/50 hover:bg-muted/50">
                          <td className="py-1.5 px-2">{ps.pattern}</td>
                          <td className="text-right py-1.5 px-2">{ps.trades}</td>
                          <td className={`text-right py-1.5 px-2 ${ps.win_rate >= 50 ? 'text-profit' : 'text-loss'}`}>
                            {ps.win_rate.toFixed(1)}%
                          </td>
                          <td className={`text-right py-1.5 px-2 ${ps.avg_pnl >= 0 ? 'text-profit' : 'text-loss'}`}>
                            {formatPnl(ps.avg_pnl)}
                          </td>
                          <td className={`text-right py-1.5 px-2 ${ps.total_pnl >= 0 ? 'text-profit' : 'text-loss'}`}>
                            {formatPnl(ps.total_pnl)}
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
                {r.symbol_stats && r.symbol_stats.length > 0 ? (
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
                      {r.symbol_stats.map((ss) => (
                        <tr key={ss.symbol} className="border-b border-border/50 hover:bg-muted/50">
                          <td className="py-1.5 px-2 font-mono">{ss.symbol}</td>
                          <td className="text-right py-1.5 px-2">{ss.trades}</td>
                          <td className={`text-right py-1.5 px-2 ${ss.win_rate >= 50 ? 'text-profit' : 'text-loss'}`}>
                            {ss.win_rate.toFixed(1)}%
                          </td>
                          <td className={`text-right py-1.5 px-2 ${ss.avg_pnl >= 0 ? 'text-profit' : 'text-loss'}`}>
                            {formatPnl(ss.avg_pnl)}
                          </td>
                          <td className={`text-right py-1.5 px-2 ${ss.total_pnl >= 0 ? 'text-profit' : 'text-loss'}`}>
                            {formatPnl(ss.total_pnl)}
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
        )}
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
