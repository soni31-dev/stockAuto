import { useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'
import api from '@/lib/api'
import { formatINR, getErrorDetail } from '@/lib/utils'
import SettingsForm from '@/components/settings/SettingsForm'
import SettingsHistory from '@/components/settings/SettingsHistory'
import type { TradingSettingsResponse } from '@/lib/types'

export default function TradingSettings() {
  const [data, setData] = useState<TradingSettingsResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [accountId, setAccountId] = useState<string | null>(null)
  const [version, setVersion] = useState(0) // bumped on save, to reload everything

  // Reloaded whenever a save bumps the version.
  useEffect(() => {
    let current = true
    api
      .get<TradingSettingsResponse>('/api/v1/trading-settings')
      .then((res) => {
        if (!current) return
        setData(res.data)
        setError(null)
      })
      .catch((err) => {
        if (current) setError(getErrorDetail(err) ?? 'Failed to load trading settings')
      })
    return () => {
      current = false
    }
  }, [version])

  const onSaved = () => setVersion((v) => v + 1)

  if (error) return <div role="alert" className="p-6 text-loss">{error}</div>
  if (!data) {
    return (
      <div className="p-6 flex items-center text-muted-foreground">
        <Loader2 className="h-5 w-5 animate-spin mr-2" /> Loading trading settings...
      </div>
    )
  }

  const account = data.accounts.find((a) => a.account_id === accountId) ?? data.accounts[0]
  if (!account) {
    return <div className="p-6 text-muted-foreground">Add a FYERS account first.</div>
  }

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-2xl font-bold">Trading Settings</h1>
          <p className="text-sm text-muted-foreground mt-1">
            Currently trading in <strong>{data.active_mode}</strong> mode. Changes apply to new
            trades only; open positions keep their stop and target.
          </p>
        </div>
        {data.accounts.length > 1 && (
          <label className="text-sm flex items-center gap-2">
            Account
            <select
              value={account.account_id}
              onChange={(e) => setAccountId(e.target.value)}
              className="bg-background border border-border rounded px-2 py-1"
            >
              {data.accounts.map((a) => (
                <option key={a.account_id} value={a.account_id}>{a.account_name}</option>
              ))}
            </select>
          </label>
        )}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {(['PAPER', 'LIVE'] as const).map((mode) => (
          <SettingsForm
            key={`${account.account_id}-${mode}`}
            accountId={account.account_id}
            accountName={account.account_name}
            mode={mode}
            active={data.active_mode === mode}
            saved={mode === 'PAPER' ? account.paper : account.live}
            labels={data.labels}
            defaultConfidence={data.default_confidence}
            readOnly={mode === 'LIVE' && !data.is_admin}
            fundsNote={
              mode === 'LIVE'
                ? account.available_funds !== null
                  ? `Available in FYERS: ${formatINR(account.available_funds)}`
                  : `FYERS funds unavailable: ${account.funds_error}`
                : undefined
            }
            onSaved={onSaved}
          />
        ))}
      </div>

      <SettingsHistory accountId={account.account_id} version={version} />
    </div>
  )
}
