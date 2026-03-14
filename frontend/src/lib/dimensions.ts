export interface DimensionMeta {
  key: string
  label: string
  color: string
  weight: number
}

export const DIMENSIONS: DimensionMeta[] = [
  { key: 'order_flow', label: 'Order Flow', color: '#3B82F6', weight: 0.30 },
  { key: 'ema', label: 'EMA', color: '#22C55E', weight: 0.20 },
  { key: 'rsi', label: 'RSI', color: '#A855F7', weight: 0.15 },
  { key: 'macd', label: 'MACD', color: '#F97316', weight: 0.15 },
  { key: 'sr_vwap', label: 'S/R+VWAP', color: '#06B6D4', weight: 0.10 },
  { key: 'fii_dii', label: 'FII/DII', color: '#F59E0B', weight: 0.10 },
]
