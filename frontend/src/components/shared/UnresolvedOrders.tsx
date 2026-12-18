import { useCallback, useEffect, useState } from 'react'
import { toast } from 'sonner'
import api from '@/lib/api'
import { usePolling } from '@/hooks/usePolling'
import { getErrorDetail, isRateLimited } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import FyersInfo from '@/components/orders/FyersInfo'
import type { FyersSnapshot, UnresolvedOrder } from '@/lib/types'

const PURPOSE = { ENTRY: 'Entry', STOP_LOSS: 'Stop-loss', CLOSE: 'Close' } as const

/** Orders FYERS never confirmed. The user says what became of them. */
export default function UnresolvedOrders() {
  const [orders, setOrders] = useState<UnresolvedOrder[]>([])
  const [failed, setFailed] = useState(false)
  const [resolving, setResolving] = useState<UnresolvedOrder | null>(null)

  const load = useCallback(async () => {
    try {
      const res = await api.get<{ orders: UnresolvedOrder[] }>('/api/v1/orders/unresolved')
      setOrders(res.data.orders)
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
  usePolling(load, 15_000)

  if (failed) {
    return (
      <div role="alert" className="text-sm text-loss">
        Can't check for unconfirmed orders. Check FYERS.
      </div>
    )
  }
  if (orders.length === 0) return null

  return (
    <section aria-label="Unconfirmed orders" className="border border-loss rounded-lg p-4 space-y-3">
      <h2 className="font-bold text-loss">Unconfirmed orders</h2>
      <p className="text-sm text-muted-foreground">
        FYERS didn't confirm these, so they may or may not exist. They are not sent again, and
        these stocks take no new trades until this is settled.
      </p>
      {orders.map((o) => (
        <div key={o.tag} className="flex flex-wrap items-center justify-between gap-3 text-sm">
          <span>
            <strong>{shortSymbol(o.symbol)}</strong> · {PURPOSE[o.purpose]}: {o.side} {o.quantity} ·
            sent {time(o.sent_at)}
            {o.purpose !== 'ENTRY' && (
              <strong className="block text-loss">
                ⚠ {shortSymbol(o.symbol)} has NO STOP-LOSS until this is resolved.
              </strong>
            )}
          </span>
          {o.needs_you ? (
            <Button size="sm" variant="destructive" onClick={() => setResolving(o)}>
              Resolve
            </Button>
          ) : (
            <span className="text-muted-foreground">Checking with FYERS…</span>
          )}
        </div>
      ))}
      {resolving && (
        <ResolveDialog
          key={resolving.tag}
          order={resolving}
          onClose={() => {
            setResolving(null)
            load()
          }}
        />
      )}
    </section>
  )
}

function ResolveDialog({ order, onClose }: { order: UnresolvedOrder; onClose: () => void }) {
  const [outcome, setOutcome] = useState<'filled' | 'not_filled' | null>(null)
  const [fillPrice, setFillPrice] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [fyers, setFyers] = useState<FyersSnapshot | null>(null)

  useEffect(() => {
    api
      .get<FyersSnapshot>(`/api/v1/orders/${order.tag}/fyers`)
      .then((res) => setFyers(res.data))
      .catch(() =>
        setFyers({ read_at: new Date().toISOString(), note: '', orders: null, trades: null,
                   position: null, error: "FYERS can't be read from here: check it in FYERS" }))
  }, [order.tag])

  const submit = async () => {
    setSaving(true)
    setError(null)
    try {
      await api.post(`/api/v1/orders/${order.tag}/resolve`, {
        outcome,
        confirm: 'I CHECKED FYERS',
        fill_price: outcome === 'filled' && fillPrice ? Number(fillPrice) : null,
        shown: fyers,
      })
      toast.success(`${shortSymbol(order.symbol)} order resolved`)
      window.dispatchEvent(new Event('orders-changed'))   // the no-stop-loss banner
      onClose()
    } catch (err) {
      setError(getErrorDetail(err) ?? 'Something went wrong')
      setSaving(false)
    }
  }

  const exit = order.purpose !== 'ENTRY'
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="resolve-title"
        className="bg-card border border-loss rounded-xl p-6 max-w-lg w-full mx-4 space-y-4 max-h-[90vh] overflow-y-auto"
      >
        <h2 id="resolve-title" className="text-lg font-bold">
          Did this order fill?
        </h2>
        <p className="text-sm">
          {shortSymbol(order.symbol)} · {PURPOSE[order.purpose]}: {order.side} {order.quantity} ·
          sent {time(order.sent_at)} · tag {order.tag}
        </p>
        <p className="text-sm text-muted-foreground">
          Open FYERS and look at today's orders, trades and positions for this stock. You decide:
          what FYERS shows below is for information only. Resolving sends no order.
        </p>
        <FyersInfo snapshot={fyers} />
        <fieldset className="space-y-2 text-sm" disabled={saving}>
          <legend className="sr-only">Outcome</legend>
          <Choice
            checked={outcome === 'filled'}
            onChange={() => setOutcome('filled')}
            label="It filled"
            hint={exit
              ? 'The position is closed in our records. Nothing is sent.'
              : 'The position is recorded, with NO stop-loss until you place one. Nothing is sent.'}
          />
          <Choice
            checked={outcome === 'not_filled'}
            onChange={() => setOutcome('not_filled')}
            label="It did not fill"
            hint={exit
              ? 'Nothing is sent. The position keeps NO stop-loss until you place one or close it; the order is still watched in case it turns up.'
              : 'Nothing is sent, and the stock can trade again.'}
          />
        </fieldset>
        {outcome === 'filled' && (
          <label className="block text-sm">
            Fill price from FYERS (optional)
            <input
              type="number"
              step="0.01"
              value={fillPrice}
              onChange={(e) => setFillPrice(e.target.value)}
              className="block mt-1 w-40 rounded-md border border-border bg-background px-2 py-1"
            />
          </label>
        )}
        {error && <p role="alert" className="text-sm text-loss">{error}</p>}
        <div className="flex gap-2 justify-end">
          <Button variant="outline" onClick={onClose} disabled={saving}>Cancel</Button>
          <Button variant="destructive" onClick={submit} disabled={!outcome || saving}>
            {saving ? 'Saving…' : 'I checked FYERS: confirm'}
          </Button>
        </div>
      </div>
    </div>
  )
}

function Choice(props: { checked: boolean; onChange: () => void; label: string; hint: string }) {
  return (
    <label className="flex gap-3 border border-border rounded-lg p-3 cursor-pointer">
      <input type="radio" name="outcome" checked={props.checked} onChange={props.onChange} />
      <span>
        <span className="font-medium">{props.label}</span>
        <span className="block text-muted-foreground">{props.hint}</span>
      </span>
    </label>
  )
}

function shortSymbol(symbol: string) {
  return symbol.replace('NSE:', '').replace('-EQ', '')
}

function time(iso: string) {
  return new Date(iso).toLocaleTimeString('en-IN', { hour12: false })
}
