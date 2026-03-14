import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { X } from 'lucide-react'
import type { TradeFilters as TF } from '@/lib/types'

interface TradeFiltersProps {
  filters: TF
  onUpdate: (filters: TF) => void
}

export default function TradeFiltersBar({ filters, onUpdate }: TradeFiltersProps) {
  const hasFilters = Object.values(filters).some(Boolean)

  const update = (key: keyof TF, value: string) => {
    onUpdate({ ...filters, [key]: value || undefined })
  }

  const clear = () => onUpdate({})

  return (
    <div className="flex items-center gap-3 flex-wrap">
      <Input
        type="date"
        placeholder="From"
        value={filters.date_from ?? ''}
        onChange={(e) => update('date_from', e.target.value)}
        className="h-8 w-36 text-sm"
      />
      <Input
        type="date"
        placeholder="To"
        value={filters.date_to ?? ''}
        onChange={(e) => update('date_to', e.target.value)}
        className="h-8 w-36 text-sm"
      />
      <Input
        placeholder="Symbol"
        value={filters.symbol ?? ''}
        onChange={(e) => update('symbol', e.target.value)}
        className="h-8 w-28 text-sm"
      />
      <Input
        placeholder="Pattern"
        value={filters.pattern ?? ''}
        onChange={(e) => update('pattern', e.target.value)}
        className="h-8 w-32 text-sm"
      />
      <select
        value={filters.outcome ?? ''}
        onChange={(e) => update('outcome', e.target.value)}
        className="h-8 rounded-md border border-border bg-card px-2 text-sm text-foreground"
      >
        <option value="">All Outcomes</option>
        <option value="win">Win</option>
        <option value="loss">Loss</option>
      </select>
      <select
        value={filters.timeframe ?? ''}
        onChange={(e) => update('timeframe', e.target.value)}
        className="h-8 rounded-md border border-border bg-card px-2 text-sm text-foreground"
      >
        <option value="">All Timeframes</option>
        <option value="5M">5M</option>
        <option value="15M">15M</option>
        <option value="1H">1H</option>
      </select>
      {hasFilters && (
        <Button variant="ghost" size="sm" onClick={clear} className="h-8 text-muted-foreground">
          <X className="h-3.5 w-3.5 mr-1" />
          Clear
        </Button>
      )}
    </div>
  )
}
