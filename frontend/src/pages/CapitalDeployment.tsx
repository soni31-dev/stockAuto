import { useEffect, useState } from 'react'
import api from '@/lib/api'

interface DeploymentPhase {
  account_id: string
  account_name: string
  current_phase: number
  capital_pct: number
  max_positions: number
  phase_start_date: string
  phase_pnl: number
  is_profitable: boolean
}

const PHASE_LABELS = ['Paper Trading', '20% Capital', '40% Capital', '70% Capital', '100% Capital']

export default function CapitalDeployment() {
  const [phases, setPhases] = useState<DeploymentPhase[]>([])
  const [loading, setLoading] = useState(true)
  const [advancing, setAdvancing] = useState<string | null>(null)

  useEffect(() => {
    fetchPhases()
  }, [])

  const fetchPhases = async () => {
    try {
      const res = await api.get('/api/v1/accounts')
      const accounts = res.data.accounts || []
      const phaseData: DeploymentPhase[] = []
      for (const acct of accounts) {
        try {
          const depRes = await api.get(`/api/v1/deployment/${acct.id}/status`)
          phaseData.push({ ...depRes.data, account_id: acct.id, account_name: acct.account_name })
        } catch {
          phaseData.push({
            account_id: acct.id, account_name: acct.account_name,
            current_phase: 0, capital_pct: 0, max_positions: 0,
            phase_start_date: '', phase_pnl: 0, is_profitable: false,
          })
        }
      }
      setPhases(phaseData)
    } catch (err) {
      console.error('Failed to fetch deployment data', err)
    } finally {
      setLoading(false)
    }
  }

  const advancePhase = async (accountId: string) => {
    if (!confirm('Advance to the next deployment phase? This requires success criteria to be met.')) return
    setAdvancing(accountId)
    try {
      await api.post(`/api/v1/deployment/${accountId}/advance`)
      await fetchPhases()
    } catch (err) {
      console.error('Failed to advance phase', err)
    } finally {
      setAdvancing(null)
    }
  }

  const revertPhase = async (accountId: string) => {
    if (!confirm('Revert to the previous deployment phase?')) return
    try {
      await api.post(`/api/v1/deployment/${accountId}/revert`)
      await fetchPhases()
    } catch (err) {
      console.error('Failed to revert phase', err)
    }
  }

  if (loading) {
    return <div className="p-6 text-muted-foreground">Loading deployment data...</div>
  }

  return (
    <div className="p-6 space-y-6">
      <h1 className="text-2xl font-bold">Capital Deployment</h1>

      {/* Phase Progress */}
      <div className="border border-border rounded-lg p-4">
        <h2 className="text-lg font-semibold mb-4">Deployment Phases</h2>
        <div className="flex items-center gap-2 mb-6">
          {PHASE_LABELS.map((label, i) => (
            <div key={i} className="flex items-center gap-2">
              <div className={`w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold ${
                phases.some(p => p.current_phase > i) ? 'bg-profit text-black'
                : phases.some(p => p.current_phase === i) ? 'bg-primary text-white'
                : 'bg-muted text-muted-foreground'
              }`}>
                {i + 1}
              </div>
              <span className="text-xs text-muted-foreground hidden md:inline">{label}</span>
              {i < PHASE_LABELS.length - 1 && <div className="w-8 h-0.5 bg-border" />}
            </div>
          ))}
        </div>
      </div>

      {/* Per-Account Status */}
      {phases.map((phase) => (
        <div key={phase.account_id} className="border border-border rounded-lg p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-semibold">{phase.account_name}</h3>
            <span className="text-sm text-muted-foreground">
              Phase {phase.current_phase + 1}: {PHASE_LABELS[phase.current_phase] || 'Unknown'}
            </span>
          </div>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-4">
            <div><div className="text-xs text-muted-foreground">Capital</div><div className="font-bold">{phase.capital_pct}%</div></div>
            <div><div className="text-xs text-muted-foreground">Max Positions</div><div className="font-bold">{phase.max_positions}</div></div>
            <div><div className="text-xs text-muted-foreground">Phase P&L</div><div className={`font-bold ${phase.phase_pnl >= 0 ? 'text-profit' : 'text-loss'}`}>₹{phase.phase_pnl.toLocaleString('en-IN')}</div></div>
            <div><div className="text-xs text-muted-foreground">Started</div><div className="font-bold text-sm">{phase.phase_start_date || 'N/A'}</div></div>
          </div>
          <div className="flex gap-2">
            <button
              onClick={() => advancePhase(phase.account_id)}
              disabled={advancing === phase.account_id}
              className="px-3 py-1.5 text-sm bg-primary text-white rounded hover:bg-primary/90 disabled:opacity-50"
            >
              {advancing === phase.account_id ? 'Advancing...' : 'Advance Phase'}
            </button>
            <button
              onClick={() => revertPhase(phase.account_id)}
              className="px-3 py-1.5 text-sm border border-border rounded hover:bg-muted"
            >
              Revert Phase
            </button>
          </div>
        </div>
      ))}
      {phases.length === 0 && (
        <div className="text-center text-muted-foreground py-8">No accounts configured</div>
      )}
    </div>
  )
}
