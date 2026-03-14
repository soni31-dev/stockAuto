import { useState, useEffect, useCallback } from 'react'
import api from '@/lib/api'
import { API_BASE_URL } from '@/lib/constants'
import type { ConfigParameter, ConfigResponse } from '@/lib/types'

export function useConfig() {
  const [config, setConfig] = useState<Record<string, ConfigParameter[]>>({})
  const [dirtyParams, setDirtyParams] = useState<Record<string, string>>({})
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [isLoading, setIsLoading] = useState(true)
  const [isSaving, setIsSaving] = useState(false)

  const fetchConfig = useCallback(async () => {
    setIsLoading(true)
    try {
      const response = await api.get<ConfigResponse>(`${API_BASE_URL}/config`)
      setConfig(response.data.categories)
    } catch {
      // Auth interceptor handles 401
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchConfig()
  }, [fetchConfig])

  const updateParam = useCallback((name: string, value: string, param: ConfigParameter) => {
    setDirtyParams(prev => ({ ...prev, [name]: value }))

    // Inline validation
    let error = ''
    if (param.data_type === 'int') {
      const num = parseInt(value, 10)
      if (isNaN(num)) error = 'Must be an integer'
      else if (param.min_value !== null && num < param.min_value) error = `Min: ${param.min_value}`
      else if (param.max_value !== null && num > param.max_value) error = `Max: ${param.max_value}`
    } else if (param.data_type === 'float') {
      const num = parseFloat(value)
      if (isNaN(num)) error = 'Must be a number'
      else if (param.min_value !== null && num < param.min_value) error = `Min: ${param.min_value}`
      else if (param.max_value !== null && num > param.max_value) error = `Max: ${param.max_value}`
    }

    setErrors(prev => {
      const next = { ...prev }
      if (error) next[name] = error
      else delete next[name]
      return next
    })
  }, [])

  const save = useCallback(async (): Promise<boolean> => {
    if (Object.keys(errors).length > 0) return false

    setIsSaving(true)
    try {
      const updates = Object.entries(dirtyParams).map(([name, value]) => ({
        parameter_name: name,
        parameter_value: value,
      }))
      await api.put(`${API_BASE_URL}/config`, { parameters: updates })
      setDirtyParams({})
      await fetchConfig()
      return true
    } catch {
      return false
    } finally {
      setIsSaving(false)
    }
  }, [dirtyParams, errors, fetchConfig])

  const resetCategory = useCallback(async (category: string): Promise<boolean> => {
    try {
      await api.post(`${API_BASE_URL}/config/reset`, { category })
      setDirtyParams({})
      setErrors({})
      await fetchConfig()
      return true
    } catch {
      return false
    }
  }, [fetchConfig])

  const isDirty = Object.keys(dirtyParams).length > 0
  const hasErrors = Object.keys(errors).length > 0

  return {
    config,
    dirtyParams,
    errors,
    isLoading,
    isSaving,
    isDirty,
    hasErrors,
    updateParam,
    save,
    resetCategory,
    fetchConfig,
  }
}
