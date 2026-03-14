import { useState } from 'react'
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

  const handleConfirm = async () => {
    const isResume = globalStop
    const success = isResume ? await onResume() : await onActivate()
    setDialogOpen(false)
    if (success) {
      if (isResume) {
        toast.success('Trading resumed')
      } else {
        toast.error('Kill switch activated — all trading halted')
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
                : 'Open positions will remain with stop-losses active.'}
            </DialogDescription>
          </DialogHeader>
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
              {globalStop ? 'Resume Trading' : 'Stop All Trading'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}
