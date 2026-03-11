import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'

const statusStyles: Record<string, string> = {
  connected: 'bg-profit/20 text-profit border-profit/30',
  disconnected: 'bg-muted-foreground/20 text-muted-foreground border-muted-foreground/30',
  error: 'bg-loss/20 text-loss border-loss/30',
}

export default function StatusBadge({ status }: { status: string }) {
  return (
    <Badge
      variant="outline"
      className={cn('text-xs capitalize', statusStyles[status] ?? statusStyles.disconnected)}
    >
      {status}
    </Badge>
  )
}
