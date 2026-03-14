import { useState, useEffect, useCallback, useRef } from 'react'
import api from '@/lib/api'
import { API_BASE_URL } from '@/lib/constants'

export function useKillSwitch() {
  const [globalStop, setGlobalStop] = useState(false)
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null)

  const fetchState = useCallback(async () => {
    try {
      const response = await api.get(`${API_BASE_URL}/system/status`)
      const ks = response.data.kill_switch_status
      if (ks && typeof ks.global_stop === 'boolean') {
        setGlobalStop(ks.global_stop)
      }
    } catch {
      // Auth interceptor handles 401
    }
  }, [])

  useEffect(() => {
    fetchState()

    intervalRef.current = setInterval(() => {
      fetchState()
    }, 5000)

    return () => {
      if (intervalRef.current) {
        clearInterval(intervalRef.current)
      }
    }
  }, [fetchState])

  const activateKillSwitch = useCallback(async (): Promise<boolean> => {
    setIsLoading(true)
    setError(null)
    try {
      const response = await api.post(`${API_BASE_URL}/trading/killall`)
      if (response.data.success) {
        setGlobalStop(true)
        return true
      }
      return false
    } catch {
      setError('Failed to activate kill switch')
      return false
    } finally {
      setIsLoading(false)
    }
  }, [])

  const resumeTrading = useCallback(async (): Promise<boolean> => {
    setIsLoading(true)
    setError(null)
    try {
      const response = await api.post(`${API_BASE_URL}/trading/resumeall`)
      if (response.data.success) {
        setGlobalStop(false)
        return true
      }
      return false
    } catch {
      setError('Failed to resume trading')
      return false
    } finally {
      setIsLoading(false)
    }
  }, [])

  return { globalStop, isLoading, error, activateKillSwitch, resumeTrading }
}
