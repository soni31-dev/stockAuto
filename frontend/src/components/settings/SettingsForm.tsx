import { useState } from 'react'
import { isAxiosError } from 'axios'
import { toast } from 'sonner'
import api from '@/lib/api'
import { getErrorDetail } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import type { TradingProfile } from '@/lib/types'

const LIVE_CONFIRM_PHRASE = 'UPDATE LIVE SETTINGS'

const FIELDS: { name: string; unit: string; hint: string }[] = [
  { name: 'total_capital', unit: '₹', hint: 'The most that can be invested at once' },
  { name: 'max_capital_per_trade', unit: '₹', hint: 'The largest single trade' },
  { name: 'min_trade_value', unit: '₹', hint: 'Smaller trades are skipped' },
  { name: 'daily_loss_limit', unit: '₹', hint: 'At this loss, everything is closed and trading stops for the day' },
  { name: 'max_risk_per_trade', unit: '₹', hint: 'Most a trade may lose at its stop, with charges' },
  { name: 'max_open_positions', unit: '', hint: 'Open at the same time' },
  { name: 'max_trades_per_day', unit: '', hint: 'New trades per day' },
  { name: 'min_net_profit', unit: '₹', hint: 'At the target, after charges' },
  { name: 'target_r', unit: 'R', hint: 'Exit all at this multiple of the risk to the stop' },
  { name: 'min_net_rr', unit: ': 1', hint: 'Net profit at target ÷ net loss at stop' },
  { name: 'confidence_threshold', unit: '/ 100', hint: 'Lowest score that is traded' },
]

interface SettingsFormProps {
  accountId: string
  accountName: string
  mode: 'PAPER' | 'LIVE'
  active: boolean
  saved: TradingProfile | null
  labels: Record<string, string>
  defaultConfidence: number
  readOnly: boolean
  fundsNote?: string
  onSaved: () => void
}

type FieldErrors = Record<string, string>

