import { useEffect, useState } from 'react'
import api from '@/lib/api'

export default function NotificationSettings() {
  const [config, setConfig] = useState({
    telegram_configured: false,
    discord_configured: false,
    telegram_chat_id: '',
    discord_webhook_url: '',
  })
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api.get('/api/v1/notifications/config')
      .then(res => setConfig(res.data))
      .catch(console.error)
      .finally(() => setLoading(false))
  }, [])

  if (loading) return <div className="p-6 text-muted-foreground">Loading...</div>

  return (
    <div className="p-6 space-y-6">
      <h1 className="text-2xl font-bold">Notification Settings</h1>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Telegram */}
        <div className="border border-border rounded-lg p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold">Telegram</h2>
            <span className={`px-2 py-0.5 rounded text-xs ${config.telegram_configured ? 'bg-profit/20 text-profit' : 'bg-muted text-muted-foreground'}`}>
              {config.telegram_configured ? 'Connected' : 'Not Configured'}
            </span>
          </div>
          <div>
            <label className="text-sm text-muted-foreground">Chat ID</label>
            <div className="text-sm font-mono mt-1">{config.telegram_chat_id || 'Not set'}</div>
          </div>
          <p className="text-xs text-muted-foreground">Configure via TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env</p>
        </div>

        {/* Discord */}
        <div className="border border-border rounded-lg p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold">Discord</h2>
            <span className={`px-2 py-0.5 rounded text-xs ${config.discord_configured ? 'bg-profit/20 text-profit' : 'bg-muted text-muted-foreground'}`}>
              {config.discord_configured ? 'Connected' : 'Not Configured'}
            </span>
          </div>
          <div>
            <label className="text-sm text-muted-foreground">Webhook URL</label>
            <div className="text-sm font-mono mt-1">{config.discord_webhook_url ? '••••••••' : 'Not set'}</div>
          </div>
          <p className="text-xs text-muted-foreground">Configure via DISCORD_WEBHOOK_URL in .env</p>
        </div>
      </div>

      {/* Alert Level Preferences */}
      <div className="border border-border rounded-lg p-4">
        <h2 className="text-lg font-semibold mb-3">Alert Levels</h2>
        <div className="space-y-2 text-sm">
          <div className="flex items-center gap-3 py-1">
            <span className="w-20 font-medium text-loss">RED</span>
            <span className="text-muted-foreground">Critical alerts (crash, SL failure, kill switch)</span>
            <span className="ml-auto">Telegram + Discord</span>
          </div>
          <div className="flex items-center gap-3 py-1 border-t border-border">
            <span className="w-20 font-medium text-warning">YELLOW</span>
            <span className="text-muted-foreground">Trade events (entry, exit, SL hit)</span>
            <span className="ml-auto">Telegram only</span>
          </div>
          <div className="flex items-center gap-3 py-1 border-t border-border">
            <span className="w-20 font-medium text-profit">GREEN</span>
            <span className="text-muted-foreground">Informational (startup, daily report)</span>
            <span className="ml-auto">Telegram only</span>
          </div>
        </div>
      </div>
    </div>
  )
}
