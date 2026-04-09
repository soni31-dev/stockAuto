import { useEffect, useState } from 'react'
import api from '@/lib/api'

interface WatchlistStock {
  symbol: string
  rs_score: number
  liquidity_cr: number
  atr_percent: number
  market_cap_category: string
  composite_score: number
  rank: number
}

interface WatchlistResponse {
  stocks: WatchlistStock[]
  generated_at: string
  universe_size: number
  filter_config: {
    min_rs: number
    min_liquidity_cr: number
    atr_range_min: number
    atr_range_max: number
    market_cap_filter: string[]
  }
}

export default function Watchlist() {
  const [stocks, setStocks] = useState<WatchlistStock[]>([])
  const [generatedAt, setGeneratedAt] = useState('')
  const [universeSize, setUniverseSize] = useState(0)
  const [filterConfig, setFilterConfig] = useState<WatchlistResponse['filter_config'] | null>(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [sortField, setSortField] = useState<keyof WatchlistStock>('composite_score')
  const [sortAsc, setSortAsc] = useState(false)

  const fetchWatchlist = async () => {
    try {
      const res = await api.get<WatchlistResponse>('/api/v1/watchlist')
      const data = res.data
      setStocks(data.stocks || [])
      setGeneratedAt(data.generated_at || '')
      setUniverseSize(data.universe_size || 0)
      setFilterConfig(data.filter_config || null)
    } catch (err) {
      console.error('Failed to fetch watchlist', err)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchWatchlist()
  }, [])

  const handleForceRefresh = async () => {
    setRefreshing(true)
    try {
      await api.post('/api/v1/watchlist/refresh')
      await fetchWatchlist()
    } catch (err) {
      console.error('Failed to refresh watchlist', err)
    } finally {
      setRefreshing(false)
    }
  }

  const handleSort = (field: keyof WatchlistStock) => {
    if (sortField === field) {
      setSortAsc(!sortAsc)
    } else {
      setSortField(field)
      setSortAsc(false)
    }
  }

  const sortedStocks = [...stocks].sort((a, b) => {
    const aVal = a[sortField]
    const bVal = b[sortField]
    if (typeof aVal === 'number' && typeof bVal === 'number') {
      return sortAsc ? aVal - bVal : bVal - aVal
    }
    return sortAsc
      ? String(aVal).localeCompare(String(bVal))
      : String(bVal).localeCompare(String(aVal))
  })

  const formatTimestamp = (ts: string) => {
    try {
      return new Date(ts).toLocaleString('en-IN', {
        dateStyle: 'medium',
        timeStyle: 'short',
      })
    } catch {
      return ts
    }
  }

  const SortHeader = ({
    label,
    field,
    align = 'left',
  }: {
    label: string
    field: keyof WatchlistStock
    align?: 'left' | 'right'
  }) => (
    <th
      className={`px-4 py-2 cursor-pointer hover:text-foreground ${
        align === 'right' ? 'text-right' : 'text-left'
      }`}
      onClick={() => handleSort(field)}
    >
      {label}
      {sortField === field && (
        <span className="ml-1">{sortAsc ? '\u25B2' : '\u25BC'}</span>
      )}
    </th>
  )

  if (loading) {
    return <div className="p-6 text-muted-foreground">Loading watchlist...</div>
  }

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Daily Watchlist</h1>
          <div className="flex items-center gap-4 mt-1">
            {generatedAt && (
              <span className="text-sm text-muted-foreground">
                Generated: {formatTimestamp(generatedAt)}
              </span>
            )}
            <span className="text-sm text-muted-foreground">
              {stocks.length} stocks selected from {universeSize} universe
            </span>
          </div>
        </div>
        <button
          onClick={handleForceRefresh}
          disabled={refreshing}
          className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-sm font-medium hover:bg-primary/80 disabled:opacity-50"
        >
          {refreshing ? 'Refreshing...' : 'Force Refresh'}
        </button>
      </div>

      {/* Filter Thresholds */}
      {filterConfig && (
        <div className="border border-border rounded-lg p-4">
          <h2 className="text-sm font-medium mb-2 text-muted-foreground">Filter Thresholds</h2>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div>
              <div className="text-xs text-muted-foreground">Min RS Score</div>
              <div className="text-sm font-medium">{filterConfig.min_rs}</div>
            </div>
            <div>
              <div className="text-xs text-muted-foreground">Min Liquidity</div>
              <div className="text-sm font-medium">{filterConfig.min_liquidity_cr} Cr</div>
            </div>
            <div>
              <div className="text-xs text-muted-foreground">ATR Range</div>
              <div className="text-sm font-medium">
                {filterConfig.atr_range_min}% - {filterConfig.atr_range_max}%
              </div>
            </div>
            <div>
              <div className="text-xs text-muted-foreground">Market Cap Filter</div>
              <div className="text-sm font-medium">
                {filterConfig.market_cap_filter?.length
                  ? filterConfig.market_cap_filter.join(', ')
                  : 'All'}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Stock Table */}
      <div className="border border-border rounded-lg overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b border-border bg-muted/50">
              <tr>
                <SortHeader label="Symbol" field="symbol" />
                <SortHeader label="RS Score" field="rs_score" align="right" />
                <SortHeader label="Liquidity (Cr)" field="liquidity_cr" align="right" />
                <SortHeader label="ATR%" field="atr_percent" align="right" />
                <SortHeader label="Market Cap" field="market_cap_category" />
                <SortHeader label="Composite Score" field="composite_score" align="right" />
                <SortHeader label="Rank" field="rank" align="right" />
              </tr>
            </thead>
            <tbody>
              {sortedStocks.map((stock) => (
                <tr key={stock.symbol} className="border-b border-border hover:bg-muted/30">
                  <td className="px-4 py-2 font-medium">{stock.symbol}</td>
                  <td className="px-4 py-2 text-right">
                    <span className={stock.rs_score >= 70 ? 'text-profit' : stock.rs_score >= 40 ? 'text-foreground' : 'text-loss'}>
                      {stock.rs_score.toFixed(1)}
                    </span>
                  </td>
                  <td className="px-4 py-2 text-right">{stock.liquidity_cr.toFixed(2)}</td>
                  <td className="px-4 py-2 text-right">{stock.atr_percent.toFixed(2)}%</td>
                  <td className="px-4 py-2">
                    <span
                      className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-medium ${
                        stock.market_cap_category === 'LARGE'
                          ? 'bg-blue-500/20 text-blue-400'
                          : stock.market_cap_category === 'MID'
                          ? 'bg-purple-500/20 text-purple-400'
                          : 'bg-orange-500/20 text-orange-400'
                      }`}
                    >
                      {stock.market_cap_category}
                    </span>
                  </td>
                  <td className="px-4 py-2 text-right font-medium">
                    {stock.composite_score.toFixed(2)}
                  </td>
                  <td className="px-4 py-2 text-right text-muted-foreground">#{stock.rank}</td>
                </tr>
              ))}
              {sortedStocks.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-muted-foreground">
                    No stocks in watchlist. Try running a force refresh.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