export default function SettingsForm({
  accountId, accountName, mode, active, saved, labels, defaultConfidence, readOnly,
  fundsNote, onSaved,
}: SettingsFormProps) {
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(FIELDS.map(({ name }) => [
      name,
      saved
        ? String(saved[name as keyof TradingProfile])
        : name === 'confidence_threshold' ? String(defaultConfidence)
          : name === 'target_r' ? '2' : '',
    ]))
  )
  const [partialExit, setPartialExit] = useState(saved?.partial_exit_1r ?? false)
  const [trailing, setTrailing] = useState(saved?.trailing_enabled ?? true)
  const [errors, setErrors] = useState<FieldErrors>({})
  const [message, setMessage] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [confirming, setConfirming] = useState(false)

  const save = async () => {
    setSaving(true)
    setConfirming(false)
    setErrors({})
    setMessage(null)
    try {
      await api.put(`/api/v1/trading-settings/${accountId}/${mode}`, {
        values: { ...values, partial_exit_1r: partialExit, trailing_enabled: trailing },
        confirm: mode === 'LIVE' ? LIVE_CONFIRM_PHRASE : undefined,
      })
      toast.success(`${mode} settings saved for ${accountName}`)
      onSaved()
    } catch (err) {
      const detail = isAxiosError(err) ? err.response?.data?.detail : undefined
      if (detail?.errors) {
        setErrors(detail.errors as FieldErrors)
        setMessage('Not saved — please fix the fields marked below.')
      } else {
        setMessage(`Not saved — ${getErrorDetail(err) ?? 'something went wrong'}`)
      }
    } finally {
      setSaving(false)
    }
  }

  const isLive = mode === 'LIVE'

  return (
    <Card className={`bg-card ${isLive ? 'border-loss/60' : 'border-border'}`}>
      <CardHeader className="pb-3">
        <CardTitle className="text-lg flex items-center gap-3">
          {isLive ? 'LIVE — real money' : 'PAPER — simulated'}
          {active && (
            <span className="px-2 py-0.5 rounded text-xs bg-primary/20 text-primary">active</span>
          )}
        </CardTitle>
        {!saved && (
          <p className="text-sm text-loss">
            Not set up yet. No new {mode.toLowerCase()} trades will open until this is saved.
          </p>
        )}
        {readOnly && (
          <p className="text-sm text-muted-foreground">Only the admin user can change these.</p>
        )}
      </CardHeader>
      <CardContent>
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            if (isLive) setConfirming(true)
            else save()
          }}
        >
          {message && <p role="alert" className="text-sm text-loss">{message}</p>}
          {FIELDS.map(({ name, unit, hint }) => {
            const id = `${mode}-${name}`
            const fieldError = errors[name]
            return (
              <div key={name}>
                <label htmlFor={id} className="text-sm font-medium">
                  {labels[name]} {unit && <span className="text-muted-foreground">({unit})</span>}
                </label>
                <div className="flex items-center gap-3 mt-1">
                  <Input
                    id={id}
                    inputMode="decimal"
                    className="max-w-40"
                    value={values[name]}
                    disabled={readOnly || saving}
                    aria-invalid={Boolean(fieldError)}
                    aria-describedby={`${id}-help`}
                    onChange={(e) => {
                      setValues((v) => ({ ...v, [name]: e.target.value }))
                      setConfirming(false)
                    }}
                  />
                  <span id={`${id}-help`} className="text-xs text-muted-foreground">
                    {name === 'total_capital' && fundsNote ? fundsNote : hint}
                  </span>
                </div>
                {fieldError && <p role="alert" className="text-xs text-loss mt-1">{fieldError}</p>}
              </div>
            )
          })}

          <div>
            <label htmlFor={`${mode}-partial_exit_1r`} className="text-sm font-medium flex items-center gap-2">
              <input
                id={`${mode}-partial_exit_1r`}
                type="checkbox"
                className="h-4 w-4 accent-primary"
                checked={partialExit}
                disabled={readOnly || saving}
                aria-describedby={`${mode}-partial_exit_1r-help`}
                onChange={(e) => {
                  setPartialExit(e.target.checked)
                  setConfirming(false)
                }}
              />
              {labels.partial_exit_1r}
            </label>
            <p id={`${mode}-partial_exit_1r-help`} className="text-xs text-muted-foreground mt-1">
              On: sell half once the profit equals the risk (1R), run the rest to the target.
              Off: run it all to the target or the stop.
            </p>
            {partialExit && Number(values.min_net_rr) >= 1.5 && (
              <p role="alert" className="text-xs text-yellow-400 mt-1">
                No trade can pass: selling half at 1R makes reward:risk 1.5 at best, before
                charges. Set the minimum reward:risk below 1.5.
              </p>
            )}
          </div>

          <div>
            <label htmlFor={`${mode}-trailing_enabled`} className="text-sm font-medium flex items-center gap-2">
              <input
                id={`${mode}-trailing_enabled`}
                type="checkbox"
                className="h-4 w-4 accent-primary"
                checked={trailing}
                disabled={readOnly || saving}
                aria-describedby={`${mode}-trailing_enabled-help`}
                onChange={(e) => {
                  setTrailing(e.target.checked)
                  setConfirming(false)
                }}
              />
              {labels.trailing_enabled}
            </label>
            <p id={`${mode}-trailing_enabled-help`} className="text-xs text-muted-foreground mt-1">
              On: once the profit equals the risk, move the stop to the previous candle.
            </p>
          </div>

          {confirming ? (
            <div className="border border-loss rounded-lg p-3 space-y-3">
              <p className="text-sm">
                Change the <strong>real-money</strong> limits for <strong>{accountName}</strong>?
              </p>
              <div className="flex gap-2">
                <Button type="button" variant="outline" onClick={() => setConfirming(false)}>
                  Cancel
                </Button>
                <Button type="button" variant="destructive" onClick={save}>
                  Yes, change live settings
                </Button>
              </div>
            </div>
          ) : (
            <Button type="submit" disabled={readOnly || saving}>
              {saving ? 'Saving...' : `Save ${mode} settings`}
            </Button>
          )}
        </form>
      </CardContent>
    </Card>
  )
}
