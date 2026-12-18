import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import api from '@/lib/api'
import { getErrorDetail } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import FyersInfo from '@/components/orders/FyersInfo'
import type { ManualPlan } from '@/lib/types'

/**
 * Admin only: send a close, or a stop-loss, for one position. FYERS' positions
 * are read again and shown first; the second confirmation is typing the phrase.
 */
export default function ManualOrderDialog({
  positionId,
  action,
  onClose,
}: {
  positionId: number
  action: 'close' | 'stop'
  onClose: () => void
}) {
  const [plan, setPlan] = useState<ManualPlan | null>(null)
  const [typed, setTyped] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)

  useEffect(() => {
    api
      .get<ManualPlan>(`/api/v1/orders/positions/${positionId}/manual`)
      .then((res) => setPlan(res.data))
      .catch((err) => setError(getErrorDetail(err) ?? "Couldn't read FYERS"))
  }, [positionId])

  const phrase = plan ? (action === 'close' ? plan.close_confirm : plan.stop_confirm) : ''
  const what = action === 'close' ? 'Close' : 'Place a stop-loss for'

  const send = async () => {
    if (!plan) return
    setSending(true)
    setError(null)
    try {
      await api.post(`/api/v1/orders/positions/${positionId}/${action}`, {
        confirm: typed,
        quantity: plan.quantity,
      })
      toast.success(action === 'close' ? `${plan.symbol}: close sent` : `${plan.symbol}: stop-loss placed`)
      onClose()
    } catch (err) {
      setError(getErrorDetail(err) ?? 'Not sent')
      setSending(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="manual-title"
        className="bg-card border border-loss rounded-xl p-6 max-w-lg w-full mx-4 space-y-4 max-h-[90vh] overflow-y-auto"
      >
        <h2 id="manual-title" className="text-lg font-bold">
          {what} {plan?.symbol ?? '…'}
        </h2>
        {plan && (
          <>
            {plan.problem ? (
              <p role="alert" className="text-sm text-loss">Can't send: {plan.problem}</p>
            ) : (
              <p className="text-sm">
                FYERS holds <strong>{plan.fyers_quantity}</strong>. This sends ONE{' '}
                {action === 'close' ? 'market close' : 'stop-loss'} for{' '}
                <strong>{plan.quantity}</strong> shares.
              </p>
            )}
            {plan.released_if_confirmed.length > 0 && (
              <p className="text-sm text-warning">
                The order(s) {plan.released_if_confirmed.join(', ')} were resolved as "did not
                fill" and are still being watched. Confirming says you've checked FYERS and they
                are not working; if FYERS shows them at the moment you confirm, nothing is sent.
              </p>
            )}
            <FyersInfo snapshot={plan.fyers} />
            <label className="block text-sm">
              Type <strong className="font-mono">{phrase}</strong> to confirm
              <input
                aria-label="Confirmation"
                value={typed}
                onChange={(e) => setTyped(e.target.value)}
                className="block mt-1 w-full rounded-md border border-border bg-background px-2 py-1 font-mono"
              />
            </label>
          </>
        )}
        {error && <p role="alert" className="text-sm text-loss">{error}</p>}
        <div className="flex gap-2 justify-end">
          <Button variant="outline" onClick={onClose} disabled={sending}>Cancel</Button>
          <Button
            variant="destructive"
            onClick={send}
            disabled={!plan || !!plan.problem || typed !== phrase || sending}
          >
            {sending ? 'Sending…' : action === 'close' ? 'Send the close' : 'Place the stop-loss'}
          </Button>
        </div>
      </div>
    </div>
  )
}
