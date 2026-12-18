import { useEffect, useState } from 'react'
import api from '@/lib/api'
import { usePolling } from '@/hooks/usePolling'
import { isRateLimited } from '@/lib/utils'

interface MarketRegimeData {
  regime: 'TRENDING' | 'RANGING' | 'VOLATILE' | 'NEUTRAL'
  direction?: 'BULLISH' | 'BEARISH' | 'NEUTRAL'
  is_confirmed?: boolean
  adx_value: number | null
  vwap_consistency: number | null
  atr_value: number | null
  ema_direction: string
  allowed_patterns?: string[]
  blocked_patterns?: string[]
  last_updated: string | null
}

const REGIME_STYLES: Record<string, string> = {
  TRENDING: 'bg-profit/20 text-profit border-profit/40',
  RANGING: 'bg-yellow-500/20 text-yellow-400 border-yellow-500/40',
  VOLATILE: 'bg-loss/20 text-loss border-loss/40',
  NEUTRAL: 'bg-muted text-muted-foreground border-border',
}

const DIRECTION_STYLES: Record<string, string> = {
  BULLISH: 'text-profit',
  BEARISH: 'text-loss',
  NEUTRAL: 'text-muted-foreground',
}

export default function MarketRegime() {
  const [regime, setRegime] = useState<MarketRegimeData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const fetchRegime = async () => {
    try {
      const res = await api.get<MarketRegimeData>('/api/v1/market-regime')
      setRegime(res.data)
      setError('')
    } catch (err) {
      if (isRateLimited(err)) return
      console.error('Failed to fetch market regime', err)
      setError('Failed to load market regime data')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchRegime()
  }, [])
  usePolling(fetchRegime, 15_000)

  const formatTimestamp = (ts: string) => {
    try {
      return new Date(ts).toLocaleString('en-IN', {
        dateStyle: 'medium',
        timeStyle: 'medium',
      })
    } catch {
      return ts
    }
  }

  if (loading) {
    return <div className="p-6 text-muted-foreground">Loading market regime...</div>
  }

  if (error || !regime) {
    return (
      <div className="p-6">
        <h1 className="text-2xl font-bold mb-4">Market Regime</h1>
        <p className="text-loss">{error || 'No regime data available'}</p>
      </div>
    )
  }

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Market Regime</h1>
          <p className="text-sm text-muted-foreground">Auto-refresh: 15s</p>
        </div>
        {regime.last_updated && (
          <span className="text-sm text-muted-foreground">
            Last updated: {formatTimestamp(regime.last_updated)}
          </span>
        )}
      </div>

      {/* Large Regime Badge + Direction */}
      <div className="flex flex-col md:flex-row items-start md:items-center gap-6">
        <div
          className={`px-8 py-4 rounded-xl border-2 text-center ${
            REGIME_STYLES[regime.regime] || REGIME_STYLES.NEUTRAL
          }`}
        >
          <div className="text-xs uppercase tracking-wider opacity-80 mb-1">Current Regime</div>
          <div className="text-3xl font-bold">{regime.regime}</div>
        </div>

        <div className="flex flex-col gap-2">
          <div className="flex items-center gap-3">
            <span className="text-sm text-muted-foreground">Direction:</span>
            <span className={`text-xl font-bold ${DIRECTION_STYLES[regime.direction || regime.ema_direction || 'NEUTRAL'] || ''}`}>
              {regime.direction || regime.ema_direction || 'NEUTRAL'}
            </span>
            <span className="text-sm text-muted-foreground">(EMA)</span>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-sm text-muted-foreground">Confirmed:</span>
            {regime.is_confirmed ? (
              <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-profit/20 text-profit">
                YES
              </span>
            ) : (
              <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-yellow-500/20 text-yellow-400">
                PENDING
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Metrics Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <MetricCard
          label="ADX Value"
          value={regime.adx_value != null ? regime.adx_value.toFixed(1) : '—'}
          hint={regime.adx_value != null && regime.adx_value >= 25 ? 'Trending' : 'Weak trend'}
          color={regime.adx_value != null && regime.adx_value >= 25 ? 'text-profit' : 'text-yellow-400'}
        />
        <MetricCard
          label="VWAP Consistency"
          value={regime.vwap_consistency != null ? `${(regime.vwap_consistency * 100).toFixed(1)}%` : '—'}
          hint={regime.vwap_consistency != null && regime.vwap_consistency >= 0.7 ? 'High' : 'Low'}
          color={regime.vwap_consistency != null && regime.vwap_consistency >= 0.7 ? 'text-profit' : 'text-muted-foreground'}
        />
        <MetricCard
          label="ATR Value"
          value={regime.atr_value != null ? regime.atr_value.toFixed(2) : '—'}
          hint="Volatility measure"
          color="text-foreground"
        />
        <MetricCard
          label="EMA Direction"
          value={regime.ema_direction}
          hint="Trend direction"
          color={
            regime.ema_direction === 'UP'
              ? 'text-profit'
              : regime.ema_direction === 'DOWN'
              ? 'text-loss'
              : 'text-muted-foreground'
          }
        />
      </div>

      {/* Pattern Filter Impact */}
      <div className="border border-border rounded-lg p-4 space-y-3">
        <h2 className="text-lg font-semibold">Pattern Filter Impact</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <div className="text-xs text-muted-foreground mb-2">Currently Allows</div>
            <div className="flex flex-wrap gap-2">
              {regime.allowed_patterns && regime.allowed_patterns.length > 0 ? (
                regime.allowed_patterns.map((p) => (
                  <span
                    key={p}
                    className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-profit/20 text-profit"
                  >
                    {p}
                  </span>
                ))
              ) : (
                <span className="text-sm text-muted-foreground">None</span>
              )}
            </div>
          </div>
          <div>
            <div className="text-xs text-muted-foreground mb-2">Currently Blocks</div>
            <div className="flex flex-wrap gap-2">
              {regime.blocked_patterns && regime.blocked_patterns.length > 0 ? (
                regime.blocked_patterns.map((p) => (
                  <span
                    key={p}
                    className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-loss/20 text-loss"
                  >
                    {p}
                  </span>
                ))
              ) : (
                <span className="text-sm text-muted-foreground">None</span>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

function MetricCard({
  label,
  value,
  hint,
  color,
}: {
  label: string
  value: string
  hint: string
  color: string
}) {
  return (
    <div className="border border-border rounded-lg p-4">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className={`text-2xl font-bold ${color}`}>{value}</div>
      <div className="text-xs text-muted-foreground mt-1">{hint}</div>
    </div>
  )
}
