import { useEffect, useRef, useSyncExternalStore } from 'react'
import { isRefreshPaused, onRefreshChange } from '@/lib/refreshPause'

/** Calls ``fn`` every ``ms``, except while refreshing is paused (HTTP 429). */
export function usePolling(fn: () => unknown, ms: number) {
  const latest = useRef(fn)
  useEffect(() => {
    latest.current = fn
  })
  useEffect(() => {
    const id = setInterval(() => {
      if (!isRefreshPaused()) latest.current()
    }, ms)
    const stop = onRefreshChange(() => {
      if (!isRefreshPaused()) latest.current() // catch up straight away
    })
    return () => {
      clearInterval(id)
      stop()
    }
  }, [ms])
}

export function useRefreshPaused(): boolean {
  return useSyncExternalStore(onRefreshChange, isRefreshPaused)
}
