import { useState } from 'react'
import { Card, CardHeader, CardTitle, CardAction, CardContent } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Plus, Pencil, Trash2, Loader2, Calendar } from 'lucide-react'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { toast } from 'sonner'
import api from '@/lib/api'
import { API_BASE_URL, EVENT_TYPE_LABELS } from '@/lib/constants'
import type { CalendarEvent } from '@/lib/types'
import EventFormDialog from './EventFormDialog'

function riskBadgeClass(level: string) {
  switch (level) {
    case 'HIGH':
      return 'bg-loss/20 text-loss border-loss/30'
    case 'MEDIUM':
      return 'bg-warning/20 text-warning border-warning/30'
    case 'LOW':
      return 'bg-profit/20 text-profit border-profit/30'
    default:
      return ''
  }
}

function isToday(dateStr: string): boolean {
  const today = new Date()
  // Use local date (not UTC) to match IST event dates correctly
  const y = today.getFullYear()
  const m = String(today.getMonth() + 1).padStart(2, '0')
  const d = String(today.getDate()).padStart(2, '0')
  return dateStr === `${y}-${m}-${d}`
}

function formatDate(dateStr: string): string {
  const d = new Date(dateStr + 'T00:00:00')
  return d.toLocaleDateString('en-IN', { weekday: 'short', month: 'short', day: 'numeric' })
}

function formatTime(timeStr: string | null): string {
  if (!timeStr) return 'All Day'
  // time comes as "HH:MM:SS" or "HH:MM"
  const parts = timeStr.split(':')
  const h = parseInt(parts[0], 10)
  const m = parts[1]
  const ampm = h >= 12 ? 'PM' : 'AM'
  const h12 = h % 12 || 12
  return `${h12}:${m} ${ampm}`
}

interface UpcomingEventsPanelProps {
  events: CalendarEvent[]
  isLoading: boolean
  error: string | null
  onRefetch: () => void
}

export default function UpcomingEventsPanel({
  events,
  isLoading,
  error,
  onRefetch,
}: UpcomingEventsPanelProps) {
  const [formOpen, setFormOpen] = useState(false)
  const [editingEvent, setEditingEvent] = useState<CalendarEvent | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<CalendarEvent | null>(null)
  const [deleting, setDeleting] = useState(false)

  const handleFormSaved = () => {
    setFormOpen(false)
    setEditingEvent(null)
    onRefetch()
  }

  const handleEdit = (event: CalendarEvent) => {
    setEditingEvent(event)
    setFormOpen(true)
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      await api.delete(`${API_BASE_URL}/events/${deleteTarget.id}`)
      toast.success(`Event "${EVENT_TYPE_LABELS[deleteTarget.event_type] || deleteTarget.event_type}" deleted`)
      setDeleteTarget(null)
      onRefetch()
    } catch {
      toast.error('Failed to delete event')
    } finally {
      setDeleting(false)
    }
  }

  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Calendar className="h-4 w-4 text-muted-foreground" />
            Upcoming Events
          </CardTitle>
          <CardAction>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setEditingEvent(null)
                setFormOpen(true)
              }}
            >
              <Plus className="h-3 w-3 mr-1" />
              Add Event
            </Button>
          </CardAction>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="flex items-center justify-center py-8">
              <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
            </div>
          ) : error ? (
            <p className="text-sm text-loss text-center py-6">{error}</p>
          ) : events.length === 0 ? (
            <p className="text-sm text-muted-foreground text-center py-6">
              No upcoming events in the next 7 days
            </p>
          ) : (
            <div className="max-h-[300px] overflow-y-auto space-y-1">
              {events.map((event) => {
                const today = isToday(event.event_date)
                return (
                  <div
                    key={event.id}
                    className={`flex items-center gap-3 rounded-md px-2 py-1.5 text-sm ${
                      today
                        ? 'bg-warning/20 border-l-2 border-warning'
                        : 'hover:bg-muted/50'
                    }`}
                  >
                    {/* Date & Time */}
                    <div className="min-w-[100px] text-xs text-muted-foreground">
                      <div className={today ? 'font-bold text-warning' : ''}>
                        {formatDate(event.event_date)}
                      </div>
                      <div>{formatTime(event.event_time)}</div>
                    </div>

                    {/* Symbol */}
                    <div className="min-w-[60px] text-xs font-mono">
                      {event.symbol || 'Global'}
                    </div>

                    {/* Event Type */}
                    <Badge variant="secondary" className="text-[10px]">
                      {EVENT_TYPE_LABELS[event.event_type] || event.event_type}
                    </Badge>

                    {/* Risk Level */}
                    <Badge variant="outline" className={`text-[10px] ${riskBadgeClass(event.risk_level)}`}>
                      {event.risk_level}
                    </Badge>

                    {/* Adjustment Badges */}
                    <div className="flex items-center gap-1 flex-1">
                      {event.confidence_adjustment !== 0 && (
                        <Badge
                          variant="outline"
                          className={`text-[10px] ${
                            event.confidence_adjustment < 0
                              ? 'text-loss border-loss/30'
                              : 'text-profit border-profit/30'
                          }`}
                        >
                          {event.confidence_adjustment > 0 ? '+' : ''}
                          {event.confidence_adjustment} pts
                        </Badge>
                      )}
                      {event.position_size_multiplier < 1.0 && (
                        <Badge variant="outline" className="text-[10px] text-warning border-warning/30">
                          {Math.round(event.position_size_multiplier * 100)}% size
                        </Badge>
                      )}
                      {!event.trading_enabled && (
                        <Badge variant="destructive" className="text-[10px]">
                          BLOCKED
                        </Badge>
                      )}
                    </div>

                    {/* Actions */}
                    <div className="flex items-center gap-1">
                      <Button
                        variant="ghost"
                        size="icon-sm"
                        onClick={() => handleEdit(event)}
                      >
                        <Pencil className="h-3 w-3" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon-sm"
                        onClick={() => setDeleteTarget(event)}
                      >
                        <Trash2 className="h-3 w-3 text-loss" />
                      </Button>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Event Form Dialog (create/edit) */}
      <EventFormDialog
        open={formOpen}
        onOpenChange={(open) => {
          setFormOpen(open)
          if (!open) setEditingEvent(null)
        }}
        event={editingEvent}
        onSaved={handleFormSaved}
      />

      {/* Delete Confirmation Dialog */}
      <Dialog open={!!deleteTarget} onOpenChange={(open) => !open && setDeleteTarget(null)}>
        <DialogContent showCloseButton={false}>
          <DialogHeader>
            <DialogTitle>Delete Event?</DialogTitle>
            <DialogDescription>
              Delete "{EVENT_TYPE_LABELS[deleteTarget?.event_type ?? ''] || deleteTarget?.event_type}" on{' '}
              {deleteTarget?.event_date}? This action cannot be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDeleteTarget(null)} disabled={deleting}>
              Cancel
            </Button>
            <Button
              onClick={handleDelete}
              disabled={deleting}
              className="bg-loss hover:bg-loss/90 text-white"
            >
              {deleting && <Loader2 className="h-4 w-4 animate-spin mr-2" />}
              Delete
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}
