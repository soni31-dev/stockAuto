import type { AlertEntry } from '@/lib/types'

interface AlertHistoryProps {
  alerts: AlertEntry[]
}

const levelColors: Record<string, string> = {
  TRADE_DECISION: 'text-blue-400',
  TRADE_ENTRY: 'text-profit',
  TRADE_EXIT: 'text-yellow-400',
  CONFIG_CHANGE: 'text-foreground',
  CONFIG_RESET: 'text-foreground',
  KILL_SWITCH: 'text-loss',
  ERROR: 'text-loss',
}

export default function AlertHistory({ alerts }: AlertHistoryProps) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border text-left text-xs text-muted-foreground">
            <th className="py-2 px-2">Time</th>
            <th className="py-2 px-2">Type</th>
            <th className="py-2 px-2">Description</th>
            <th className="py-2 px-2">Symbol</th>
          </tr>
        </thead>
        <tbody>
          {alerts.map((alert) => {
            const time = alert.logged_at
              ? new Date(alert.logged_at).toLocaleTimeString('en-IN', {
                  hour: '2-digit',
                  minute: '2-digit',
                  second: '2-digit',
                })
              : '-'
            const color = levelColors[alert.event_type] ?? 'text-foreground'

            return (
              <tr key={alert.id} className="border-b border-border/30">
                <td className="py-1.5 px-2 font-mono text-xs text-muted-foreground">{time}</td>
                <td className={`py-1.5 px-2 text-xs font-medium ${color}`}>
                  {alert.event_type.replace(/_/g, ' ')}
                </td>
                <td className="py-1.5 px-2 text-xs text-foreground/80 max-w-md truncate">
                  {alert.event_description}
                </td>
                <td className="py-1.5 px-2 text-xs">{alert.symbol ?? '-'}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {alerts.length === 0 && (
        <div className="text-center py-8 text-muted-foreground text-sm">No recent alerts</div>
      )}
    </div>
  )
}
