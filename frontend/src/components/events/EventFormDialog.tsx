import { useState, useEffect } from 'react'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { Loader2 } from 'lucide-react'
import { toast } from 'sonner'
import api from '@/lib/api'
import { API_BASE_URL, EVENT_TYPES, RISK_LEVELS, EVENT_TYPE_LABELS } from '@/lib/constants'
import type { CalendarEvent } from '@/lib/types'

interface FormData {
  event_type: string
  event_date: string
  event_time: string
  symbol: string
  risk_level: string
  confidence_adjustment: number
  position_size_multiplier: number
  trading_enabled: boolean
  notes: string
}

function getInitialForm(): FormData {
  const now = new Date()
  const y = now.getFullYear()
  const m = String(now.getMonth() + 1).padStart(2, '0')
  const d = String(now.getDate()).padStart(2, '0')
  return {
    event_type: 'CUSTOM',
    event_date: `${y}-${m}-${d}`,
    event_time: '',
    symbol: '',
    risk_level: 'MEDIUM',
    confidence_adjustment: 0,
    position_size_multiplier: 1.0,
    trading_enabled: true,
    notes: '',
  }
}

interface EventFormDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  event: CalendarEvent | null
  onSaved: () => void
}

export default function EventFormDialog({
  open,
  onOpenChange,
  event,
  onSaved,
}: EventFormDialogProps) {
  const isEdit = !!event
  const [form, setForm] = useState<FormData>(getInitialForm)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (open) {
      if (event) {
        setForm({
          event_type: event.event_type,
          event_date: event.event_date,
          event_time: event.event_time || '',
          symbol: event.symbol || '',
          risk_level: event.risk_level,
          confidence_adjustment: event.confidence_adjustment,
          position_size_multiplier: Number(event.position_size_multiplier),
          trading_enabled: event.trading_enabled,
          notes: event.notes || '',
        })
      } else {
        setForm(getInitialForm())
      }
    }
  }, [open, event])

  const handleSubmit = async () => {
    if (!form.event_type || !form.event_date) {
      toast.error('Event type and date are required')
      return
    }
    if (form.confidence_adjustment < -20 || form.confidence_adjustment > 20) {
      toast.error('Confidence adjustment must be between -20 and 20')
      return
    }
    if (form.position_size_multiplier < 0 || form.position_size_multiplier > 1) {
      toast.error('Position size multiplier must be between 0 and 1')
      return
    }

    setSaving(true)
    try {
      const payload: Record<string, unknown> = {
        event_type: form.event_type,
        event_date: form.event_date,
        risk_level: form.risk_level,
        confidence_adjustment: form.confidence_adjustment,
        position_size_multiplier: form.position_size_multiplier,
        trading_enabled: form.trading_enabled,
      }
      if (form.event_time) payload.event_time = form.event_time
      if (form.symbol) payload.symbol = form.symbol
      if (form.notes) payload.notes = form.notes

      if (isEdit) {
        await api.patch(`${API_BASE_URL}/events/${event.id}`, payload)
        toast.success('Event updated')
      } else {
        await api.post(`${API_BASE_URL}/events`, payload)
        toast.success('Event created')
      }
      onSaved()
    } catch {
      toast.error(isEdit ? 'Failed to update event' : 'Failed to create event')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{isEdit ? 'Edit Event' : 'Add Event'}</DialogTitle>
        </DialogHeader>

        <div className="grid gap-3 py-2">
          {/* Event Type */}
          <div className="grid gap-1">
            <label className="text-xs text-muted-foreground">Event Type</label>
            <Select
              value={form.event_type}
              onValueChange={(val) => setForm((f) => ({ ...f, event_type: val ?? f.event_type }))}
            >
              <SelectTrigger className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {EVENT_TYPES.map((t) => (
                  <SelectItem key={t} value={t}>
                    {EVENT_TYPE_LABELS[t]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {/* Date and Time */}
          <div className="grid grid-cols-2 gap-2">
            <div className="grid gap-1">
              <label className="text-xs text-muted-foreground">Date</label>
              <input
                type="date"
                value={form.event_date}
                onChange={(e) => setForm((f) => ({ ...f, event_date: e.target.value }))}
                className="h-8 rounded-lg border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
              />
            </div>
            <div className="grid gap-1">
              <label className="text-xs text-muted-foreground">Time (optional)</label>
              <input
                type="time"
                value={form.event_time}
                onChange={(e) => setForm((f) => ({ ...f, event_time: e.target.value }))}
                className="h-8 rounded-lg border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
              />
            </div>
          </div>

          {/* Symbol and Risk Level */}
          <div className="grid grid-cols-2 gap-2">
            <div className="grid gap-1">
              <label className="text-xs text-muted-foreground">Symbol (blank = Global)</label>
              <input
                type="text"
                value={form.symbol}
                onChange={(e) => setForm((f) => ({ ...f, symbol: e.target.value.toUpperCase() }))}
                placeholder="e.g. RELIANCE"
                maxLength={20}
                className="h-8 rounded-lg border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
              />
            </div>
            <div className="grid gap-1">
              <label className="text-xs text-muted-foreground">Risk Level</label>
              <Select
                value={form.risk_level}
                onValueChange={(val) => setForm((f) => ({ ...f, risk_level: val ?? f.risk_level }))}
              >
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {RISK_LEVELS.map((r) => (
                    <SelectItem key={r} value={r}>
                      {r}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>

          {/* Confidence Adjustment and Position Size */}
          <div className="grid grid-cols-2 gap-2">
            <div className="grid gap-1">
              <label className="text-xs text-muted-foreground">Confidence Adj (-20 to +20)</label>
              <input
                type="number"
                value={form.confidence_adjustment}
                onChange={(e) =>
                  setForm((f) => ({ ...f, confidence_adjustment: parseInt(e.target.value) || 0 }))
                }
                min={-20}
                max={20}
                className="h-8 rounded-lg border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
              />
            </div>
            <div className="grid gap-1">
              <label className="text-xs text-muted-foreground">Position Size (0-1)</label>
              <input
                type="number"
                value={form.position_size_multiplier}
                onChange={(e) =>
                  setForm((f) => ({
                    ...f,
                    position_size_multiplier: parseFloat(e.target.value) || 0,
                  }))
                }
                min={0}
                max={1}
                step={0.05}
                className="h-8 rounded-lg border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
              />
            </div>
          </div>

          {/* Trading Enabled */}
          <div className="flex items-center justify-between">
            <label className="text-xs text-muted-foreground">Trading Enabled</label>
            <Switch
              checked={form.trading_enabled}
              onCheckedChange={(val) => setForm((f) => ({ ...f, trading_enabled: val }))}
            />
          </div>

          {/* Notes */}
          <div className="grid gap-1">
            <label className="text-xs text-muted-foreground">Notes (optional)</label>
            <textarea
              value={form.notes}
              onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))}
              rows={2}
              className="rounded-lg border border-input bg-transparent px-2 py-1 text-sm outline-none resize-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
            />
          </div>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={saving}>
            Cancel
          </Button>
          <Button onClick={handleSubmit} disabled={saving}>
            {saving && <Loader2 className="h-4 w-4 animate-spin mr-2" />}
            {isEdit ? 'Save Changes' : 'Create Event'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
