import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'

interface HealthCardProps {
  title: string
  status: 'healthy' | 'warning' | 'critical'
  metrics: { label: string; value: string | number }[]
}

const statusConfig = {
  healthy: { label: 'Healthy', className: 'bg-profit/20 text-profit border-profit/30' },
  warning: { label: 'Warning', className: 'bg-yellow-500/20 text-yellow-400 border-yellow-500/30' },
  critical: { label: 'Critical', className: 'bg-loss/20 text-loss border-loss/30' },
}

export default function HealthCard({ title, status, metrics }: HealthCardProps) {
  const cfg = statusConfig[status]

  return (
    <Card className="bg-card border-border">
      <CardHeader className="pb-2">
        <div className="flex items-center justify-between">
          <CardTitle className="text-sm font-medium">{title}</CardTitle>
          <Badge variant="outline" className={cfg.className}>
            {cfg.label}
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="pt-0">
        <div className="space-y-1.5">
          {metrics.map((m) => (
            <div key={m.label} className="flex justify-between text-xs">
              <span className="text-muted-foreground">{m.label}</span>
              <span className="font-mono">{m.value}</span>
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  )
}
