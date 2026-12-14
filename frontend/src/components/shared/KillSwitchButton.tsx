import { useEffect, useState } from 'react'
import api from '@/lib/api'
import type { PositionListResponse, Position } from '@/lib/types'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Loader2 } from 'lucide-react'
import { toast } from 'sonner'

interface KillSwitchButtonProps {
  globalStop: boolean
  isLoading: boolean
  onActivate: () => Promise<boolean>
  onResume: () => Promise<boolean>
}

export default function KillSwitchButton({
  globalStop,
  isLoading,
  onActivate,
  onResume,
}: KillSwitchButtonProps) {
  const [dialogOpen, setDialogOpen] = useState(false)
  const [open, setOpen] = useState<Position[] | null>(null)

  // What is open, so the user can decide what to close themselves.
  useEffect(() => {
    if (!dialogOpen) return
    api
      .get<PositionListResponse>('/api/v1/positions')
      .then((res) => setOpen(res.data.positions))
      .catch(() => setOpen(null))
  }, [dialogOpen])

  const handleConfirm = async () => {
    const isResume = globalStop
    const success = isResume ? await onResume() : await onActivate()
    setDialogOpen(false)
    if (success) {
      if (isResume) {
        toast.success('Trading resumed')
      } else {
        toast.error('Kill switch on: no new orders. Open positions were NOT closed.')
      }
    } else {
      toast.error(isResume ? 'Failed to resume trading' : 'Failed to activate kill switch')
    }
  }

  return (
    <>
      <Button
        onClick={() => setDialogOpen(true)}
        disabled={isLoading}
        className={
          globalStop
            ? 'bg-profit hover:bg-profit/90 text-white font-bold h-12 px-4 text-sm'
            : 'bg-[#FF1744] hover:bg-[#FF1744]/90 text-white font-bold h-12 px-4 text-sm'
        }
      >
        {isLoading ? (
          <Loader2 className="h-4 w-4 animate-spin" />
        ) : globalStop ? (
          'RESUME'
        ) : (
          'KILL SWITCH'
        )}
      </Button>

      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent showCloseButton={false}>
          <DialogHeader>
            <DialogTitle>
              {globalStop ? 'Resume All Trading?' : 'Emergency Stop Trading?'}
            </DialogTitle>
            <DialogDescription>
              {globalStop
                ? 'Resume all trading? The system will begin scanning for new trade entries.'
                : 'Stops all new orders for every account, at once. Open positions are NOT closed: they keep their stop-losses, and closing them is up to you.'}
            </DialogDescription>
          </DialogHeader>
          {!globalStop && (
            <div className="text-sm" aria-label="Open positions">
              <p className="font-medium mb-1">Open now:</p>
              {open === null ? (
                <p className="text-muted-foreground">Can't list them here: check FYERS.</p>
              ) : open.length === 0 ? (
                <p className="text-muted-foreground">No open positions.</p>
              ) : (
                <ul className="space-y-0.5">
                  {open.map((p) => (
                    <li key={`${p.account_id}-${p.id}-${p.symbol}`} className="font-mono">
                      {p.symbol.replace('NSE:', '').replace('-EQ', '')} · {p.direction} {p.quantity}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={() => setDialogOpen(false)} disabled={isLoading}>
              Cancel
            </Button>
            <Button
              onClick={handleConfirm}
              disabled={isLoading}
              className={
                globalStop
                  ? 'bg-profit hover:bg-profit/90 text-white'
                  : 'bg-[#FF1744] hover:bg-[#FF1744]/90 text-white'
              }
            >
              {isLoading ? (
                <Loader2 className="h-4 w-4 animate-spin mr-2" />
              ) : null}
              {globalStop ? 'Resume Trading' : 'Stop all new orders'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}
