import { useState } from 'react'
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Loader2, Play } from 'lucide-react'
import type { BacktestConfig } from '@/lib/types'

interface BacktestFormProps {
  isSubmitting: boolean
  onSubmit: (name: string, config: BacktestConfig) => Promise<boolean>
}

export default function BacktestForm({ isSubmitting, onSubmit }: BacktestFormProps) {
  const [name, setName] = useState('')
  const [startDate, setStartDate] = useState('2025-01-01')
  const [endDate, setEndDate] = useState('2025-12-31')
  const [symbols, setSymbols] = useState('')
  const handleSubmit = async () => {
    if (!name.trim()) return
    if (!startDate || !endDate) return

    const config: BacktestConfig = {
      start_date: startDate,
      end_date: endDate,
      symbols: symbols
        .split(',')
        .map((s) => s.trim().toUpperCase())
        .filter(Boolean),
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

          <p className="text-xs text-muted-foreground">
            Capital, position size, limits and confidence come from the saved
            Paper trading settings.
          </p>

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
