import { useState, useEffect, useCallback, useRef } from 'react'
import api from '@/lib/api'
import { API_BASE_URL } from '@/lib/constants'
import type { SystemStatusResponse, AlertEntry } from '@/lib/types'

export function useSystemStatus() {
  const [status, setStatus] = useState<SystemStatusResponse | null>(null)
  const [alerts, setAlerts] = useState<AlertEntry[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null)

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
    fetchAll()

    // Auto-refresh every 5 seconds
    intervalRef.current = setInterval(() => {
      fetchStatus()
    }, 5000)

    return () => {
      if (intervalRef.current) {
        clearInterval(intervalRef.current)
      }
    }
  }, [fetchAll, fetchStatus])

  return { status, alerts, isLoading, refresh: fetchAll }
}
