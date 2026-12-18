function formatPrice(value: number): string {
  return value.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

/**
 * The planned stop price, and whether a stop-loss is actually working at
 * FYERS. A planned price alone protects nothing.
 */
export function LiveStopLoss({
  planned,
  live,
  orderId,
  manual = false,
  type = null,
  limit = null,
}: {
  planned: number | null
  live: boolean
  orderId: string | null
  manual?: boolean
  type?: number | null
  limit?: number | null
}) {
  return (
    <span className="flex flex-col items-end gap-0.5" data-testid="stop-loss">
      <span className="font-mono">Planned SL: {planned ? formatPrice(planned) : '—'}</span>
      {manual && !live ? (
        <span className="text-xs text-profit">✅ SL live at FYERS (placed manually)</span>
      ) : live ? (
        <span className="text-xs text-profit">
          ✅ SL live at FYERS (
          {type === 4 && limit
            ? `stop-limit, limit ₹${formatPrice(limit)}`
            : `order id ${orderId}`}
          )
        </span>
      ) : (
        <span className="text-xs font-bold text-loss">❌ NO LIVE STOP-LOSS</span>
      )}
    </span>
  )
}

/** Paper trades: the stop is simulated; there is never an order at FYERS. */
export function PaperStopLoss({ planned }: { planned: number | null | undefined }) {
  return (
    <span className="flex flex-col items-end gap-0.5" data-testid="stop-loss">
      <span className="font-mono">Planned SL: {planned ? formatPrice(planned) : '—'}</span>
      <span className="text-xs text-muted-foreground">paper: simulated, no order at FYERS</span>
    </span>
  )
}
