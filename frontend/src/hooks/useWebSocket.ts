import { useState, useEffect, useRef, useCallback } from 'react'
import api from '@/lib/api'
import { isRefreshPaused } from '@/lib/refreshPause'

export type ConnectionStatus = 'connecting' | 'connected' | 'disconnected' | 'polling'

interface UseWebSocketOptions {
  url: string
  token: string | null
  fallbackRestUrl: string
  enabled?: boolean
}

interface UseWebSocketReturn<T> {
  data: T | null
  status: ConnectionStatus
  error: string | null
}

const MAX_RECONNECT_ATTEMPTS = 3
const RECONNECT_BASE_DELAY = 1000
const MAX_RECONNECT_DELAY = 30000
const POLL_INTERVAL = 5000

export function useWebSocket<T>({
  url,
  token,
  fallbackRestUrl,
  enabled = true,
}: UseWebSocketOptions): UseWebSocketReturn<T> {
  const [data, setData] = useState<T | null>(null)
  const [status, setStatus] = useState<ConnectionStatus>('disconnected')
  const [error, setError] = useState<string | null>(null)

  const wsRef = useRef<WebSocket | null>(null)
  const reconnectAttemptsRef = useRef(0)
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null)
  // Stabilize mutable values via refs to avoid infinite useEffect loops
  const urlRef = useRef(url)
  const tokenRef = useRef(token)
  const fallbackRef = useRef(fallbackRestUrl)

  const cleanup = useCallback(() => {
    if (wsRef.current) {
      wsRef.current.onclose = null
      wsRef.current.onerror = null
      wsRef.current.onmessage = null
      wsRef.current.close()
      wsRef.current = null
    }
    if (reconnectTimerRef.current) {
      clearTimeout(reconnectTimerRef.current)
      reconnectTimerRef.current = null
    }
    if (pollTimerRef.current) {
      clearInterval(pollTimerRef.current)
      pollTimerRef.current = null
    }
  }, [])

  const startPolling = useCallback(() => {
    if (pollTimerRef.current) return
    setStatus('polling')
    setError('Live updates paused — falling back to polling')

    const poll = async () => {
      if (isRefreshPaused()) return
      try {
        const response = await api.get<T>(fallbackRef.current)
        setData(response.data)
      } catch {
        // Polling failure is not critical — will retry next interval
      }
    }
    poll()
    pollTimerRef.current = setInterval(poll, POLL_INTERVAL)
  }, [])

  // Holds the latest connect() so the reconnect timer can call it without
  // referencing connect inside its own initializer.
  const connectRef = useRef<() => void>(() => {})

  const connect = useCallback(() => {
    const currentToken = tokenRef.current
    if (!currentToken || !enabled) return

    cleanup()
    setStatus('connecting')

    const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const wsUrl = `${wsProtocol}//${window.location.host}${urlRef.current}?token=${currentToken}`

    const ws = new WebSocket(wsUrl)
    wsRef.current = ws

    ws.onopen = () => {
      setStatus('connected')
      setError(null)
      reconnectAttemptsRef.current = 0
    }

    ws.onmessage = (event) => {
      try {
        const parsed = JSON.parse(event.data) as T
        setData(parsed)
      } catch {
        // Ignore unparseable messages
      }
    }

    ws.onclose = () => {
      if (reconnectAttemptsRef.current < MAX_RECONNECT_ATTEMPTS) {
        const delay = Math.min(
          RECONNECT_BASE_DELAY * Math.pow(2, reconnectAttemptsRef.current),
          MAX_RECONNECT_DELAY
        )
        reconnectAttemptsRef.current++
        setStatus('disconnected')
        reconnectTimerRef.current = setTimeout(() => connectRef.current(), delay)
      } else {
        startPolling()
      }
    }

    ws.onerror = () => {
      ws.close()
    }
  }, [enabled, cleanup, startPolling])

  // Refs must be written after render, not during it.
  useEffect(() => {
    urlRef.current = url
    tokenRef.current = token
    fallbackRef.current = fallbackRestUrl
    connectRef.current = connect
  })

  useEffect(() => {
    if (token && enabled) {
      // Opening the socket on mount is the point of this hook; connect() marks
      // the status 'connecting', which is a deliberate one-off render.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      connect()
    }
    return cleanup
  }, [token, enabled, connect, cleanup])

  return { data, status, error }
}
