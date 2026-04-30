import { useState, useMemo } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useConfig } from '@/hooks/useConfig'
import ParamEditor from '@/components/config/ParamEditor'
import { Loader2, Save, RotateCcw, Search, AlertCircle } from 'lucide-react'
import { toast } from 'sonner'

// Map raw DB categories to user-friendly tab groups
const CATEGORY_GROUPS: Record<string, { label: string; categories: string[] }> = {
  risk: {
    label: 'Risk Management',
    categories: ['risk_management', 'risk', 'per_account'],
  },
  live: {
    label: 'Live Trading',
    categories: ['live_trading'],
  },
  safety: {
    label: 'Safety Filters',
    categories: ['trade_quality'],
  },
  confidence: {
    label: 'Confidence',
    categories: ['confidence', 'dimension_weights'],
  },
  timeframes: {
    label: 'Timeframes',
    categories: ['timeframes', 'exit_management', 'orb'],
  },
  indicators: {
    label: 'Indicators',
    categories: ['indicators', 'ema', 'rsi', 'macd', 'adx', 'vwap', 'atr'],
  },
  watchlist: {
    label: 'Watchlist',
    categories: ['stock_selection', 'liquidity', 'market_cap', 'atr_volatility'],
  },
  advanced: {
    label: 'Advanced',
    categories: ['order_flow', 'fii_dii', 'pattern_detection', 'system', 'events'],
  },
}

export default function ConfigPanel() {
  const {
    config, dirtyParams, errors, isLoading, isSaving,
    isDirty, hasErrors, updateParam, save, resetCategory,
  } = useConfig()
  const [search, setSearch] = useState('')
  const [activeTab, setActiveTab] = useState('risk')

  // Get all parameters for a tab group, optionally filtered by search
  const getGroupParams = useMemo(() => {
    return (groupKey: string) => {
      const group = CATEGORY_GROUPS[groupKey]
      if (!group) return []

      const params = group.categories.flatMap((cat) => config[cat] ?? [])

      if (!search) return params
      const q = search.toLowerCase()
      return params.filter(
        (p) =>
          p.parameter_name.toLowerCase().includes(q) ||
          (p.description?.toLowerCase().includes(q) ?? false)
      )
    }
  }, [config, search])

  // Count params per tab for badge display
  const tabCounts = useMemo(() => {
    const counts: Record<string, number> = {}
    for (const [key, group] of Object.entries(CATEGORY_GROUPS)) {
      counts[key] = group.categories.reduce((sum, cat) => sum + (config[cat]?.length ?? 0), 0)
    }
    return counts
  }, [config])

  const handleSave = async () => {
    const ok = await save()
    if (ok) toast.success('Configuration saved successfully')
    else toast.error('Failed to save configuration')
  }

  const handleReset = async () => {
    const group = CATEGORY_GROUPS[activeTab]
    if (!group) return
    let resetCount = 0
    for (const cat of group.categories) {
      if (config[cat]?.length) {
        const ok = await resetCategory(cat)
        if (ok) resetCount++
      }
    }
    if (resetCount > 0) toast.success(`Defaults restored for ${group.label}`)
  }

  if (isLoading) {
    return (
      <Card className="bg-card border-border">
        <CardContent className="flex items-center justify-center py-20">
          <Loader2 className="h-6 w-6 animate-spin mr-3 text-muted-foreground" />
          <span className="text-muted-foreground">Loading configuration...</span>
        </CardContent>
      </Card>
    )
  }

  return (
    <Card className="bg-card border-border">
      <CardHeader className="flex flex-row items-center justify-between pb-3">
        <CardTitle className="text-lg">Configuration</CardTitle>
        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-muted-foreground" />
            <Input
              placeholder="Search params..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="h-8 w-48 pl-8 text-sm"
            />
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={handleReset}
            className="h-8"
          >
            <RotateCcw className="h-3.5 w-3.5 mr-1.5" />
            Reset Defaults
          </Button>
          <Button
            size="sm"
            onClick={handleSave}
            disabled={!isDirty || hasErrors || isSaving}
            className="h-8"
          >
            {isSaving ? <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" /> : <Save className="h-3.5 w-3.5 mr-1.5" />}
            Save
          </Button>
        </div>
      </CardHeader>
      <CardContent className="p-0">
        {isDirty && (
          <Alert className="mx-4 mb-3 border-amber-600/30 bg-amber-600/10">
            <AlertCircle className="h-4 w-4 text-amber-400" />
            <AlertDescription className="text-amber-400">
              Unsaved changes will be lost. Click &quot;Save&quot; to apply.
            </AlertDescription>
          </Alert>
        )}

        <Tabs value={activeTab} onValueChange={setActiveTab} className="px-4 pb-4">
          <TabsList className="w-full justify-start border-b border-border bg-transparent rounded-none h-auto p-0 gap-0">
            {Object.entries(CATEGORY_GROUPS).map(([key, group]) => (
              <TabsTrigger
                key={key}
                value={key}
                className="rounded-none border-b-2 border-transparent data-[state=active]:border-primary data-[state=active]:bg-transparent px-4 py-2 text-sm"
              >
                {group.label}
                {tabCounts[key] > 0 && (
                  <span className="ml-1.5 text-xs text-muted-foreground">({tabCounts[key]})</span>
                )}
              </TabsTrigger>
            ))}
          </TabsList>

          {Object.keys(CATEGORY_GROUPS).map((key) => {
            const params = getGroupParams(key)
            return (
              <TabsContent key={key} value={key} className="mt-4">
                {params.length === 0 ? (
                  <div className="text-center py-8 text-muted-foreground text-sm">
                    {search ? 'No parameters match your search' : 'No parameters in this category'}
                  </div>
                ) : (
                  <div className="space-y-0">
                    {params.map((p) => (
                      <ParamEditor
                        key={p.parameter_name}
                        param={p}
                        dirtyValue={dirtyParams[p.parameter_name]}
                        error={errors[p.parameter_name]}
                        onUpdate={updateParam}
                      />
                    ))}
                  </div>
                )}
              </TabsContent>
            )
          })}
        </Tabs>
      </CardContent>
    </Card>
  )
}
