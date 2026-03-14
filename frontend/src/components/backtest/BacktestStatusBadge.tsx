import { Badge } from '@/components/ui/badge'

export function BacktestStatusBadge({ status }: { status: string }) {
  switch (status) {
    case 'COMPLETED':
      return <Badge className="bg-profit/20 text-profit border-profit/30" variant="outline">Complete</Badge>
    case 'RUNNING':
      return <Badge className="bg-primary/20 text-primary border-primary/30" variant="outline">Running</Badge>
    case 'PENDING':
      return <Badge className="bg-warning/20 text-warning border-warning/30" variant="outline">Pending</Badge>
    case 'FAILED':
      return <Badge variant="destructive">Failed</Badge>
    default:
      return <Badge variant="outline">{status}</Badge>
  }
}
