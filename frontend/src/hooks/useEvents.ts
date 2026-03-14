import { useState, useEffect, useCallback, useRef } from 'react'
import api from '@/lib/api'
import { API_BASE_URL } from '@/lib/constants'
import type { CalendarEvent } from '@/lib/types'

const POLL_INTERVAL_MS = 60_000 // 60 seconds — events change infrequently

export function useEvents() {
  const [events, setEvents] = useState<CalendarEvent[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null)

  const fetchEvents = useCallback(async () => {
    try {
      const response = await api.get(`${API_BASE_URL}/events/upcoming`, {
        params: { days: 7 },
      })
      setEvents(
        (response.data.events as CalendarEvent[]).map((e) => ({
          ...e,
          position_size_multiplier: Number(e.position_size_multiplier),
        }))
      )
      setError(null)
    } catch {
      setError('Failed to load upcoming events')
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchEvents()

    intervalRef.current = setInterval(fetchEvents, POLL_INTERVAL_MS)

    return () => {
      if (intervalRef.current) {
        clearInterval(intervalRef.current)
      }
    }
  }, [fetchEvents])

  const refetch = useCallback(() => {
    setIsLoading(true)
    return fetchEvents()
  }, [fetchEvents])

  return { events, isLoading, error, refetch }
}
