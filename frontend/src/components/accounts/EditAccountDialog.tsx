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
  const [apiKey, setApiKey] = useState('')
  const [apiSecret, setApiSecret] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (account) {
      setCapitalAmount(account.capital_amount)
      setApiKey('')
      setApiSecret('')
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
      if (!isNaN(newCapital) && newCapital !== currentCapital) {
        payload.capital_amount = newCapital
      }
      if (apiKey) payload.api_key = apiKey
      if (apiSecret) payload.api_secret = apiSecret

      if (Object.keys(payload).length === 0) {
        onOpenChange(false)
        return
      }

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

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="bg-card border-border">
        <DialogHeader>
          <DialogTitle>Edit: {account?.account_name}</DialogTitle>
        </DialogHeader>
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
            <Label htmlFor="edit-api-key">
              New API Key <span className="text-muted-foreground">(leave blank to keep current)</span>
            </Label>
            <Input
              id="edit-api-key"
              type="password"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder="*****"
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="edit-api-secret">
              New API Secret <span className="text-muted-foreground">(leave blank to keep current)</span>
            </Label>
            <Input
              id="edit-api-secret"
              type="password"
              value={apiSecret}
              onChange={(e) => setApiSecret(e.target.value)}
              placeholder="*****"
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
              {loading ? 'Saving...' : 'Save Changes'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
