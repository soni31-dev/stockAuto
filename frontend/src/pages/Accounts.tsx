import { useState } from 'react'
import { useAccounts } from '@/hooks/useAccounts'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'
import AccountCard from '@/components/accounts/AccountCard'
import AddAccountDialog from '@/components/accounts/AddAccountDialog'
import EditAccountDialog from '@/components/accounts/EditAccountDialog'
import { MAX_ACCOUNTS } from '@/lib/constants'
import type { Account, AccountUpdatePayload } from '@/lib/types'

export default function Accounts() {
  const {
    accounts,
    loading,
    error,
    createAccount,
    updateAccount,
    connectAccount,
    disconnectAccount,
    toggleActive,
    toggleAllActive,
    reconnectAll,
  } = useAccounts()

  const [addDialogOpen, setAddDialogOpen] = useState(false)
  const [editAccount, setEditAccount] = useState<Account | null>(null)
  const [reconnecting, setReconnecting] = useState(false)
  const [reconnectResult, setReconnectResult] = useState<string | null>(null)

  async function handleReconnectAll() {
    setReconnecting(true)
    setReconnectResult(null)
    try {
      const result = await reconnectAll()
      setReconnectResult(`${result.connected}/${result.total} connected`)
    } catch {
      setReconnectResult('Reconnect failed')
    } finally {
      setReconnecting(false)
    }
  }

  if (loading) {
    return (
      <div className="p-6">
        <h1 className="text-2xl font-bold mb-6">Account Management</h1>
        <p className="text-muted-foreground">Loading accounts...</p>
      </div>
    )
  }

  if (error) {
    return (
      <div className="p-6">
        <h1 className="text-2xl font-bold mb-6">Account Management</h1>
        <p className="text-loss">{error}</p>
      </div>
    )
  }

  const hasActive = accounts.some((a) => a.is_active)

  return (
    <div className="p-6">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold">Account Management</h1>
          <p className="text-sm text-muted-foreground">
            {accounts.length}/{MAX_ACCOUNTS} accounts configured
          </p>
        </div>
        <div className="flex flex-col items-end gap-1">
          {reconnectResult && (
            <span className="text-xs text-muted-foreground">{reconnectResult}</span>
          )}
          <div className="flex gap-2">
            {accounts.length > 0 && (
              <>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={handleReconnectAll}
                  disabled={reconnecting}
                  className="text-profit border-profit hover:bg-profit/10"
                >
                  {reconnecting ? 'Connecting…' : 'Reconnect All'}
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => toggleAllActive(true)}
                  disabled={accounts.every((a) => a.is_active)}
                >
                  Start All
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => toggleAllActive(false)}
                  disabled={!hasActive}
                  className={hasActive ? 'text-loss border-loss hover:bg-loss/10' : ''}
                >
                  Stop All
                </Button>
              </>
            )}
            <Button
              onClick={() => setAddDialogOpen(true)}
              disabled={accounts.length >= MAX_ACCOUNTS}
            >
              + Add Account
            </Button>
          </div>
        </div>
      </div>

      <Separator className="mb-6" />

      {accounts.length === 0 ? (
        <div className="text-center py-12">
          <p className="text-muted-foreground mb-4">No accounts configured yet.</p>
          <Button onClick={() => setAddDialogOpen(true)}>
            + Add Your First Account
          </Button>
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {accounts.map((account) => (
            <AccountCard
              key={account.id}
              account={account}
              onToggleActive={toggleActive}
              onConnect={connectAccount}
              onDisconnect={disconnectAccount}
              onEdit={setEditAccount}
            />
          ))}
        </div>
      )}

      <AddAccountDialog
        open={addDialogOpen}
        onOpenChange={setAddDialogOpen}
        onSubmit={createAccount}
      />

      <EditAccountDialog
        account={editAccount}
        open={editAccount !== null}
        onOpenChange={(open) => {
          if (!open) setEditAccount(null)
        }}
        onSubmit={async (id: string, payload: AccountUpdatePayload) => {
          await updateAccount(id, payload)
          // If TOTP credentials were updated, auto-reconnect so auth works immediately
          if (payload.totp_secret || payload.fyers_id || payload.pin) {
            try {
              const result = await reconnectAll()
              setReconnectResult(`Auto-reconnected: ${result.connected}/${result.total} connected`)
            } catch {
              setReconnectResult('Saved — click Reconnect All to authenticate')
            }
          }
        }}
      />
    </div>
  )
}
