import { useCallback, useEffect, useRef, useState } from 'react'
import api from '@/lib/api'
import { usePolling } from '@/hooks/usePolling'
import { isRefreshPaused } from '@/lib/refreshPause'
import { getErrorDetail, isRateLimited } from '@/lib/utils'
import type { PaperScanResult } from '@/lib/types'
import { PaperStopLoss } from '@/components/positions/StopLossCell'

interface PaperPosition {
  id: string
  symbol: string
  direction: string
  entry_price: number
  current_price: number | null // null: no live price
  exit_price?: number
  stop_loss: number
  pnl: number | null // before charges; null: unknown, no live price
  charges: number | null
  net_pnl: number | null
  pnl_percent: number
  confidence_score: number
  pattern_name: string
  status: string
  entry_time: string
  exit_time?: string
  exit_reason?: string
  quantity: number
  invested?: number
  timeframe?: string
}

interface PaperSummary {
  total_trades: number
  open_trades: number
  closed_trades: number
  win_rate: number
  total_pnl: number // after charges
  gross_pnl: number
  total_charges: number
  winning_trades: number
  losing_trades: number
  avg_pnl?: number
}

interface Criterion {
  name: string
  description: string
  threshold: number
  actual: number
  status: string
  unit: string
}

interface CriteriaResponse {
  criteria: Criterion[]
  all_met: boolean
  recommendation: string
}

interface DayRow {
  date: string
  trades: number
  wins: number
  losses: number
  gross_pnl: number
  charges: number
  day_pnl: number // after charges
  cumulative_pnl: number
  pct_of_capital: number | null
}

interface ByDayResponse {
  days: DayRow[]
  count: number
  total_pnl: number
  ending_balance: number | null
  paper_capital: number | null
}

function formatTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString('en-IN', {
      day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false,
    })
  } catch { return iso }
}

