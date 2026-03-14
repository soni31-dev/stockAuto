import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Loader2 } from 'lucide-react'
import { useTrades } from '@/hooks/useTrades'
import TradeFiltersBar from '@/components/trades/TradeFilters'
import TradeStats from '@/components/trades/TradeStats'
import TradeTable from '@/components/trades/TradeTable'

export default function TradeHistory() {
  const {
    trades,
    totalCount,
    page,
    totalPages,
    filters,
    isLoading,
    setPage,
    updateFilters,
    exportCsv,
    fetchTradeDetail,
  } = useTrades()

  return (
    <div className="space-y-4">
      <Card className="bg-card border-border">
        <CardHeader className="pb-3">
          <CardTitle className="text-lg">Trade History</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="space-y-3">
            <TradeFiltersBar filters={filters} onUpdate={updateFilters} />
            <TradeStats trades={trades} totalCount={totalCount} onExport={exportCsv} />
          </div>
        </CardContent>
      </Card>

      <Card className="bg-card border-border">
        <CardContent className="p-0">
          {isLoading ? (
            <div className="flex items-center justify-center py-20">
              <Loader2 className="h-6 w-6 animate-spin mr-3 text-muted-foreground" />
              <span className="text-muted-foreground">Loading trades...</span>
            </div>
          ) : (
            <TradeTable
              trades={trades}
              page={page}
              totalPages={totalPages}
              totalCount={totalCount}
              onPageChange={setPage}
              fetchDetail={fetchTradeDetail}
            />
          )}
        </CardContent>
      </Card>
    </div>
  )
}
