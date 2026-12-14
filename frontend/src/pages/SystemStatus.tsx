import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Loader2, RefreshCw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useSystemStatus } from '@/hooks/useSystemStatus'
import HealthCard from '@/components/system/HealthCard'
import AlertHistory from '@/components/system/AlertHistory'
import LiveTestOrder from '@/components/system/LiveTestOrder'

function formatUptime(seconds: number): string {
  const d = Math.floor(seconds / 86400)
  const h = Math.floor((seconds % 86400) / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  if (d > 0) return `${d}d ${h}h ${m}m`
  if (h > 0) return `${h}h ${m}m`
  return `${m}m`
}

export default function SystemStatus() {
  const { status, alerts, isLoading, refresh } = useSystemStatus()

  if (isLoading || !status) {
    return (
      <Card className="bg-card border-border">
        <CardContent className="flex items-center justify-center py-20">
          <Loader2 className="h-6 w-6 animate-spin mr-3 text-muted-foreground" />
          <span className="text-muted-foreground">Loading system status...</span>
        </CardContent>
      </Card>
    )
  }

  const dbHealth = status.database_health as 'healthy' | 'warning' | 'critical'
  const brokerHealth = (status.broker_api === 'healthy' ? 'healthy' : 'warning') as
    | 'healthy'
    | 'warning'
    | 'critical'
  const wsHealth = (status.market_data_ws === 'connected' ? 'healthy' : 'critical') as
    | 'healthy'
    | 'warning'
    | 'critical'

  const ksStatus = status.kill_switch_status as Record<string, unknown>
  const isKilled = ksStatus?.global_stop === true

  const pnlHealth: 'healthy' | 'warning' | 'critical' =
    status.daily_pnl < -5000 ? 'critical' : status.daily_pnl < -2000 ? 'warning' : 'healthy'

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-semibold">System Status & Diagnostics</h2>
        <div className="flex items-center gap-3">
          <span className="text-xs text-muted-foreground">Auto-refresh: 5s</span>
          <Button variant="outline" size="sm" onClick={refresh} className="h-8">
            <RefreshCw className="h-3.5 w-3.5 mr-1.5" />
            Refresh
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5 gap-3">
        <HealthCard
          title="Database"
          status={dbHealth}
          metrics={[
            { label: 'Connection', value: status.database },
            { label: 'Version', value: status.version },
          ]}
        />
        <HealthCard
          title="WebSocket (Market Data)"
          status={wsHealth}
          metrics={[{ label: 'Status', value: status.market_data_ws }]}
        />
        <HealthCard
          title="Broker API"
          status={brokerHealth}
          metrics={[{ label: 'Status', value: status.broker_api }]}
        />
        <HealthCard
          title="Daily P&L"
          status={pnlHealth}
          metrics={[
            {
              label: "Today's P&L",
              value: `${status.daily_pnl >= 0 ? '+' : ''}${status.daily_pnl.toFixed(2)}`,
            },
            { label: 'Open Positions', value: status.open_positions_count },
          ]}
        />
        <HealthCard
          title="Trading Engine"
          status={isKilled ? 'critical' : 'healthy'}
          metrics={[
            { label: 'Trading', value: isKilled ? 'STOPPED' : 'Active' },
            { label: 'Uptime', value: formatUptime(status.uptime_seconds) },
          ]}
        />
      </div>

      <LiveTestOrder />

      <Card className="bg-card border-border">
        <CardHeader className="pb-2">
          <CardTitle className="text-sm font-medium">Recent Activity (Last 50)</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          <AlertHistory alerts={alerts} />
        </CardContent>
      </Card>
    </div>
  )
}
