import { useEffect, useState } from 'react'
import api from '@/lib/api'

interface ModeStatus {
  live_trading_enabled: boolean
  live_max_position_value: number
  live_daily_loss_cap: number
  live_min_confidence: number
  live_entry_start: string
  live_entry_end: string
}

/**
 * Site-wide mode banner. Shows whether the system is in PAPER or LIVE mode.
 *
 * - PAPER (default): subtle, informational.
 * - LIVE: loud, red, with key risk parameters visible.
 *
 * Pulls live_trading_enabled from system_config every 30 seconds. Updates
 * when an operator toggles the flag in the Configuration > Live Trading tab.
 */
export default function ModeBanner() {
  const [status, setStatus] = useState<ModeStatus | null>(null)

  useEffect(() => {
    const fetchStatus = async () => {
      try {
        const res = await api.get('/api/v1/config?category=live_trading')
        const params = res.data?.categories?.live_trading ?? []
        const get = (name: string): string | undefined =>
          params.find((p: any) => p.parameter_name === name)?.parameter_value
        setStatus({
          live_trading_enabled: get('live_trading_enabled') === 'true',
          live_max_position_value: parseFloat(get('live_max_position_value') ?? '0'),
          live_daily_loss_cap: parseFloat(get('live_daily_loss_cap') ?? '0'),
          live_min_confidence: parseInt(get('live_min_confidence') ?? '60'),
          live_entry_start: get('live_entry_start') ?? '09:30',
          live_entry_end: get('live_entry_end') ?? '14:45',
        })
      } catch {
        setStatus(null)
      }
    }
    fetchStatus()
    const id = setInterval(fetchStatus, 30000)
    return () => clearInterval(id)
  }, [])

  // Default state until first fetch — assume paper
  const isLive = status?.live_trading_enabled ?? false

  if (!isLive) {
    return (
      <div className="bg-blue-500/10 border-b border-blue-500/30 px-4 py-1.5 text-xs">
        <div className="flex items-center justify-center gap-2">
          <span className="px-1.5 py-0.5 rounded bg-blue-500/30 text-blue-300 font-bold tracking-wide">
            PAPER
          </span>
          <span className="text-blue-300/80">
            Trading mode — no real orders are placed. Simulated fills only.
          </span>
        </div>
      </div>
    )
  }

  return (
    <div className="bg-red-600/20 border-b-2 border-red-500 px-4 py-2">
      <div className="flex items-center justify-center gap-3 text-sm">
        <span className="px-2 py-0.5 rounded bg-red-600 text-white font-extrabold tracking-wider animate-pulse">
          ⚠ LIVE
        </span>
        <span className="font-bold text-red-200">
          REAL MONEY — broker orders are placed.
        </span>
        {status && (
          <span className="text-xs text-red-200/80 hidden md:inline">
            | Max ₹{status.live_max_position_value.toLocaleString('en-IN')}/trade
            | Daily loss cap ₹{status.live_daily_loss_cap.toLocaleString('en-IN')}
            | Min conf {status.live_min_confidence}%
            | Window {status.live_entry_start}–{status.live_entry_end} IST
          </span>
        )}
      </div>
    </div>
  )
}
