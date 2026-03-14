import { useState, useRef, useCallback } from 'react'
import api from '@/lib/api'
import { API_BASE_URL } from '@/lib/constants'
import type { ConfidenceBreakdownResponse } from '@/lib/types'

export function useConfidenceBreakdown() {
  const cache = useRef<Record<number, ConfidenceBreakdownResponse>>({})
  const [breakdown, setBreakdown] = useState<ConfidenceBreakdownResponse | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const fetchBreakdown = useCallback(async (positionId: number) => {
    if (cache.current[positionId]) {
      setBreakdown(cache.current[positionId])
      setError(null)
      return
    }

    setIsLoading(true)
    setError(null)

    try {
      const response = await api.get<ConfidenceBreakdownResponse>(
        `${API_BASE_URL}/positions/${positionId}/confidence`
      )
      cache.current[positionId] = response.data
      setBreakdown(response.data)
    } catch (err: unknown) {
      const status = (err as { response?: { status?: number } })?.response?.status
      if (status === 404) {
        setError('not_found')
      } else {
        setError('fetch_error')
      }
      setBreakdown(null)
    } finally {
      setIsLoading(false)
    }
  }, [])

  const clearBreakdown = useCallback(() => {
    setBreakdown(null)
    setError(null)
  }, [])

  return { breakdown, isLoading, error, fetchBreakdown, clearBreakdown }
}
