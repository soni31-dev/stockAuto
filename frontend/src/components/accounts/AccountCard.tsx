import { useState, useEffect } from 'react'
import api from '@/lib/api'
import { Card, CardContent, CardFooter, CardHeader } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'
import StatusBadge from '@/components/shared/StatusBadge'
import { formatINR, cn } from '@/lib/utils'
import { API_BASE_URL } from '@/lib/constants'
import type { Account, AccountFunds } from '@/lib/types'

interface AccountCardProps {
  account: Account
  onToggleActive: (id: string, isActive: boolean) => Promise<void>
  onConnect: (id: string) => Promise<void>
  onDisconnect: (id: string) => Promise<void>
  onEdit: (account: Account) => void
}

const borderColors: Record<string, string> = {
  connected: 'border-l-profit',
  disconnected: 'border-l-muted-foreground',
  error: 'border-l-loss',
}

export default function AccountCard({
  account,
  onToggleActive,
  onConnect,
  onDisconnect,
  onEdit,
}: AccountCardProps) {
  const [toggling, setToggling] = useState(false)
  const [connecting, setConnecting] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [funds, setFunds] = useState<AccountFunds | null>(null)
  const [fundsLoading, setFundsLoading] = useState(false)
  const [fundsError, setFundsError] = useState(false)

  useEffect(() => {
    if (account.auth_status !== 'connected') {
      setFunds(null)
      setFundsError(false)
      return
    }
    setFundsLoading(true)
    setFundsError(false)
    api
      .get<AccountFunds>(`${API_BASE_URL}/accounts/${account.id}/funds`)
      .then((r) => setFunds(r.data))
      .catch(() => { setFunds(null); setFundsError(true) })
      .finally(() => setFundsLoading(false))
  }, [account.id, account.auth_status])

  async function handleToggle(checked: boolean) {
    setToggling(true)
    setActionError(null)
    try {
      await onToggleActive(account.id, checked)
    } catch {
      setActionError('Failed to update status')
    } finally {
      setToggling(false)
    }
  }

  async function handleConnectDisconnect() {
    setConnecting(true)
    setActionError(null)
    try {
      if (account.auth_status === 'connected') {
        await onDisconnect(account.id)
      } else {
        await onConnect(account.id)
      }
    } catch {
      setActionError('Connection action failed')
    } finally {
      setConnecting(false)
    }
  }

  return (
    <Card
      className={cn(
        'bg-card border-border border-l-4',
        borderColors[account.auth_status] ?? borderColors.disconnected
      )}
    >
      <CardHeader className="flex flex-row items-center justify-between pb-2">
        <div>
          <h3 className="text-lg font-semibold text-foreground">{account.account_name}</h3>
          <p className="text-xs text-muted-foreground">{account.broker.toUpperCase()}</p>
        </div>
        <StatusBadge status={account.auth_status} />
      </CardHeader>
      <CardContent className="pb-3">
        <div className="space-y-1">
          <div className="flex items-center justify-between">
            <span className="text-xs text-muted-foreground">Configured Capital</span>
            <p className="text-xl font-mono font-semibold text-foreground tabular-nums">
              {formatINR(account.capital_amount)}
            </p>
          </div>
          {account.auth_status === 'connected' && (
            <div className="space-y-0.5 pt-1 border-t border-border/40 mt-1">
              <div className="flex items-center justify-between">
                <span className="text-xs text-muted-foreground">Live Balance (FYERS)</span>
                <span className="text-sm font-mono font-semibold tabular-nums" style={{ color: fundsError ? 'var(--color-muted-foreground)' : 'var(--color-foreground)' }}>
                  {fundsLoading
                    ? 'Loading...'
                    : fundsError
                      ? 'Unavailable'
                      : funds !== null
                        ? formatINR(funds.available_balance)
                        : '\u2014'}
                </span>
              </div>
              {funds !== null && !fundsLoading && !fundsError && (
                <div className="flex items-center justify-between">
                  <span className="text-xs text-muted-foreground">Used Margin</span>
                  <span className="text-xs font-mono text-loss tabular-nums">
                    {formatINR(funds.used_margin)}
                  </span>
                </div>
              )}
            </div>
          )}
        </div>
        <div className="flex items-center gap-2 mt-2">
          {account.has_totp && account.fyers_id ? (
            <span className="text-xs text-profit">&#10003; auto-login ready</span>
          ) : (
            <span className="text-xs text-amber-400">&#9888; TOTP missing — edit to add</span>
          )}
        </div>
        {actionError && (
          <p className="text-xs text-loss mt-1">{actionError}</p>
        )}
      </CardContent>
      <CardFooter className="flex items-center justify-between pt-0">
        <div className="flex items-center gap-2">
          <Switch
            checked={account.is_active}
            onCheckedChange={handleToggle}
            disabled={toggling}
          />
          <span className="text-xs text-muted-foreground">
            {account.is_active ? 'Active' : 'Inactive'}
          </span>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => onEdit(account)}>
            Edit
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={handleConnectDisconnect}
            disabled={connecting}
          >
            {connecting
              ? '...'
              : account.auth_status === 'connected'
                ? 'Disconnect'
                : 'Connect'}
          </Button>
        </div>
      </CardFooter>
    </Card>
  )
}
