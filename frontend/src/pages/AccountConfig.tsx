import { useEffect, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import { toast } from 'sonner'
import api from '@/lib/api'
import { getErrorDetail } from '@/lib/utils'

interface ConfigParam {
  parameter_name: string
  effective_value: string
  source: string // "account_override" | "system_default"
  data_type: string
  default_value: string | null
}

// Set on the Trading Settings page instead.
const IN_TRADING_SETTINGS = new Set([
  'capital_amount', 'risk_per_trade_pct', 'daily_loss_limit_pct',
  'max_symbol_allocation_pct', 'max_open_positions',
])

const visible = (params: ConfigParam[] = []) =>
  params.filter((p) => !IN_TRADING_SETTINGS.has(p.parameter_name))

export default function AccountConfig() {
  const { accountId } = useParams<{ accountId: string }>()
  const [params, setParams] = useState<ConfigParam[]>([])
  const [accountName, setAccountName] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [changes, setChanges] = useState<Record<string, string>>({})

  useEffect(() => {
    if (!accountId) return
    Promise.all([
      api.get(`/api/v1/accounts/${accountId}`),
      api.get(`/api/v1/accounts/${accountId}/config`),
    ]).then(([acctRes, cfgRes]) => {
      setAccountName(acctRes.data.account_name || '')
      setParams(visible(cfgRes.data.parameters))
    }).catch((err) => toast.error(getErrorDetail(err) ?? 'Failed to load the config')).finally(() => setLoading(false))
  }, [accountId])

  const handleChange = (name: string, value: string) => {
    setChanges(prev => ({ ...prev, [name]: value }))
  }

  const save = async () => {
    setSaving(true)
    try {
      // The API takes one parameter per request.
      for (const [parameter_name, parameter_value] of Object.entries(changes)) {
        await api.patch(`/api/v1/accounts/${accountId}/config`, { parameter_name, parameter_value })
      }
      const res = await api.get(`/api/v1/accounts/${accountId}/config`)
      setParams(visible(res.data.parameters))
      setChanges({})
      toast.success('Overrides saved')
    } catch (err) {
      toast.error(`Not saved: ${getErrorDetail(err) ?? 'request failed'}`)
    } finally {
      setSaving(false)
    }
  }

  if (loading) return <div className="p-6 text-muted-foreground">Loading...</div>

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center gap-2">
        <Link to="/accounts" className="text-muted-foreground hover:text-foreground">Accounts</Link>
        <span className="text-muted-foreground">/</span>
        <h1 className="text-2xl font-bold">{accountName} — Config Overrides</h1>
      </div>

      <p className="text-sm text-muted-foreground">
        Override global configuration for this account. Capital and risk limits are on the{' '}
        <Link to="/trading-settings" className="underline">Trading Settings</Link> page.
      </p>

      <div className="border border-border rounded-lg overflow-hidden">
        <table className="w-full text-sm">
          <thead className="border-b border-border bg-muted/50">
            <tr>
              <th className="text-left px-4 py-2">Parameter</th>
              <th className="text-left px-4 py-2">Global Default</th>
              <th className="text-left px-4 py-2">Account Override</th>
            </tr>
          </thead>
          <tbody>
            {params.map((p) => (
              <tr key={p.parameter_name} className="border-b border-border">
                <td className="px-4 py-2 font-medium">{p.parameter_name.replace(/_/g, ' ')}</td>
                <td className="px-4 py-2 text-muted-foreground">{p.default_value ?? '—'}</td>
                <td className="px-4 py-2">
                  <input
                    type="text"
                    className="w-full px-2 py-1 bg-background border border-border rounded text-sm"
                    aria-label={p.parameter_name}
                    defaultValue={p.source === 'account_override' ? p.effective_value : ''}
                    placeholder={p.effective_value ?? ''}
                    onChange={(e) => handleChange(p.parameter_name, e.target.value)}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {Object.keys(changes).length > 0 && (
        <div className="flex justify-end">
          <button
            onClick={save}
            disabled={saving}
            className="px-4 py-2 bg-primary text-white rounded hover:bg-primary/90 disabled:opacity-50"
          >
            {saving ? 'Saving...' : 'Save Overrides'}
          </button>
        </div>
      )}
    </div>
  )
}
