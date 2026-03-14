import { useState } from 'react'
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Loader2, Play } from 'lucide-react'
import type { BacktestConfig } from '@/lib/types'

const PATTERN_OPTIONS = [
  'HAMMER',
  'INVERTED_HAMMER',
  'DOJI',
  'SHOOTING_STAR',
  'SPINNING_TOP',
  'BULLISH_ENGULFING',
  'BEARISH_ENGULFING',
  'PIERCING_LINE',
  'DARK_CLOUD_COVER',
  'MORNING_STAR',
  'EVENING_STAR',
  'THREE_WHITE_SOLDIERS',
  'THREE_BLACK_CROWS',
  'DOUBLE_TOP',
  'DOUBLE_BOTTOM',
  'HEAD_AND_SHOULDERS',
  'TRIANGLE',
  'FAKE_BREAKOUT',
  'ORB',
] as const

const PATTERN_LABELS: Record<string, string> = {
  HAMMER: 'Hammer',
  INVERTED_HAMMER: 'Inv. Hammer',
  DOJI: 'Doji',
  SHOOTING_STAR: 'Shooting Star',
  SPINNING_TOP: 'Spinning Top',
  BULLISH_ENGULFING: 'Bull Engulf',
  BEARISH_ENGULFING: 'Bear Engulf',
  PIERCING_LINE: 'Piercing Line',
  DARK_CLOUD_COVER: 'Dark Cloud',
  MORNING_STAR: 'Morning Star',
  EVENING_STAR: 'Evening Star',
  THREE_WHITE_SOLDIERS: '3 White Soldiers',
  THREE_BLACK_CROWS: '3 Black Crows',
  DOUBLE_TOP: 'Double Top',
  DOUBLE_BOTTOM: 'Double Bottom',
  HEAD_AND_SHOULDERS: 'H&S',
  TRIANGLE: 'Triangle',
  FAKE_BREAKOUT: 'Fake Breakout',
  ORB: 'ORB',
}

interface BacktestFormProps {
  isSubmitting: boolean
  onSubmit: (name: string, config: BacktestConfig) => Promise<boolean>
}

export default function BacktestForm({ isSubmitting, onSubmit }: BacktestFormProps) {
  const [name, setName] = useState('')
  const [startDate, setStartDate] = useState('2025-01-01')
  const [endDate, setEndDate] = useState('2025-12-31')
  const [initialCapital, setInitialCapital] = useState(100000)
  const [symbols, setSymbols] = useState('')
  const [confidenceThreshold, setConfidenceThreshold] = useState(65)
  const [maxPositions, setMaxPositions] = useState(3)
  const [riskPerTrade, setRiskPerTrade] = useState(1.0)
  const [patternFilters, setPatternFilters] = useState<string[]>([])

  const togglePattern = (pattern: string) => {
    setPatternFilters((prev) =>
      prev.includes(pattern)
        ? prev.filter((p) => p !== pattern)
        : [...prev, pattern]
    )
  }

  const handleSubmit = async () => {
    if (!name.trim()) return
    if (!startDate || !endDate) return

    const config: BacktestConfig = {
      start_date: startDate,
      end_date: endDate,
      initial_capital: initialCapital,
      symbols: symbols
        .split(',')
        .map((s) => s.trim().toUpperCase())
        .filter(Boolean),
      confidence_threshold: confidenceThreshold,
      max_positions: maxPositions,
      risk_per_trade: riskPerTrade,
      pattern_filters: patternFilters,
    }

    await onSubmit(name.trim(), config)
  }

  const inputClass =
    'h-8 w-full rounded-lg border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50'

  return (
    <Card>
      <CardHeader>
        <CardTitle>Create Backtest Job</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="grid gap-3">
          {/* Job Name */}
          <div className="grid gap-1">
            <label className="text-xs text-muted-foreground">Job Name</label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. 2025 Full Year Test"
              className={inputClass}
            />
          </div>

          {/* Date Range */}
          <div className="grid grid-cols-2 gap-2">
            <div className="grid gap-1">
              <label className="text-xs text-muted-foreground">Start Date</label>
              <input
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className={inputClass}
              />
            </div>
            <div className="grid gap-1">
              <label className="text-xs text-muted-foreground">End Date</label>
              <input
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className={inputClass}
              />
            </div>
          </div>

          {/* Capital */}
          <div className="grid gap-1">
            <label className="text-xs text-muted-foreground">Initial Capital</label>
            <input
              type="number"
              value={initialCapital}
              onChange={(e) => setInitialCapital(parseFloat(e.target.value) || 0)}
              min={1}
              className={inputClass}
            />
          </div>

          {/* Symbols */}
          <div className="grid gap-1">
            <label className="text-xs text-muted-foreground">
              Symbols (comma-separated, blank = all watchlist)
            </label>
            <input
              type="text"
              value={symbols}
              onChange={(e) => setSymbols(e.target.value)}
              placeholder="RELIANCE, TCS, INFY"
              className={inputClass}
            />
          </div>

          {/* Parameters */}
          <div className="grid grid-cols-3 gap-2">
            <div className="grid gap-1">
              <label className="text-xs text-muted-foreground">Confidence %</label>
              <input
                type="number"
                value={confidenceThreshold}
                onChange={(e) => setConfidenceThreshold(parseInt(e.target.value) || 0)}
                min={0}
                max={100}
                className={inputClass}
              />
            </div>
            <div className="grid gap-1">
              <label className="text-xs text-muted-foreground">Max Positions</label>
              <input
                type="number"
                value={maxPositions}
                onChange={(e) => setMaxPositions(parseInt(e.target.value) || 1)}
                min={1}
                max={10}
                className={inputClass}
              />
            </div>
            <div className="grid gap-1">
              <label className="text-xs text-muted-foreground">Risk %</label>
              <input
                type="number"
                value={riskPerTrade}
                onChange={(e) => setRiskPerTrade(parseFloat(e.target.value) || 0.5)}
                min={0.5}
                max={5}
                step={0.5}
                className={inputClass}
              />
            </div>
          </div>

          {/* Pattern Filters */}
          <div className="grid gap-1">
            <label className="text-xs text-muted-foreground">
              Pattern Filters (none = all patterns)
            </label>
            <div className="grid grid-cols-2 gap-1 max-h-[200px] overflow-y-auto">
              {PATTERN_OPTIONS.map((p) => (
                <label
                  key={p}
                  className="flex items-center gap-2 text-xs cursor-pointer hover:bg-muted/50 rounded px-1 py-0.5"
                >
                  <input
                    type="checkbox"
                    checked={patternFilters.includes(p)}
                    onChange={() => togglePattern(p)}
                    className="accent-primary"
                  />
                  {PATTERN_LABELS[p] || p}
                </label>
              ))}
            </div>
          </div>

          {/* Submit */}
          <Button
            onClick={handleSubmit}
            disabled={isSubmitting || !name.trim()}
            className="w-full mt-2"
          >
            {isSubmitting ? (
              <Loader2 className="h-4 w-4 animate-spin mr-2" />
            ) : (
              <Play className="h-4 w-4 mr-2" />
            )}
            Run Backtest
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}
