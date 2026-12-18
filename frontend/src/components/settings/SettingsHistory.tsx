import { useEffect, useState } from 'react'
import api from '@/lib/api'
import { getErrorDetail } from '@/lib/utils'

interface Change {
  mode: string
  label: string
  old_value: string | null
  new_value: string
  changed_by: string
  changed_at: string
}

export default function SettingsHistory({ accountId, version }: { accountId: string; version: number }) {
  const [changes, setChanges] = useState<Change[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let current = true
    api
      .get<{ changes: Change[] }>(`/api/v1/trading-settings/${accountId}/audit`)
      .then((res) => {
        if (!current) return
        setChanges(res.data.changes)
        setError(null)
      })
      .catch((err) => {
        if (current) setError(getErrorDetail(err) ?? 'Failed to load the change history')
      })
    return () => {
      current = false
    }
  }, [accountId, version])

  return (
    <div className="border border-border rounded-lg overflow-x-auto">
      <h2 className="px-4 py-3 text-sm font-semibold border-b border-border">Change history</h2>
      {error && <p role="alert" className="px-4 py-3 text-sm text-loss">{error}</p>}
      <table className="w-full text-sm">
        <thead className="text-muted-foreground border-b border-border">
          <tr>
            <th className="px-4 py-2 text-left font-medium">When</th>
            <th className="px-4 py-2 text-left font-medium">Who</th>
            <th className="px-4 py-2 text-left font-medium">Profile</th>
            <th className="px-4 py-2 text-left font-medium">Setting</th>
            <th className="px-4 py-2 text-right font-medium">From</th>
            <th className="px-4 py-2 text-right font-medium">To</th>
          </tr>
        </thead>
        <tbody>
          {changes.map((c, i) => (
            <tr key={i} className="border-b border-border/50">
              <td className="px-4 py-2 whitespace-nowrap">
                {new Date(c.changed_at).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })}
              </td>
              <td className="px-4 py-2">{c.changed_by}</td>
              <td className="px-4 py-2">{c.mode}</td>
              <td className="px-4 py-2">{c.label}</td>
              <td className="px-4 py-2 text-right">{c.old_value ?? '—'}</td>
              <td className="px-4 py-2 text-right">{c.new_value}</td>
            </tr>
          ))}
          {changes.length === 0 && !error && (
            <tr>
              <td colSpan={6} className="px-4 py-6 text-center text-muted-foreground">No changes yet</td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  )
}
