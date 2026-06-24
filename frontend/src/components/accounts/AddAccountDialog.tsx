import { useState, type FormEvent } from 'react'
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
import type { AccountCreatePayload } from '@/lib/types'

interface AddAccountDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  onSubmit: (payload: AccountCreatePayload) => Promise<unknown>
}

export default function AddAccountDialog({
  open,
  onOpenChange,
  onSubmit,
}: AddAccountDialogProps) {
  const [accountName, setAccountName] = useState('')
  const [fyersAppId, setFyersAppId] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [apiSecret, setApiSecret] = useState('')
  const [fyersId, setFyersId] = useState('')
  const [totpSecret, setTotpSecret] = useState('')
  const [pin, setPin] = useState('')
  const [capitalAmount, setCapitalAmount] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  function resetForm() {
    setAccountName('')
    setFyersAppId('')
    setApiKey('')
    setApiSecret('')
    setFyersId('')
    setTotpSecret('')
    setPin('')
    setCapitalAmount('')
    setError('')
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      await onSubmit({
        account_name: accountName,
        broker: 'fyers',
        fyers_app_id: fyersAppId,
        api_key: apiKey,
        api_secret: apiSecret,
        fyers_id: fyersId,
        totp_secret: totpSecret,
        pin: pin,
        capital_amount: parseFloat(capitalAmount),
      })
      resetForm()
      handleOpenChange(false)
    } catch (err: unknown) {
      if (axios.isAxiosError(err) && err.response?.data?.detail) {
        setError(err.response.data.detail)
      } else {
        setError('Failed to create account')
      }
    } finally {
      setLoading(false)
    }
  }

  function handleOpenChange(newOpen: boolean) {
    if (!newOpen) resetForm()
    onOpenChange(newOpen)
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="bg-card border-border max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Add FYERS Account</DialogTitle>
        </DialogHeader>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="add-name">Account Name</Label>
            <Input
              id="add-name"
              value={accountName}
              onChange={(e) => setAccountName(e.target.value)}
              placeholder="e.g. Primary Trading"
              required
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="add-app-id">App ID</Label>
            <Input
              id="add-app-id"
              value={fyersAppId}
              onChange={(e) => {
                setFyersAppId(e.target.value)
                setApiKey(e.target.value)
              }}
              placeholder="e.g. 1HYMPWBQJV-100"
              required
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="add-api-secret">Secret ID</Label>
            <Input
              id="add-api-secret"
              type="password"
              value={apiSecret}
              onChange={(e) => setApiSecret(e.target.value)}
              placeholder="Enter Secret ID from FYERS"
              required
            />
          </div>

          <div className="border-t border-border pt-4 mt-4">
            <p className="text-sm font-medium mb-1">Auto-Login Credentials</p>
            <p className="text-xs text-amber-400 mb-3">
              Required — without these the system cannot auto-reconnect daily.
            </p>
            <div className="space-y-3">
              <div className="space-y-2">
                <Label htmlFor="add-fyers-id">FYERS Client ID <span className="text-loss">*</span></Label>
                <Input
                  id="add-fyers-id"
                  value={fyersId}
                  onChange={(e) => setFyersId(e.target.value)}
                  placeholder="e.g. FAI46281"
                  required
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="add-totp">TOTP Secret <span className="text-loss">*</span></Label>
                <Input
                  id="add-totp"
                  type="password"
                  value={totpSecret}
                  onChange={(e) => setTotpSecret(e.target.value)}
                  placeholder="From FYERS 2FA setup — scan QR then copy base32 key"
                  required
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="add-pin">PIN <span className="text-loss">*</span></Label>
                <Input
                  id="add-pin"
                  type="password"
                  value={pin}
                  onChange={(e) => setPin(e.target.value)}
                  placeholder="4-digit FYERS PIN"
                  maxLength={4}
                  required
                />
              </div>
            </div>
          </div>

          <div className="space-y-2">
            <Label htmlFor="add-capital">Capital Amount (₹)</Label>
            <Input
              id="add-capital"
              type="number"
              step="0.01"
              min="1"
              value={capitalAmount}
              onChange={(e) => setCapitalAmount(e.target.value)}
              placeholder="e.g. 500000"
              required
            />
          </div>
          {error && (
            <Alert variant="destructive">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
          <DialogFooter>
            <DialogClose>
              <Button type="button" variant="outline">
                Cancel
              </Button>
            </DialogClose>
            <Button type="submit" disabled={loading}>
              {loading ? 'Creating...' : 'Add Account'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
