import { Button } from '@/components/ui/button'
import { Download } from 'lucide-react'
import type { Trade } from '@/lib/types'

interface TradeStatsProps {
  trades: Trade[]
  totalCount: number
  onExport: () => void
}

export default function TradeStats({ trades, totalCount, onExport }: TradeStatsProps) {
  const wins = trades.filter((t) => t.net_pnl !== null && t.net_pnl > 0).length
  const losses = trades.filter((t) => t.net_pnl !== null && t.net_pnl <= 0).length
  const total = wins + losses
  const winRate = total > 0 ? ((wins / total) * 100).toFixed(1) : '0'
  const pagePnl = trades.reduce((sum, t) => sum + (t.net_pnl ?? 0), 0)

  return (
    <div className="flex items-center justify-between px-1 py-2">
      <div className="flex items-center gap-6 text-sm">
        <span className="text-muted-foreground">
          Total: <span className="font-medium text-foreground">{totalCount}</span> trades
        </span>
        <span className="text-muted-foreground">
          Page Win Rate: <span className="font-medium text-foreground">{winRate}%</span>
          {' '}({wins}W / {losses}L)
        </span>
        <span className="text-muted-foreground">
          Page net P&L:{' '}
          <span className={`font-medium ${pagePnl >= 0 ? 'text-profit' : 'text-loss'}`}>
            {pagePnl >= 0 ? '+' : ''}{pagePnl.toFixed(2)}
          </span>
        </span>
      </div>
      <Button variant="outline" size="sm" onClick={onExport} className="h-8">
        <Download className="h-3.5 w-3.5 mr-1.5" />
        Export CSV
      </Button>
    </div>
  )
}
