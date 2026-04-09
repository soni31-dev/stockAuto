import { useEffect, useState, useCallback } from 'react'
import api from '@/lib/api'

interface AuditEntry {
  id: string
  timestamp: string
  event_type: string
  account_id: string
  account_name: string
  symbol: string
  description: string
  confidence_score: number | null
}

interface AuditResponse {
  entries: AuditEntry[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

const EVENT_TYPES = [
  'ALL',
  'TRADE_DECISION',
  'TRADE_ENTRY',
  'TRADE_EXIT',
  'KILL_SWITCH',
  'CONFIG_CHANGE',
  'ERROR',
] as const

const EVENT_COLORS: Record<string, string> = {
  TRADE_DECISION: 'bg-blue-500/20 text-blue-400',
  TRADE_ENTRY: 'bg-profit/20 text-profit',
  TRADE_EXIT: 'bg-orange-500/20 text-orange-400',
  KILL_SWITCH: 'bg-loss/20 text-loss',
  CONFIG_CHANGE: 'bg-purple-500/20 text-purple-400',
  ERROR: 'bg-loss/20 text-loss',
}

const PAGE_SIZE = 50

export default function AuditTrail() {
  const [entries, setEntries] = useState<AuditEntry[]>([])
  const [total, setTotal] = useState(0)
  const [totalPages, setTotalPages] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [exporting, setExporting] = useState(false)

  // Filters
  const [eventType, setEventType] = useState('ALL')
  const [symbol, setSymbol] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [accountFilter, setAccountFilter] = useState('')
  const [accounts, setAccounts] = useState<{ id: string; account_name: string }[]>([])

  // Fetch accounts for dropdown
  useEffect(() => {
    const fetchAccounts = async () => {
      try {
        const res = await api.get('/api/v1/accounts')
        setAccounts(res.data.accounts || [])
      } catch (err) {
        console.error('Failed to fetch accounts', err)
      }
    }
    fetchAccounts()
  }, [])

  const fetchAudit = useCallback(async () => {
    setLoading(true)
    try {
      const params: Record<string, string | number> = {
        page,
        page_size: PAGE_SIZE,
      }
      if (eventType !== 'ALL') params.event_type = eventType
      if (symbol.trim()) params.symbol = symbol.trim()
      if (dateFrom) params.date_from = dateFrom
      if (dateTo) params.date_to = dateTo
      if (accountFilter) params.account_id = accountFilter

      const res = await api.get<AuditResponse>('/api/v1/audit', { params })
      setEntries(res.data.entries || [])
      setTotal(res.data.total || 0)
      setTotalPages(res.data.total_pages || 0)
    } catch (err) {
      console.error('Failed to fetch audit trail', err)
    } finally {
      setLoading(false)
    }
  }, [page, eventType, symbol, dateFrom, dateTo, accountFilter])

  useEffect(() => {
    fetchAudit()
  }, [fetchAudit])

  // Reset to page 1 when filters change
  const applyFilters = () => {
    if (page === 1) {
      fetchAudit()
    } else {
      setPage(1)
    }
  }

  const handleExportCsv = async () => {
    setExporting(true)
    try {
      const params: Record<string, string> = {}
      if (eventType !== 'ALL') params.event_type = eventType
      if (symbol.trim()) params.symbol = symbol.trim()
      if (dateFrom) params.date_from = dateFrom
      if (dateTo) params.date_to = dateTo
      if (accountFilter) params.account_id = accountFilter

      const res = await api.get('/api/v1/audit/export', {
        params,
        responseType: 'blob',
      })
      const url = window.URL.createObjectURL(new Blob([res.data]))
      const link = document.createElement('a')
      link.href = url
      link.setAttribute('download', `audit_trail_${new Date().toISOString().slice(0, 10)}.csv`)
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.URL.revokeObjectURL(url)
    } catch (err) {
      console.error('Failed to export CSV', err)
    } finally {
      setExporting(false)
    }
  }

  const formatTimestamp = (ts: string) => {
    try {
      return new Date(ts).toLocaleString('en-IN', {
        dateStyle: 'medium',
        timeStyle: 'medium',
      })
    } catch {
      return ts
    }
  }

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Audit Trail</h1>
          <p className="text-sm text-muted-foreground">SEBI Compliant — 5 Year Retention</p>
        </div>
        <button
          onClick={handleExportCsv}
          disabled={exporting}
          className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-sm font-medium hover:bg-primary/80 disabled:opacity-50"
        >
          {exporting ? 'Exporting...' : 'Export CSV'}
        </button>
      </div>

      {/* Filters */}
      <div className="border border-border rounded-lg p-4">
        <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-6 gap-3">
          <div>
            <label className="block text-xs text-muted-foreground mb-1">Date From</label>
            <input
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="w-full h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm dark:bg-input/30"
            />
          </div>
          <div>
            <label className="block text-xs text-muted-foreground mb-1">Date To</label>
            <input
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="w-full h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm dark:bg-input/30"
            />
          </div>
          <div>
            <label className="block text-xs text-muted-foreground mb-1">Event Type</label>
            <select
              value={eventType}
              onChange={(e) => setEventType(e.target.value)}
              className="w-full h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm dark:bg-input/30"
            >
              {EVENT_TYPES.map((et) => (
                <option key={et} value={et}>
                  {et === 'ALL' ? 'All Events' : et.replace(/_/g, ' ')}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs text-muted-foreground mb-1">Symbol</label>
            <input
              type="text"
              value={symbol}
              onChange={(e) => setSymbol(e.target.value)}
              placeholder="e.g. RELIANCE"
              className="w-full h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm dark:bg-input/30"
            />
          </div>
          <div>
            <label className="block text-xs text-muted-foreground mb-1">Account</label>
            <select
              value={accountFilter}
              onChange={(e) => setAccountFilter(e.target.value)}
              className="w-full h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm dark:bg-input/30"
            >
              <option value="">All Accounts</option>
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.account_name}
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-end">
            <button
              onClick={applyFilters}
              className="w-full h-8 rounded-lg bg-primary text-primary-foreground text-sm font-medium hover:bg-primary/80"
            >
              Search
            </button>
          </div>
        </div>
      </div>

      {/* Table */}
      <div className="border border-border rounded-lg overflow-hidden">
        {loading ? (
          <div className="flex items-center justify-center py-20">
            <span className="text-muted-foreground">Loading audit trail...</span>
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b border-border bg-muted/50">
                  <tr>
                    <th className="text-left px-4 py-2">Timestamp</th>
                    <th className="text-left px-4 py-2">Event Type</th>
                    <th className="text-left px-4 py-2">Account</th>
                    <th className="text-left px-4 py-2">Symbol</th>
                    <th className="text-left px-4 py-2">Description</th>
                    <th className="text-right px-4 py-2">Confidence</th>
                  </tr>
                </thead>
                <tbody>
                  {entries.map((entry) => (
                    <tr key={entry.id} className="border-b border-border hover:bg-muted/30">
                      <td className="px-4 py-2 text-muted-foreground whitespace-nowrap">
                        {formatTimestamp(entry.timestamp)}
                      </td>
                      <td className="px-4 py-2">
                        <span
                          className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-medium ${
                            EVENT_COLORS[entry.event_type] || 'bg-muted text-muted-foreground'
                          }`}
                        >
                          {entry.event_type.replace(/_/g, ' ')}
                        </span>
                      </td>
                      <td className="px-4 py-2">{entry.account_name || entry.account_id || '—'}</td>
                      <td className="px-4 py-2 font-medium">{entry.symbol || '—'}</td>
                      <td className="px-4 py-2 max-w-xs truncate" title={entry.description}>
                        {entry.description}
                      </td>
                      <td className="px-4 py-2 text-right">
                        {entry.confidence_score != null ? `${entry.confidence_score}%` : '—'}
                      </td>
                    </tr>
                  ))}
                  {entries.length === 0 && (
                    <tr>
                      <td colSpan={6} className="px-4 py-8 text-center text-muted-foreground">
                        No audit entries found
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            <div className="flex items-center justify-between px-4 py-3 border-t border-border">
              <span className="text-sm text-muted-foreground">
                Total records: {total.toLocaleString('en-IN')}
              </span>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  disabled={page <= 1}
                  className="px-3 py-1 rounded border border-border text-sm hover:bg-muted/50 disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  Previous
                </button>
                <span className="text-sm text-muted-foreground">
                  Page {page} of {totalPages || 1}
                </span>
                <button
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  disabled={page >= totalPages}
                  className="px-3 py-1 rounded border border-border text-sm hover:bg-muted/50 disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  Next
                </button>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
