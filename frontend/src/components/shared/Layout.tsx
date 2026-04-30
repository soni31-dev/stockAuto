import { Outlet } from 'react-router-dom'
import Header from './Header'
import ModeBanner from './ModeBanner'
import TradingStoppedBanner from './TradingStoppedBanner'
import { useKillSwitch } from '@/hooks/useKillSwitch'

export default function Layout() {
  const { globalStop, isLoading, activateKillSwitch, resumeTrading } = useKillSwitch()

  return (
    <div className="min-h-screen bg-background">
      <Header
        globalStop={globalStop}
        killSwitchLoading={isLoading}
        onActivateKillSwitch={activateKillSwitch}
        onResumeTrading={resumeTrading}
      />
      <ModeBanner />
      <TradingStoppedBanner visible={globalStop} />
      <main>
        <Outlet />
      </main>
    </div>
  )
}
