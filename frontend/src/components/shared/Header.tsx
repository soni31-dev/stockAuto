import { Link, useNavigate } from 'react-router-dom'
import { useAuthContext } from '@/contexts/AuthContext'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { APP_NAME } from '@/lib/constants'
import KillSwitchButton from '@/components/shared/KillSwitchButton'

interface HeaderProps {
  globalStop: boolean
  killSwitchLoading: boolean
  onActivateKillSwitch: () => Promise<boolean>
  onResumeTrading: () => Promise<boolean>
}

export default function Header({
  globalStop,
  killSwitchLoading,
  onActivateKillSwitch,
  onResumeTrading,
}: HeaderProps) {
  const { logout } = useAuthContext()
  const navigate = useNavigate()

  return (
    <header className="border-b border-border bg-card px-6 py-3 flex items-center justify-between">
      <div className="flex items-center gap-6">
        <Link to="/" className="text-lg font-bold text-foreground hover:text-primary">
          {APP_NAME}
        </Link>
        <nav className="flex items-center gap-4">
          <Link
            to="/"
            className="text-sm text-muted-foreground hover:text-foreground"
          >
            Dashboard
          </Link>
          <Link
            to="/accounts"
            className="text-sm text-muted-foreground hover:text-foreground"
          >
            Accounts
          </Link>
          <Link
            to="/trading-settings"
            className="text-sm text-muted-foreground hover:text-foreground"
          >
            Trading Settings
          </Link>
          <Link
            to="/config"
            className="text-sm text-muted-foreground hover:text-foreground"
          >
            Configuration
          </Link>
          <Link
            to="/trades"
            className="text-sm text-muted-foreground hover:text-foreground"
          >
            Trade History
          </Link>
          <Link
            to="/status"
            className="text-sm text-muted-foreground hover:text-foreground"
          >
            System Status
          </Link>
          <Link
            to="/backtest"
            className="text-sm text-muted-foreground hover:text-foreground"
          >
            Backtesting
          </Link>
          <Link
            to="/paper-trading"
            className="text-sm text-muted-foreground hover:text-foreground"
          >
            Paper Trading
          </Link>
          <Link
            to="/watchlist"
            className="text-sm text-muted-foreground hover:text-foreground"
          >
            Watchlist
          </Link>
          <Link
            to="/market-regime"
            className="text-sm text-muted-foreground hover:text-foreground"
          >
            Regime
          </Link>
          <Link
            to="/audit"
            className="text-sm text-muted-foreground hover:text-foreground"
          >
            Audit
          </Link>
        </nav>
      </div>
      <div className="flex items-center gap-3">
        <KillSwitchButton
          globalStop={globalStop}
          isLoading={killSwitchLoading}
          onActivate={onActivateKillSwitch}
          onResume={onResumeTrading}
        />
        <DropdownMenu>
          <DropdownMenuTrigger
            render={<Button variant="ghost" size="sm" className="text-muted-foreground" />}
          >
            Admin
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="bg-card border-border">
            <DropdownMenuItem onClick={() => navigate('/accounts')}>
              Account Management
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => navigate('/fii-dii')}>
              FII/DII Data
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => navigate('/orb-ranges')}>
              ORB Ranges
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => navigate('/capital-deployment')}>
              Capital Deployment
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => navigate('/notifications')}>
              Notifications
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={logout} className="text-loss">
              Logout
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  )
}
