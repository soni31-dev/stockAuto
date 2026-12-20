import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import api from '@/lib/api'
import { getErrorDetail } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import FyersInfo from '@/components/orders/FyersInfo'
import type { HeldSymbol, HoldReleasePreview } from '@/lib/types'

/**
 * Admin only: lift the hold on a symbol. FYERS is read again and shown first; the
 * hold is lifted only if FYERS shows no position and no working order in it. It never
 * sends an order. The second confirmation is typing the phrase.
 */
export default function ReleaseHoldDialog({
  hold,
  onClose,
}: {
  hold: HeldSymbol
  onClose: () => void
}) {
  const [preview, setPreview] = useState<HoldReleasePreview | null>(null)
  const [typed, setTyped] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)

  useEffect(() => {
    api
      .get<HoldReleasePreview>('/api/v1/orders/holds/release', {
        params: { account_id: hold.account_id, symbol: hold.symbol },
      })
      .then((res) => setPreview(res.data))
      .catch((err) => setError(getErrorDetail(err) ?? "Couldn't read FYERS"))
  }, [hold.account_id, hold.symbol])

  const release = async () => {
    if (!preview) return
    setSending(true)
    setError(null)
    try {
      await api.post('/api/v1/orders/holds/release', {
        account_id: hold.account_id,
        symbol: hold.symbol,
        confirm: typed,
      })
      toast.success(`${hold.symbol}: hold released`)
      window.dispatchEvent(new Event('orders-changed'))
      onClose()
    } catch (err) {
      setError(getErrorDetail(err) ?? 'Not released')
      setSending(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="release-hold-title"
        className="bg-card border border-loss rounded-xl p-6 max-w-lg w-full mx-4 space-y-4 max-h-[90vh] overflow-y-auto"
      >
        <h2 id="release-hold-title" className="text-lg font-bold">
          Release the hold on {hold.symbol}
        </h2>
        <p className="text-sm">{hold.why}</p>
        {preview && (
          <>
            {preview.problem ? (
              <p role="alert" className="text-sm text-loss">
                Can't release: {preview.problem}
              </p>
            ) : (
              <p className="text-sm">
                FYERS shows no position and no working order in this symbol. Releasing lifts the
                block only; it sends no order.
              </p>
            )}
            <FyersInfo snapshot={preview.fyers} />
            {preview.fyers.holdings && (
              <p className="text-xs text-muted-foreground">
                Holdings (information only): {JSON.stringify(preview.fyers.holdings)}
              </p>
            )}
            <label className="block text-sm">
              Type <strong className="font-mono">{preview.confirm}</strong> to confirm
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
            onClick={release}
            disabled={!preview || !!preview.problem || typed !== preview.confirm || sending}
          >
            {sending ? 'Releasing…' : 'Release the hold'}
          </Button>
        </div>
      </div>
    </div>
  )
}
