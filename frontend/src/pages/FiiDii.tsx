import { useEffect, useState } from 'react'
import api from '@/lib/api'

interface FiiDiiData {
  bias: 'BULLISH' | 'BEARISH' | 'CHOPPY' | 'NEUTRAL'
  confidence_adjustment: number
  confidence_direction: string
  fii_net_today: number
  dii_net_today: number
  fii_net_5day: number
  dii_net_5day: number
  last_scraped: string
  next_scrape: string
}

const BIAS_STYLES: Record<string, string> = {
  BULLISH: 'bg-profit/20 text-profit border-profit/40',
  BEARISH: 'bg-loss/20 text-loss border-loss/40',
  CHOPPY: 'bg-yellow-500/20 text-yellow-400 border-yellow-500/40',
  NEUTRAL: 'bg-muted text-muted-foreground border-border',
}

export default function FiiDii() {
  const [data, setData] = useState<FiiDiiData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const fetchData = async () => {
    try {
      const res = await api.get<FiiDiiData>('/api/v1/fii-dii')
      setData(res.data)
      setError('')
    } catch (err) {
      console.error('Failed to fetch FII/DII data', err)
      setError('Failed to load institutional flow data')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchData()
  }, [])

  const formatCrores = (val: number) => {
    const abs = Math.abs(val)
    const sign = val >= 0 ? '+' : '-'
    return `${sign}${abs.toLocaleString('en-IN', { maximumFractionDigits: 2 })} Cr`
  }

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

  if (loading) {
    return <div className="p-6 text-muted-foreground">Loading FII/DII data...</div>
  }

  if (error || !data) {
    return (
      <div className="p-6">
        <h1 className="text-2xl font-bold mb-4">FII/DII Institutional Flows</h1>
        <p className="text-loss">{error || 'No data available'}</p>
      </div>
    )
  }

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">FII/DII Institutional Flows</h1>
        <div className="text-right">
          {data.last_scraped && (
            <div className="text-sm text-muted-foreground">
              Last scraped: {formatTimestamp(data.last_scraped)}
            </div>
          )}
          <div className="text-sm text-muted-foreground">
            Next scrape: {data.next_scrape || '7:00 PM IST'}
          </div>
        </div>
      </div>

      {/* Bias Badge + Confidence Adjustment */}
      <div className="flex flex-col md:flex-row items-start md:items-center gap-6">
        <div
          className={`px-8 py-4 rounded-xl border-2 text-center ${
            BIAS_STYLES[data.bias] || BIAS_STYLES.NEUTRAL
          }`}
        >
          <div className="text-xs uppercase tracking-wider opacity-80 mb-1">Current Bias</div>
          <div className="text-3xl font-bold">{data.bias}</div>
        </div>

        <div className="border border-border rounded-lg p-4">
          <div className="text-xs text-muted-foreground mb-1">Confidence Adjustment</div>
          <div
            className={`text-xl font-bold ${
              data.confidence_adjustment > 0
                ? 'text-profit'
                : data.confidence_adjustment < 0
                ? 'text-loss'
                : 'text-muted-foreground'
            }`}
          >
            {data.confidence_adjustment > 0
              ? `+${data.confidence_adjustment} points`
              : data.confidence_adjustment < 0
              ? `${data.confidence_adjustment} points`
              : '0 points'}
          </div>
          <div className="text-xs text-muted-foreground mt-1">
            {data.confidence_direction || (data.confidence_adjustment > 0 ? 'for longs' : 'for all')}
          </div>
        </div>
      </div>

      {/* Summary Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <FlowCard
          label="FII Net Today"
          value={data.fii_net_today}
          formatValue={formatCrores}
        />
        <FlowCard
          label="DII Net Today"
          value={data.dii_net_today}
          formatValue={formatCrores}
        />
        <FlowCard
          label="5-Day FII Net"
          value={data.fii_net_5day}
          formatValue={formatCrores}
        />
        <FlowCard
          label="5-Day DII Net"
          value={data.dii_net_5day}
          formatValue={formatCrores}
        />
      </div>
    </div>
  )
}

function FlowCard({
  label,
  value,
  formatValue,
}: {
  label: string
  value: number
  formatValue: (v: number) => string
}) {
  return (
    <div className="border border-border rounded-lg p-4">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div
        className={`text-xl font-bold ${
          value > 0 ? 'text-profit' : value < 0 ? 'text-loss' : 'text-muted-foreground'
        }`}
      >
        {formatValue(value)}
      </div>
    </div>
  )
}
