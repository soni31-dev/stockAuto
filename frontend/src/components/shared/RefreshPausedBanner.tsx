import { useRefreshPaused } from '@/hooks/usePolling'

export default function RefreshPausedBanner() {
  if (!useRefreshPaused()) return null
  return (
    <div role="status" className="bg-yellow-500/20 text-yellow-300 text-center py-1.5 text-sm">
      Refresh paused: too many requests. The figures below may be out of date; they will
      update again shortly.
    </div>
  )
}
