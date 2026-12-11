import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { Toaster } from '@/components/ui/sonner'
import { AuthProvider } from '@/contexts/AuthContext'
import ProtectedRoute from '@/components/ProtectedRoute'
import Layout from '@/components/shared/Layout'
import Login from '@/pages/Login'
import Dashboard from '@/pages/Dashboard'
import Accounts from '@/pages/Accounts'
import Configuration from '@/pages/Configuration'
import TradeHistory from '@/pages/TradeHistory'
import SystemStatus from '@/pages/SystemStatus'
import Backtesting from '@/pages/Backtesting'
import AuditTrail from '@/pages/AuditTrail'
import Watchlist from '@/pages/Watchlist'
import MarketRegime from '@/pages/MarketRegime'
import FiiDii from '@/pages/FiiDii'
import PaperTrading from '@/pages/PaperTrading'
import CapitalDeployment from '@/pages/CapitalDeployment'
import NotificationSettings from '@/pages/NotificationSettings'
import OrbRanges from '@/pages/OrbRanges'
import TradingSettings from '@/pages/TradingSettings'
import AccountConfig from '@/pages/AccountConfig'

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route element={<ProtectedRoute />}>
            <Route element={<Layout />}>
              <Route path="/" element={<Dashboard />} />
              <Route path="/accounts" element={<Accounts />} />
              <Route path="/trading-settings" element={<TradingSettings />} />
              <Route path="/config" element={<Configuration />} />
              <Route path="/trades" element={<TradeHistory />} />
              <Route path="/status" element={<SystemStatus />} />
              <Route path="/backtest" element={<Backtesting />} />
              <Route path="/audit" element={<AuditTrail />} />
              <Route path="/watchlist" element={<Watchlist />} />
              <Route path="/market-regime" element={<MarketRegime />} />
              <Route path="/fii-dii" element={<FiiDii />} />
              <Route path="/paper-trading" element={<PaperTrading />} />
              <Route path="/capital-deployment" element={<CapitalDeployment />} />
              <Route path="/notifications" element={<NotificationSettings />} />
              <Route path="/orb-ranges" element={<OrbRanges />} />
              <Route path="/accounts/:accountId/config" element={<AccountConfig />} />
            </Route>
          </Route>
        </Routes>
      </AuthProvider>
      <Toaster position="top-right" richColors />
    </BrowserRouter>
  )
}
