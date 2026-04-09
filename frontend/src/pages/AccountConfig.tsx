import { useEffect, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import api from '@/lib/api'

interface ConfigParam {
  parameter_name: string
  parameter_value: string
  global_value: string
  data_type: string
  is_override: boolean
}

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
      setParams(cfgRes.data.parameters || [])
    }).catch(console.error).finally(() => setLoading(false))
  }, [accountId])

  const handleChange = (name: string, value: string) => {
    setChanges(prev => ({ ...prev, [name]: value }))
  }

  const save = async () => {
    setSaving(true)
    try {
      await api.patch(`/api/v1/accounts/${accountId}/config`, { parameters: changes })
      const res = await api.get(`/api/v1/accounts/${accountId}/config`)
      setParams(res.data.parameters || [])
      setChanges({})
    } catch (err) {
      console.error('Failed to save config', err)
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
        Override global configuration for this account. Empty values use the global default.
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
                <td className="px-4 py-2 text-muted-foreground">{p.global_value}</td>
                <td className="px-4 py-2">
                  <input
                    type="text"
                    className="w-full px-2 py-1 bg-background border border-border rounded text-sm"
                    defaultValue={p.is_override ? p.parameter_value : ''}
                    placeholder={p.global_value}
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
