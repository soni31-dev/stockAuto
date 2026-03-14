import { useState, useEffect, useCallback } from 'react'
import api from '@/lib/api'
import { API_BASE_URL } from '@/lib/constants'
import type { BacktestJob, BacktestConfig } from '@/lib/types'
import { toast } from 'sonner'

export function useBacktest() {
  const [jobs, setJobs] = useState<BacktestJob[]>([])
  const [selectedJob, setSelectedJob] = useState<BacktestJob | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isSubmitting, setIsSubmitting] = useState(false)

  const fetchJobs = useCallback(async () => {
    try {
      const response = await api.get(`${API_BASE_URL}/backtest`)
      setJobs(response.data.jobs)
    } catch {
      toast.error('Failed to load backtest jobs')
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchJobs()
  }, [fetchJobs])

  const submitJob = useCallback(
    async (name: string, config: BacktestConfig): Promise<boolean> => {
      setIsSubmitting(true)
      try {
        const response = await api.post(`${API_BASE_URL}/backtest/run`, {
          name,
          ...config,
        })
        const newJob = response.data as BacktestJob
        setJobs((prev) => [newJob, ...prev])
        setSelectedJob(newJob)
        toast.success(`Backtest "${name}" submitted`)
        return true
      } catch {
        toast.error('Failed to submit backtest job')
        return false
      } finally {
        setIsSubmitting(false)
      }
    },
    []
  )

  const selectJob = useCallback(
    async (jobId: string) => {
      // First check if we already have it in the list
      const cached = jobs.find((j) => j.id === jobId)
      if (cached) {
        setSelectedJob(cached)
        return
      }
      try {
        const response = await api.get(`${API_BASE_URL}/backtest/${jobId}`)
        setSelectedJob(response.data as BacktestJob)
      } catch {
        toast.error('Failed to load backtest job')
      }
    },
    [jobs]
  )

  const deleteJob = useCallback(
    async (jobId: string): Promise<boolean> => {
      try {
        await api.delete(`${API_BASE_URL}/backtest/${jobId}`)
        setJobs((prev) => prev.filter((j) => j.id !== jobId))
        if (selectedJob?.id === jobId) {
          setSelectedJob(null)
        }
        toast.success('Backtest job deleted')
        return true
      } catch {
        toast.error('Failed to delete backtest job')
        return false
      }
    },
    [selectedJob]
  )

  const refreshJobs = useCallback(() => {
    setIsLoading(true)
    return fetchJobs()
  }, [fetchJobs])

  return {
    jobs,
    selectedJob,
    isLoading,
    isSubmitting,
    submitJob,
    selectJob,
    deleteJob,
    refreshJobs,
  }
}
