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
              <Route path="/config" element={<Configuration />} />
              <Route path="/trades" element={<TradeHistory />} />
              <Route path="/status" element={<SystemStatus />} />
              <Route path="/backtest" element={<Backtesting />} />
            </Route>
          </Route>
        </Routes>
      </AuthProvider>
      <Toaster position="top-right" richColors />
    </BrowserRouter>
  )
}
