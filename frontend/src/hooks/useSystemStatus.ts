import { useState, useEffect, useCallback } from 'react'
import { usePolling } from '@/hooks/usePolling'
import api from '@/lib/api'
import { API_BASE_URL } from '@/lib/constants'
import type { SystemStatusResponse, AlertEntry } from '@/lib/types'

export function useSystemStatus() {
  const [status, setStatus] = useState<SystemStatusResponse | null>(null)
  const [alerts, setAlerts] = useState<AlertEntry[]>([])
  const [isLoading, setIsLoading] = useState(true)

  const fetchStatus = useCallback(async () => {
    try {
      const response = await api.get<SystemStatusResponse>(`${API_BASE_URL}/system/status`)
      setStatus(response.data)
    } catch {
      // Auth interceptor handles 401
    }
  }, [])

  const fetchAlerts = useCallback(async () => {
    try {
      const response = await api.get<{ alerts: AlertEntry[]; count: number }>(
        `${API_BASE_URL}/system/alerts`
      )
      setAlerts(response.data.alerts)
    } catch {
      // handled by interceptor
    }
  }, [])

  const fetchAll = useCallback(async () => {
    setIsLoading(true)
    await Promise.all([fetchStatus(), fetchAlerts()])
    setIsLoading(false)
  }, [fetchStatus, fetchAlerts])

  useEffect(() => {
    // isLoading already starts true, so the initial load must not set it
    // synchronously here — that would trigger a cascading render.
    let cancelled = false
    // These only setState after awaiting the network, so no cascading render
    // actually occurs — the rule cannot see past the async boundary.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    Promise.all([fetchStatus(), fetchAlerts()]).then(() => {
      if (!cancelled) setIsLoading(false)
    })

    return () => {
      cancelled = true
    }
  }, [fetchStatus, fetchAlerts])
  usePolling(fetchStatus, 5000)

  return { status, alerts, isLoading, refresh: fetchAll }
}
