interface TradingStoppedBannerProps {
  visible: boolean
}

export default function TradingStoppedBanner({ visible }: TradingStoppedBannerProps) {
  if (!visible) return null

  return (
    <div className="bg-[#FF1744] text-white text-center py-2 font-bold text-sm">
      EMERGENCY STOP — ALL TRADING HALTED
    </div>
  )
}