function formatCurrency(val: number): string {
  return `₹${val.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
}

export default function PaperTrading() {
  const [openPositions, setOpenPositions] = useState<PaperPosition[]>([])
  const [closedPositions, setClosedPositions] = useState<PaperPosition[]>([])
  const [summary, setSummary] = useState<PaperSummary | null>(null)
  const [criteriaData, setCriteriaData] = useState<CriteriaResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [scanning, setScanning] = useState(false)
  const [scanResult, setScanResult] = useState<PaperScanResult | null>(null)
  const [activeTab, setActiveTab] = useState<'open' | 'closed' | 'daily'>('open')
  const [byDay, setByDay] = useState<ByDayResponse | null>(null)
  const [fromDate, setFromDate] = useState<string>('')
  const [toDate, setToDate] = useState<string>('')
  const [dataError, setDataError] = useState<string | null>(null)

  // A slow answer for old dates must not overwrite the new ones.
  const requestRef = useRef(0)

  const fetchData = useCallback(async () => {
    const request = ++requestRef.current
    try {
      // Build closed-trades URL with optional date filters
      const closedParams = new URLSearchParams({ status: 'CLOSED', limit: '500' })
      if (fromDate) closedParams.set('from_date', fromDate)
      if (toDate) closedParams.set('to_date', toDate)

      const dailyParams = new URLSearchParams()
      if (fromDate) dailyParams.set('from_date', fromDate)
      if (toDate) dailyParams.set('to_date', toDate)

      // If the totals can't be loaded, say so but keep showing the positions.
      let failure: string | null = null
      const optional = <T,>(request: Promise<T>) =>
        request.catch((err) => {
          if (isRateLimited(err)) throw err
          failure = getErrorDetail(err) ?? 'Failed to load paper trading summary'
          return null
        })

      const [openRes, closedRes, sumRes, critRes, dailyRes] = await Promise.all([
        api.get('/api/v1/paper-trading/positions?status=OPEN'),
        api.get(`/api/v1/paper-trading/positions?${closedParams}`),
        optional(api.get('/api/v1/paper-trading/summary')),
        api.get('/api/v1/paper-trading/success-criteria'),
        optional(api.get(`/api/v1/paper-trading/by-day?${dailyParams}`)),
      ])
      if (request !== requestRef.current) return
      setOpenPositions(openRes.data.positions || [])
      setClosedPositions(closedRes.data.positions || [])
      setSummary(sumRes?.data ?? null)
      setCriteriaData(critRes.data)
      setByDay(dailyRes?.data ?? null)
      setDataError(failure)
    } catch (err) {
      // Too many requests: keep what's shown; the banner says it's paused.
      if (!isRateLimited(err)) console.error('Failed to fetch paper trading data', err)
    } finally {
      setLoading(false)
    }
  }, [fromDate, toDate])

  useEffect(() => {
    // Sets state only after the network answers.
    fetchData()
  }, [fetchData])
  usePolling(fetchData, 15_000)

  const criteria = criteriaData?.criteria || []
  const allPassed = criteriaData?.all_met || false

  // Calculate capital invested
  const totalInvested = openPositions.reduce((sum, p) => sum + (p.entry_price || 0) * (p.quantity || 0), 0)
  const pnlUnknown = openPositions.some((p) => p.pnl === null)
  const totalUnrealizedPnl = openPositions.reduce((sum, p) => sum + (p.pnl || 0), 0)

  const runScan = async () => {
    setScanning(true)
    setScanResult(null)
    try {
      await api.post('/api/v1/paper-trading/run-scan')
      const poll = setInterval(async () => {
        if (isRefreshPaused()) return
        try {
          const res = await api.get('/api/v1/paper-trading/scan-status')
          if (!res.data.running) {
            clearInterval(poll)
            setScanResult(res.data.last_result)
            setScanning(false)
          }
        } catch (err) {
          if (isRateLimited(err)) return // try again once refreshing resumes
          clearInterval(poll)
          setScanning(false)
        }
      }, 5000)
    } catch (err) {
      setScanning(false)
      setScanResult({ errors: [getErrorDetail(err) ?? 'Scan failed'] })
    }
  }

  if (loading) {
    return <div className="p-6 text-muted-foreground">Loading paper trading data...</div>
  }

  return (
    <div className="p-6 space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Paper Trading</h1>
          <p className="text-sm text-muted-foreground mt-1">Paper mode — no real orders placed</p>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={runScan}
            disabled={scanning}
            className="px-4 py-2 bg-primary text-white rounded-lg hover:bg-primary/90 disabled:opacity-50 text-sm font-medium"
          >
            {scanning ? 'Scanning...' : 'Run Scan Now'}
          </button>
          <span className={`px-3 py-1 rounded text-sm font-medium ${
            allPassed ? 'bg-profit/20 text-profit' : 'bg-yellow-500/20 text-yellow-400'
          }`}>
            {allPassed ? 'Ready for Live' : 'Validation In Progress'}
          </span>
        </div>
      </div>

      {/* Scan Result Banner */}
      {scanResult && (
        <div className={`border rounded-lg p-3 text-sm ${
          (scanResult.errors?.length ?? 0) > 0 ? 'border-loss/40 bg-loss/10' : 'border-profit/40 bg-profit/10'
        }`}>
          <div className="flex items-center justify-between">
            <span className="font-medium">
              {scanResult.symbols_scanned ?? 0} symbols, {scanResult.patterns_found ?? 0} patterns |{' '}
              <span className="text-profit font-bold">{scanResult.trades_opened ?? 0} new</span>{' '}
              {(scanResult.positions_updated ?? 0) > 0 && <>, {scanResult.positions_updated} updated</>}{' '}
              {(scanResult.positions_closed ?? 0) > 0 && <>, <span className="text-loss">{scanResult.positions_closed} closed</span></>}{' '}
              | {scanResult.trades_skipped ?? 0} skipped
            </span>
            <button onClick={() => setScanResult(null)} className="text-muted-foreground hover:text-foreground">✕</button>
          </div>
          {scanResult.skipped_reasons && scanResult.skipped_reasons.length > 0 && (
            <div className="mt-2 text-xs text-muted-foreground">
              Skipped: {scanResult.skipped_reasons.slice(0, 3).join(' | ')}
              {scanResult.skipped_reasons.length > 3 && ` ... +${scanResult.skipped_reasons.length - 3} more`}
            </div>
          )}
        </div>
      )}

      {dataError && (
        <div role="alert" className="border border-loss text-loss rounded-lg p-3 text-sm">
          {dataError}
        </div>
      )}

      {/* Summary Cards - 2 rows */}
      {summary && (
        <div className="space-y-3">
          <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-7 gap-3">
            <SummaryCard label="Total Trades" value={summary.total_trades ?? 0} />
            <SummaryCard label="Open" value={summary.open_trades ?? openPositions.length} />
            <SummaryCard label="Closed" value={summary.closed_trades ?? 0} />
            <SummaryCard label="Win Rate" value={`${(summary.win_rate ?? 0).toFixed(1)}%`}
              color={(summary.win_rate ?? 0) >= 55 ? 'text-profit' : 'text-loss'} />
            <SummaryCard label="W / L" value={`${summary.winning_trades ?? 0} / ${summary.losing_trades ?? 0}`} />
            <SummaryCard label="Realized P&L (net)" value={formatCurrency(summary.total_pnl ?? 0)}
              subtitle={`${formatCurrency(summary.gross_pnl ?? 0)} gross − ${formatCurrency(summary.total_charges ?? 0)} charges`}
              color={(summary.total_pnl ?? 0) >= 0 ? 'text-profit' : 'text-loss'} />
            <SummaryCard label="Avg P&L/Trade" value={formatCurrency(summary.avg_pnl ?? 0)}
              color={(summary.avg_pnl ?? 0) >= 0 ? 'text-profit' : 'text-loss'} />
          </div>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <SummaryCard label="Capital Invested" value={formatCurrency(totalInvested)}
              subtitle={`across ${openPositions.length} positions`} />
            <SummaryCard label="Unrealized P&L" value={pnlUnknown ? 'unknown' : formatCurrency(totalUnrealizedPnl)}
              subtitle={pnlUnknown ? 'no live prices' : undefined}
              color={pnlUnknown ? undefined : totalUnrealizedPnl >= 0 ? 'text-profit' : 'text-loss'} />
            <SummaryCard label="Total P&L (R+U)" value={pnlUnknown ? 'unknown' : formatCurrency((summary.total_pnl ?? 0) + totalUnrealizedPnl)}
              color={pnlUnknown ? undefined : ((summary.total_pnl ?? 0) + totalUnrealizedPnl) >= 0 ? 'text-profit' : 'text-loss'} />
            <SummaryCard label="Positions" value={`${openPositions.filter(p => p.direction === 'LONG').length}L / ${openPositions.filter(p => p.direction === 'SHORT').length}S`}
              subtitle="Long / Short split" />
          </div>
        </div>
      )}

      {/* Success Criteria */}
      <div className="border border-border rounded-lg p-4">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-lg font-semibold">Success Criteria</h2>
          <span className="text-xs text-muted-foreground">All 5 must pass before live trading</span>
        </div>
        <div className="space-y-1">
          {criteria.map((c, i) => {
            const isPassed = c.status === 'green'
            const isGray = c.status === 'gray'
            return (
              <div key={i} className="flex items-center justify-between py-2.5 px-3 border-b border-border/50 last:border-0 rounded hover:bg-muted/20">
                <div className="flex items-center gap-3">
                  <div className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-bold ${
                    isPassed ? 'bg-profit/20 text-profit' : isGray ? 'bg-muted text-muted-foreground' : 'bg-loss/20 text-loss'
                  }`}>
                    {isPassed ? '✓' : isGray ? '—' : '✗'}
                  </div>
                  <div>
                    <div className="text-sm font-medium">{c.name}</div>
                    <div className="text-xs text-muted-foreground">{c.description}</div>
                  </div>
                </div>
                <div className="flex items-center gap-6 text-sm">
                  <div className="text-right">
                    <div className="text-xs text-muted-foreground">Target</div>
                    <div className="font-medium">{c.threshold}{c.unit}</div>
                  </div>
                  <div className="text-right min-w-[60px]">
                    <div className="text-xs text-muted-foreground">Actual</div>
                    <div className={`font-bold ${isPassed ? 'text-profit' : isGray ? 'text-muted-foreground' : 'text-loss'}`}>
                      {typeof c.actual === 'number' ? c.actual.toFixed(1) : c.actual}{c.unit}
                    </div>
                  </div>
                </div>
              </div>
            )
          })}
        </div>
        {criteriaData?.recommendation && (
          <div className="mt-3 pt-3 border-t border-border">
            <span className="text-xs text-muted-foreground">Recommendation: </span>
            <span className="text-sm">{criteriaData.recommendation}</span>
          </div>
        )}
      </div>

      {/* Positions — Tab Switcher */}
      <div className="border border-border rounded-lg overflow-hidden">
        <div className="flex border-b border-border items-center justify-between">
          <div className="flex">
            <button
              onClick={() => setActiveTab('open')}
              className={`px-6 py-3 text-sm font-medium ${activeTab === 'open' ? 'bg-muted/50 text-foreground border-b-2 border-primary' : 'text-muted-foreground hover:text-foreground'}`}
            >
              Open Positions ({openPositions.length})
            </button>
            <button
              onClick={() => setActiveTab('closed')}
              className={`px-6 py-3 text-sm font-medium ${activeTab === 'closed' ? 'bg-muted/50 text-foreground border-b-2 border-primary' : 'text-muted-foreground hover:text-foreground'}`}
            >
              Closed Trades ({closedPositions.length})
            </button>
            <button
              onClick={() => setActiveTab('daily')}
              className={`px-6 py-3 text-sm font-medium ${activeTab === 'daily' ? 'bg-muted/50 text-foreground border-b-2 border-primary' : 'text-muted-foreground hover:text-foreground'}`}
            >
              Daily P&L ({byDay?.count ?? 0})
            </button>
          </div>
          {/* Date filter — applies to Closed and Daily tabs */}
          {(activeTab === 'closed' || activeTab === 'daily') && (
            <div className="flex items-center gap-2 px-4 text-sm">
              <label className="text-xs text-muted-foreground">From</label>
              <input
                type="date"
                value={fromDate}
                onChange={(e) => setFromDate(e.target.value)}
                className="bg-background border border-border rounded px-2 py-1 text-xs"
              />
              <label className="text-xs text-muted-foreground">To</label>
              <input
                type="date"
                value={toDate}
                onChange={(e) => setToDate(e.target.value)}
                className="bg-background border border-border rounded px-2 py-1 text-xs"
              />
              {(fromDate || toDate) && (
                <button
                  onClick={() => { setFromDate(''); setToDate('') }}
                  className="text-xs text-muted-foreground hover:text-foreground px-2"
                >
                  Clear
                </button>
              )}
            </div>
          )}
        </div>

        {/* Open Positions Table */}
        {activeTab === 'open' && (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="border-b border-border bg-muted/50">
                <tr>
                  <th className="text-left px-3 py-2">Time</th>
                  <th className="text-left px-3 py-2">Symbol</th>
                  <th className="text-left px-3 py-2">Dir</th>
                  <th className="text-right px-3 py-2">Qty</th>
                  <th className="text-right px-3 py-2">Entry</th>
                  <th className="text-right px-3 py-2">Current</th>
                  <th className="text-right px-3 py-2">Invested</th>
                  <th className="text-right px-3 py-2">P&L</th>
                  <th className="text-right px-3 py-2">SL</th>
                  <th className="text-left px-3 py-2">Pattern</th>
                  <th className="text-right px-3 py-2">Conf</th>
                </tr>
              </thead>
              <tbody>
                {openPositions.map((p) => {
                  const invested = (p.entry_price || 0) * (p.quantity || 0)
                  return (
                    <tr key={p.id} className="border-b border-border/50 hover:bg-muted/20">
                      <td className="px-3 py-2 text-xs text-muted-foreground whitespace-nowrap">{formatTime(p.entry_time)}</td>
                      <td className="px-3 py-2 font-medium">{p.symbol?.replace('NSE:', '').replace('-EQ', '')}</td>
                      <td className="px-3 py-2">
                        <span className={`px-1.5 py-0.5 rounded text-xs font-bold ${p.direction === 'LONG' ? 'bg-profit/20 text-profit' : 'bg-loss/20 text-loss'}`}>
                          {p.direction}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-right">{p.quantity || 0}</td>
                      <td className="px-3 py-2 text-right">{p.entry_price?.toFixed(2)}</td>
                      <td className="px-3 py-2 text-right">{p.current_price?.toFixed(2) ?? '—'}</td>
                      <td className="px-3 py-2 text-right text-muted-foreground">{formatCurrency(invested)}</td>
                      <td className={`px-3 py-2 text-right font-bold ${(p.pnl ?? 0) >= 0 ? 'text-profit' : 'text-loss'}`}>
                        {p.pnl === null ? 'unknown' : formatCurrency(p.pnl)}
                      </td>
                      <td className="px-3 py-2 text-right"><PaperStopLoss planned={p.stop_loss} /></td>
                      <td className="px-3 py-2 text-xs">{p.pattern_name}</td>
                      <td className="px-3 py-2 text-right">{p.confidence_score}%</td>
                    </tr>
                  )
                })}
                {openPositions.length === 0 && (
                  <tr><td colSpan={11} className="px-4 py-8 text-center text-muted-foreground">No open positions</td></tr>
                )}
              </tbody>
              {openPositions.length > 0 && (
                <tfoot className="border-t border-border bg-muted/30">
                  <tr className="font-medium">
                    <td colSpan={6} className="px-3 py-2 text-right">Totals:</td>
                    <td className="px-3 py-2 text-right">{formatCurrency(totalInvested)}</td>
                    <td className={`px-3 py-2 text-right font-bold ${totalUnrealizedPnl >= 0 ? 'text-profit' : 'text-loss'}`}>
                      {pnlUnknown ? 'unknown' : formatCurrency(totalUnrealizedPnl)}
                    </td>
                    <td colSpan={3}></td>
                  </tr>
                </tfoot>
              )}
            </table>
          </div>
        )}

        {/* Closed Trades Table */}
        {activeTab === 'closed' && (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="border-b border-border bg-muted/50">
                <tr>
                  <th className="text-left px-3 py-2">Opened</th>
                  <th className="text-left px-3 py-2">Closed</th>
                  <th className="text-left px-3 py-2">Symbol</th>
                  <th className="text-left px-3 py-2">Dir</th>
                  <th className="text-right px-3 py-2">Qty</th>
                  <th className="text-right px-3 py-2">Entry</th>
                  <th className="text-right px-3 py-2">Exit</th>
                  <th className="text-right px-3 py-2">Invested</th>
                  <th className="text-right px-3 py-2">Gross</th>
                  <th className="text-right px-3 py-2">Charges</th>
                  <th className="text-right px-3 py-2">Net P&L</th>
                  <th className="text-left px-3 py-2">Exit Reason</th>
                  <th className="text-left px-3 py-2">Pattern</th>
                  <th className="text-right px-3 py-2">Conf</th>
                </tr>
              </thead>
              <tbody>
                {closedPositions.map((p) => {
                  const invested = (p.entry_price || 0) * (p.quantity || 0)
                  return (
                    <tr key={p.id} className="border-b border-border/50 hover:bg-muted/20">
                      <td className="px-3 py-2 text-xs text-muted-foreground whitespace-nowrap">{formatTime(p.entry_time)}</td>
                      <td className="px-3 py-2 text-xs text-muted-foreground whitespace-nowrap">{formatTime(p.exit_time)}</td>
                      <td className="px-3 py-2 font-medium">{p.symbol?.replace('NSE:', '').replace('-EQ', '')}</td>
                      <td className="px-3 py-2">
                        <span className={`px-1.5 py-0.5 rounded text-xs font-bold ${p.direction === 'LONG' ? 'bg-profit/20 text-profit' : 'bg-loss/20 text-loss'}`}>
                          {p.direction}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-right">{p.quantity || 0}</td>
                      <td className="px-3 py-2 text-right">{p.entry_price?.toFixed(2)}</td>
                      <td className="px-3 py-2 text-right">{p.exit_price?.toFixed(2) || '—'}</td>
                      <td className="px-3 py-2 text-right text-muted-foreground">{formatCurrency(invested)}</td>
                      <td className="px-3 py-2 text-right">{p.pnl?.toFixed(2)}</td>
                      <td className="px-3 py-2 text-right text-muted-foreground">{p.charges?.toFixed(2) ?? '—'}</td>
                      <td className={`px-3 py-2 text-right font-bold ${(p.net_pnl ?? p.pnl ?? 0) >= 0 ? 'text-profit' : 'text-loss'}`}>
                        {(p.net_pnl ?? p.pnl)?.toFixed(2)}
                      </td>
                      <td className="px-3 py-2">
                        <span className={`px-1.5 py-0.5 rounded text-xs ${
                          p.exit_reason === 'STOP_LOSS' ? 'bg-loss/20 text-loss' :
                          p.exit_reason?.startsWith('TARGET_') ? 'bg-profit/20 text-profit' :
                          p.exit_reason === 'PARTIAL_1R' ? 'bg-blue-500/20 text-blue-400' :
                          p.exit_reason === 'AUTO_SQUAREOFF' ? 'bg-yellow-500/20 text-yellow-400' :
                          'bg-muted text-muted-foreground'
                        }`}>
                          {p.exit_reason || '—'}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-xs">{p.pattern_name}</td>
                      <td className="px-3 py-2 text-right">{p.confidence_score}%</td>
                    </tr>
                  )
                })}
                {closedPositions.length === 0 && (
                  <tr><td colSpan={14} className="px-4 py-8 text-center text-muted-foreground">No closed trades yet</td></tr>
                )}
              </tbody>
            </table>
          </div>
        )}

        {/* Daily P&L Tab */}
        {activeTab === 'daily' && byDay && (
          <div>
            <div className="px-4 py-3 border-b border-border bg-muted/30 grid grid-cols-3 gap-4 text-sm">
              <div>
                <div className="text-xs text-muted-foreground">Net P&L (period)</div>
                <div className={`text-lg font-bold ${byDay.total_pnl >= 0 ? 'text-profit' : 'text-loss'}`}>
                  {formatCurrency(byDay.total_pnl)}
                </div>
              </div>
              <div>
                <div className="text-xs text-muted-foreground">Ending Balance</div>
                <div className="text-lg font-bold">{byDay.ending_balance !== null ? formatCurrency(byDay.ending_balance) : '—'}</div>
                <div className="text-xs text-muted-foreground">
                  {byDay.paper_capital !== null && `Started ${formatCurrency(byDay.paper_capital)}`}
                </div>
              </div>
              <div>
                <div className="text-xs text-muted-foreground">Trading days</div>
                <div className="text-lg font-bold">{byDay.count}</div>
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b border-border bg-muted/50">
                  <tr>
                    <th className="text-left px-3 py-2">Date</th>
                    <th className="text-right px-3 py-2">Trades</th>
                    <th className="text-right px-3 py-2">W / L</th>
                    <th className="text-right px-3 py-2">Gross</th>
                    <th className="text-right px-3 py-2">Charges</th>
                    <th className="text-right px-3 py-2">Net P&L</th>
                    <th className="text-right px-3 py-2">% of capital</th>
                    <th className="text-right px-3 py-2">Cumulative P&L</th>
                    <th className="text-right px-3 py-2">Account Balance</th>
                  </tr>
                </thead>
                <tbody>
                  {byDay.days.map((d) => (
                    <tr key={d.date} className="border-b border-border/50 hover:bg-muted/20">
                      <td className="px-3 py-2 font-medium whitespace-nowrap">
                        {new Date(d.date).toLocaleDateString('en-IN', {
                          day: '2-digit', month: 'short', weekday: 'short',
                        })}
                      </td>
                      <td className="px-3 py-2 text-right">{d.trades}</td>
                      <td className="px-3 py-2 text-right">
                        <span className="text-profit">{d.wins}</span>
                        <span className="text-muted-foreground"> / </span>
                        <span className="text-loss">{d.losses}</span>
                      </td>
                      <td className="px-3 py-2 text-right">{formatCurrency(d.gross_pnl)}</td>
                      <td className="px-3 py-2 text-right text-muted-foreground">{formatCurrency(d.charges)}</td>
                      <td className={`px-3 py-2 text-right font-bold ${d.day_pnl >= 0 ? 'text-profit' : 'text-loss'}`}>
                        {formatCurrency(d.day_pnl)}
                      </td>
                      <td className={`px-3 py-2 text-right ${(d.pct_of_capital ?? 0) >= 0 ? 'text-profit' : 'text-loss'}`}>
                        {d.pct_of_capital !== null ? `${d.pct_of_capital >= 0 ? '+' : ''}${d.pct_of_capital.toFixed(2)}%` : '—'}
                      </td>
                      <td className={`px-3 py-2 text-right font-medium ${d.cumulative_pnl >= 0 ? 'text-profit' : 'text-loss'}`}>
                        {formatCurrency(d.cumulative_pnl)}
                      </td>
                      <td className="px-3 py-2 text-right text-muted-foreground">
                        {byDay.paper_capital !== null ? formatCurrency(byDay.paper_capital + d.cumulative_pnl) : '—'}
                      </td>
                    </tr>
                  ))}
                  {byDay.days.length === 0 && (
                    <tr><td colSpan={9} className="px-4 py-8 text-center text-muted-foreground">
                      No trades in selected date range
                    </td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

function SummaryCard({ label, value, color, subtitle }: { label: string; value: string | number; color?: string; subtitle?: string }) {
  return (
    <div className="border border-border rounded-lg p-3">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className={`text-lg font-bold ${color || ''}`}>{value}</div>
      {subtitle && <div className="text-xs text-muted-foreground mt-0.5">{subtitle}</div>}
    </div>
  )
}
