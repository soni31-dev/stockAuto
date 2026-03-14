import { useState, useEffect, useCallback } from 'react'
import api from '@/lib/api'
import { API_BASE_URL } from '@/lib/constants'
import type { Trade, TradeListResponse, TradeDetail, TradeFilters } from '@/lib/types'

export function useTrades() {
  const [trades, setTrades] = useState<Trade[]>([])
  const [totalCount, setTotalCount] = useState(0)
  const [page, setPage] = useState(1)
  const [totalPages, setTotalPages] = useState(1)
  const [filters, setFilters] = useState<TradeFilters>({})
  const [isLoading, setIsLoading] = useState(true)

  const fetchTrades = useCallback(async () => {
    setIsLoading(true)
    try {
      const params = new URLSearchParams()
      params.set('page', String(page))
      params.set('page_size', '50')
      if (filters.date_from) params.set('date_from', filters.date_from)
      if (filters.date_to) params.set('date_to', filters.date_to)
      if (filters.symbol) params.set('symbol', filters.symbol)
      if (filters.pattern) params.set('pattern', filters.pattern)
      if (filters.outcome) params.set('outcome', filters.outcome)
      if (filters.timeframe) params.set('timeframe', filters.timeframe)

      const response = await api.get<TradeListResponse>(`${API_BASE_URL}/trades?${params}`)
      setTrades(response.data.trades)
      setTotalCount(response.data.total_count)
      setTotalPages(response.data.total_pages)
    } catch {
      // Auth interceptor handles 401
    } finally {
      setIsLoading(false)
    }
  }, [page, filters])

  useEffect(() => {
    fetchTrades()
  }, [fetchTrades])

  const updateFilters = useCallback((newFilters: TradeFilters) => {
    setFilters(newFilters)
    setPage(1)
  }, [])

  const exportCsv = useCallback(async () => {
    try {
      const params = new URLSearchParams()
      if (filters.date_from) params.set('date_from', filters.date_from)
      if (filters.date_to) params.set('date_to', filters.date_to)
      if (filters.symbol) params.set('symbol', filters.symbol)
      if (filters.pattern) params.set('pattern', filters.pattern)
      if (filters.outcome) params.set('outcome', filters.outcome)
      if (filters.timeframe) params.set('timeframe', filters.timeframe)

      const response = await api.get(`${API_BASE_URL}/trades/export?${params}`, {
        responseType: 'blob',
      })
      const url = window.URL.createObjectURL(new Blob([response.data]))
      const link = document.createElement('a')
      link.href = url
      link.download = 'trades.csv'
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.URL.revokeObjectURL(url)
    } catch {
      // handled by interceptor
    }
  }, [filters])

  const fetchTradeDetail = useCallback(async (id: number): Promise<TradeDetail | null> => {
    try {
      const response = await api.get<TradeDetail>(`${API_BASE_URL}/trades/${id}`)
      return response.data
    } catch {
      return null
    }
  }, [])

  return {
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
  }
}
