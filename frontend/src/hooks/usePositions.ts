import { useState, useEffect, useMemo, useRef } from 'react'
import { useAuth } from '@/hooks/useAuth'
import { useWebSocket, type ConnectionStatus } from '@/hooks/useWebSocket'
import type { Position, PositionsWebSocketMessage } from '@/lib/types'
import { API_BASE_URL } from '@/lib/constants'

export interface PnlFlash {
  [positionId: number]: 'profit' | 'loss' | null
}

export function usePositions() {
  const { token } = useAuth()
  const [pnlFlashes, setPnlFlashes] = useState<PnlFlash>({})
  const prevPnlRef = useRef<Record<number, number | null>>({})

  const { data, status, error } = useWebSocket<PositionsWebSocketMessage>({
    url: '/ws/positions',
    token,
    fallbackRestUrl: `${API_BASE_URL}/positions`,
  })

  // Positions are pure derived state — mirroring them into useState inside an
  // effect would cost an extra render pass on every WebSocket frame.
  const positions = useMemo<Position[]>(() => data?.positions ?? [], [data])

  useEffect(() => {
    if (!data?.positions) return

    const newPositions = data.positions
    const flashes: PnlFlash = {}

    for (const pos of newPositions) {
      const prevPnl = prevPnlRef.current[pos.id]
      const currentPnl = pos.unrealized_pnl

      if (prevPnl !== undefined && prevPnl !== null && currentPnl !== null) {
        if (currentPnl > prevPnl) {
          flashes[pos.id] = 'profit'
        } else if (currentPnl < prevPnl) {
          flashes[pos.id] = 'loss'
        }
      }

      prevPnlRef.current[pos.id] = currentPnl
    }

    if (Object.keys(flashes).length > 0) {
      // Paint the flash on the next frame rather than synchronously here —
      // it is a purely visual cue and must not force an extra render pass.
      const frame = requestAnimationFrame(() => setPnlFlashes(flashes))
      const timer = setTimeout(() => setPnlFlashes({}), 500)
      return () => {
        cancelAnimationFrame(frame)
        clearTimeout(timer)
      }
    }
  }, [data])

  return {
    positions,
    outsideOrders: data?.outside_orders ?? [],
    pnlFlashes,
    isLoading: status === 'connecting',
    connectionStatus: status as ConnectionStatus,
    error,
  }
}
