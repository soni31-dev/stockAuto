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
  const [capitalAmount, setCapitalAmount] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  function resetForm() {
    setAccountName('')
    setFyersAppId('')
    setApiKey('')
    setApiSecret('')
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
      <DialogContent className="bg-card border-border">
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
            <Label htmlFor="add-app-id">FYERS App ID</Label>
            <Input
              id="add-app-id"
              value={fyersAppId}
              onChange={(e) => setFyersAppId(e.target.value)}
              placeholder="e.g. ABC123"
              required
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="add-api-key">API Key</Label>
            <Input
              id="add-api-key"
              type="password"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder="Enter API key"
              required
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="add-api-secret">API Secret</Label>
            <Input
              id="add-api-secret"
              type="password"
              value={apiSecret}
              onChange={(e) => setApiSecret(e.target.value)}
              placeholder="Enter API secret"
              required
            />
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
