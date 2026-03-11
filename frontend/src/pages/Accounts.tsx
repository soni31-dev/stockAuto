import { useState } from 'react'
import { useAccounts } from '@/hooks/useAccounts'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'
import AccountCard from '@/components/accounts/AccountCard'
import AddAccountDialog from '@/components/accounts/AddAccountDialog'
import EditAccountDialog from '@/components/accounts/EditAccountDialog'
import { MAX_ACCOUNTS } from '@/lib/constants'
import type { Account } from '@/lib/types'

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
  } = useAccounts()

  const [addDialogOpen, setAddDialogOpen] = useState(false)
  const [editAccount, setEditAccount] = useState<Account | null>(null)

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
        <div className="flex gap-2">
          {accounts.length > 0 && (
            <>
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
        onSubmit={updateAccount}
      />
    </div>
  )
}
