import type { FyersSnapshot } from '@/lib/types'

/** FYERS' books for one stock, shown to the user. Never treated as proof. */
export default function FyersInfo({ snapshot }: { snapshot: FyersSnapshot | null }) {
  if (!snapshot) return <p className="text-xs text-muted-foreground">Reading FYERS…</p>
  const rows = (list: Record<string, unknown>[] | null, empty: string) =>
    list === null ? (
      <li className="text-loss">Can't be read</li>
    ) : list.length === 0 ? (
      <li className="text-muted-foreground">{empty}</li>
    ) : (
      list.map((o, i) => (
        <li key={i} className="font-mono">
          {String(o.orderTag ?? '')} · {o.side === 1 ? 'BUY' : o.side === -1 ? 'SELL' : ''}{' '}
          {String(o.qty ?? o.tradedQty ?? '')} · status {String(o.status ?? 'traded')}
          {o.filledQty !== undefined ? ` · filled ${String(o.filledQty)}` : ''}
        </li>
      ))
    )
  return (
    <div className="text-xs space-y-1 border border-border rounded-md p-2" aria-label="What FYERS shows">
      <p className="font-medium">
        FYERS now (read {new Date(snapshot.read_at).toLocaleTimeString('en-IN', { hour12: false })})
      </p>
      <p className="text-warning">{snapshot.note}</p>
      {snapshot.error ? (
        <p className="text-loss">{snapshot.error}</p>
      ) : (
        <>
          <p>Position: {snapshot.position === null ? 'not listed' : snapshot.position}</p>
          <p>Orders:</p>
          <ul className="pl-3">{rows(snapshot.orders, 'none for this stock')}</ul>
          <p>Trades:</p>
          <ul className="pl-3">{rows(snapshot.trades, 'none for this stock')}</ul>
        </>
      )}
    </div>
  )
}
