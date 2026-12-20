import { useCallback, useEffect, useState } from 'react'
import api from '@/lib/api'
import { usePolling } from '@/hooks/usePolling'
import { isRateLimited } from '@/lib/utils'
import ManualOrderDialog from '@/components/orders/ManualOrderDialog'
import ReleaseHoldDialog from '@/components/orders/ReleaseHoldDialog'
import type { HeldSymbol, UnprotectedPosition } from '@/lib/types'

/** On every page: each live position that has no stop-loss at the broker. */
export default function NoStopLossBanner() {
  const [positions, setPositions] = useState<UnprotectedPosition[]>([])
  const [holds, setHolds] = useState<HeldSymbol[]>([])
  const [failed, setFailed] = useState(false)
  const [releasing, setReleasing] = useState<HeldSymbol | null>(null)
  const [manual, setManual] = useState<{ id: number; action: 'close' | 'stop' } | null>(null)

  const load = useCallback(async () => {
    try {
      const res = await api.get<{ positions: UnprotectedPosition[]; holds?: HeldSymbol[] }>(
        '/api/v1/orders/unprotected',
      )
      setPositions(res.data.positions)
      setHolds(res.data.holds ?? [])
      setFailed(false)
    } catch (err) {
      if (!isRateLimited(err)) setFailed(true)
    }
  }, [])

  useEffect(() => {
    // Sets state only after the network answers.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    load()
  }, [load])
  usePolling(load, 10_000)
  useEffect(() => {
    window.addEventListener('orders-changed', load)
    return () => window.removeEventListener('orders-changed', load)
  }, [load])

  if (failed) {
    return (
      <div role="alert" className="bg-loss text-white px-4 py-2 text-sm font-bold">
        ⚠ Can't check whether every position has a stop-loss. Check FYERS.
      </div>
    )
  }
  if (positions.length === 0 && holds.length === 0) return null
  return (
    <div role="alert" aria-label="Positions without a stop-loss" className="bg-loss text-white">
      {holds.map((h) => (
        <div
          key={`hold-${h.account_id}-${h.symbol}`}
          className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm font-bold border-b border-white/20"
        >
          <span>{h.warning}</span>
          <button
            className="rounded bg-white/15 hover:bg-white/25 px-2 py-1"
            onClick={() => setReleasing(h)}
          >
            Release hold…
          </button>
        </div>
      ))}
      {positions.map((p) => (
        <div
          key={p.position_id}
          className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm font-bold border-b border-white/20"
        >
          <span>{p.warning}</span>
          {/* While an order is unresolved, Resolve comes first: nothing else can be sent. */}
          {!p.unresolved_order && (
            <span className="flex gap-2">
              {/* A stop-loss for the whole position beside a partial one would be too big. */}
              {!p.uncovered_quantity && (
                <button
                  className="rounded bg-white/15 hover:bg-white/25 px-2 py-1"
                  onClick={() => setManual({ id: p.position_id, action: 'stop' })}
                >
                  Place stop-loss…
                </button>
              )}
              <button
                className="rounded bg-white/15 hover:bg-white/25 px-2 py-1"
                onClick={() => setManual({ id: p.position_id, action: 'close' })}
              >
                Close position…
              </button>
            </span>
          )}
        </div>
      ))}
      {releasing && (
        <ReleaseHoldDialog
          key={`${releasing.account_id}-${releasing.symbol}`}
          hold={releasing}
          onClose={() => {
            setReleasing(null)
            load()
          }}
        />
      )}
      {manual && (
        <ManualOrderDialog
          key={`${manual.id}-${manual.action}`}
          positionId={manual.id}
          action={manual.action}
          onClose={() => {
            setManual(null)
            load()
          }}
        />
      )}
    </div>
  )
}
