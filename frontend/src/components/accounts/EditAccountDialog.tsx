import { useState, useEffect, type FormEvent } from 'react'
import axios from 'axios'
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
  DialogClose,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Button } from '@/components/ui/button'
import { Alert, AlertDescription } from '@/components/ui/alert'
import type { Account, AccountUpdatePayload } from '@/lib/types'

interface EditAccountDialogProps {
  account: Account | null
  open: boolean
  onOpenChange: (open: boolean) => void
  onSubmit: (id: string, payload: AccountUpdatePayload) => Promise<unknown>
}

export default function EditAccountDialog({
  account,
  open,
  onOpenChange,
  onSubmit,
}: EditAccountDialogProps) {
  const [capitalAmount, setCapitalAmount] = useState('')
  const [apiSecret, setApiSecret] = useState('')
  const [fyersId, setFyersId] = useState('')
  const [totpSecret, setTotpSecret] = useState('')
  const [pin, setPin] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (account) {
      setCapitalAmount(account.capital_amount)
      setFyersId(account.fyers_id || '')
      setApiSecret('')
      setTotpSecret('')
      setPin('')
      setError('')
    }
  }, [account])

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (!account) return
    setError('')
    setLoading(true)
    try {
      const payload: AccountUpdatePayload = {}
      const newCapital = parseFloat(capitalAmount)
      const currentCapital = parseFloat(account.capital_amount)
      if (!isNaN(newCapital) && newCapital !== currentCapital) payload.capital_amount = newCapital
      if (apiSecret) payload.api_secret = apiSecret
      if (fyersId && fyersId !== account.fyers_id) payload.fyers_id = fyersId
      if (totpSecret) payload.totp_secret = totpSecret
      if (pin) payload.pin = pin

      if (Object.keys(payload).length === 0) { onOpenChange(false); return }
      await onSubmit(account.id, payload)
      onOpenChange(false)
    } catch (err: unknown) {
      if (axios.isAxiosError(err) && err.response?.data?.detail) {
        setError(err.response.data.detail)
      } else {
        setError('Failed to update account')
      }
    } finally {
      setLoading(false)
    }
  }

  const missingTotp = account && (!account.has_totp || !account.fyers_id)

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="bg-card border-border max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Edit: {account?.account_name}</DialogTitle>
        </DialogHeader>
        {missingTotp && (
          <Alert className="border-amber-500 bg-amber-500/10">
            <AlertDescription className="text-amber-400 text-xs">
              Auto-login credentials are incomplete. Add FYERS Client ID, TOTP Secret and PIN below to enable seamless daily reconnection.
            </AlertDescription>
          </Alert>
        )}
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="edit-capital">Capital Amount (₹)</Label>
            <Input
              id="edit-capital"
              type="number"
              step="0.01"
              min="1"
              value={capitalAmount}
              onChange={(e) => setCapitalAmount(e.target.value)}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="edit-api-secret">
              New Secret ID <span className="text-muted-foreground text-xs">(leave blank to keep)</span>
            </Label>
            <Input
              id="edit-api-secret"
              type="password"
              value={apiSecret}
              onChange={(e) => setApiSecret(e.target.value)}
              placeholder="*****"
            />
          </div>

          <div className="border-t border-border pt-4">
            <p className="text-sm font-medium mb-1">Auto-Login Credentials</p>
            <p className="text-xs text-muted-foreground mb-3">Leave blank to keep existing values.</p>
            <div className="space-y-3">
              <div className="space-y-2">
                <Label htmlFor="edit-fyers-id">FYERS Client ID</Label>
                <Input
                  id="edit-fyers-id"
                  value={fyersId}
                  onChange={(e) => setFyersId(e.target.value)}
                  placeholder="e.g. FAI46281"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="edit-totp">
                  TOTP Secret {account?.has_totp && <span className="text-profit text-xs ml-1">✓ set</span>}
                </Label>
                <Input
                  id="edit-totp"
                  type="password"
                  value={totpSecret}
                  onChange={(e) => setTotpSecret(e.target.value)}
                  placeholder="Enter new TOTP secret to update"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="edit-pin">PIN</Label>
                <Input
                  id="edit-pin"
                  type="password"
                  value={pin}
                  onChange={(e) => setPin(e.target.value)}
                  placeholder="4-digit FYERS PIN"
                  maxLength={4}
                />
              </div>
            </div>
          </div>

          {error && (
            <Alert variant="destructive">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
          <DialogFooter>
            <DialogClose>
              <Button type="button" variant="outline">Cancel</Button>
            </DialogClose>
            <Button type="submit" disabled={loading}>
              {loading ? 'Saving…' : 'Save Changes'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
