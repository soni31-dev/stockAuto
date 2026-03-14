import { useState } from 'react'
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Eye, Trash2, Loader2 } from 'lucide-react'
import type { BacktestJob } from '@/lib/types'
import { BacktestStatusBadge } from './BacktestStatusBadge'

function formatDate(isoStr: string): string {
  const d = new Date(isoStr)
  return d.toLocaleDateString('en-IN', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

interface BacktestJobListProps {
  jobs: BacktestJob[]
  isLoading: boolean
  selectedJobId: string | null
  onSelect: (jobId: string) => void
  onDelete: (jobId: string) => Promise<boolean>
}

export default function BacktestJobList({
  jobs,
  isLoading,
  selectedJobId,
  onSelect,
  onDelete,
}: BacktestJobListProps) {
  const [deleteTarget, setDeleteTarget] = useState<BacktestJob | null>(null)
  const [deleting, setDeleting] = useState(false)

  const handleDelete = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    await onDelete(deleteTarget.id)
    setDeleting(false)
    setDeleteTarget(null)
  }

  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Recent Jobs</CardTitle>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="flex items-center justify-center py-6">
              <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
            </div>
          ) : jobs.length === 0 ? (
            <p className="text-xs text-muted-foreground text-center py-4">
              No backtest jobs yet
            </p>
          ) : (
            <div className="space-y-1 max-h-[300px] overflow-y-auto">
              {jobs.map((job) => (
                <div
                  key={job.id}
                  className={`flex items-center justify-between rounded-md px-2 py-1.5 text-xs ${
                    selectedJobId === job.id ? 'bg-primary/10 border border-primary/30' : 'hover:bg-muted/50'
                  }`}
                >
                  <div className="flex items-center gap-2 min-w-0 flex-1">
                    <span className="truncate font-medium">{job.name}</span>
                    <BacktestStatusBadge status={job.status} />
                  </div>
                  <div className="flex items-center gap-1 ml-2">
                    <span className="text-muted-foreground whitespace-nowrap">
                      {formatDate(job.created_at)}
                    </span>
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      onClick={() => onSelect(job.id)}
                    >
                      <Eye className="h-3 w-3" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      onClick={() => setDeleteTarget(job)}
                    >
                      <Trash2 className="h-3 w-3 text-loss" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <Dialog open={!!deleteTarget} onOpenChange={(open) => !open && setDeleteTarget(null)}>
        <DialogContent showCloseButton={false}>
          <DialogHeader>
            <DialogTitle>Delete Backtest Job?</DialogTitle>
            <DialogDescription>
              Delete "{deleteTarget?.name}"? This will remove the job and all its results.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDeleteTarget(null)} disabled={deleting}>
              Cancel
            </Button>
            <Button onClick={handleDelete} disabled={deleting} className="bg-loss hover:bg-loss/90 text-white">
              {deleting && <Loader2 className="h-4 w-4 animate-spin mr-2" />}
              Delete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}
