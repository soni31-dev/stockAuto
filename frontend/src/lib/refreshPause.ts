// When the API says "too many requests" (HTTP 429), automatic refreshing
// stops for a while instead of piling on more requests.

const DEFAULT_SECONDS = 60
const MAX_SECONDS = 300

let pausedUntil = 0
let backoff = 1 // doubles while it keeps happening
let timer: ReturnType<typeof setTimeout> | undefined
const listeners = new Set<() => void>()

export function isRefreshPaused(): boolean {
  return Date.now() < pausedUntil
}

/** Called for every 429. Retry-After is the server's own advice, in seconds. */
export function pauseRefresh(retryAfter?: string) {
  if (isRefreshPaused()) return // several requests failed together
  const base = Number(retryAfter) > 0 ? Number(retryAfter) : DEFAULT_SECONDS
  const seconds = Math.min(base * backoff, MAX_SECONDS)
  backoff = Math.min(backoff * 2, MAX_SECONDS)
  pausedUntil = Date.now() + seconds * 1000
  clearTimeout(timer)
  timer = setTimeout(resume, seconds * 1000)
  notify()
}

/** Called for every successful request. */
export function refreshWorks() {
  if (!isRefreshPaused()) backoff = 1
}

function resume() {
  pausedUntil = 0
  notify()
}

function notify() {
  listeners.forEach((l) => l())
}

/** Calls ``listener`` when refreshing pauses or resumes. */
export function onRefreshChange(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}
