import { useState, useEffect, useCallback } from 'react'
import api from '@/lib/api'
import { API_BASE_URL } from '@/lib/constants'
import type { Account, AccountListResponse, AccountCreatePayload, AccountUpdatePayload } from '@/lib/types'

export function useAccounts() {
  const [accounts, setAccounts] = useState<Account[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const fetchAccounts = useCallback(async () => {
    try {
      setLoading(true)
      setError(null)
      const response = await api.get<AccountListResponse>(`${API_BASE_URL}/accounts`)
      setAccounts(response.data.accounts)
    } catch {
      setError('Failed to load accounts')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchAccounts()
  }, [fetchAccounts])

  const createAccount = useCallback(async (payload: AccountCreatePayload) => {
    const response = await api.post<Account>(`${API_BASE_URL}/accounts`, payload)
    setAccounts((prev) => [...prev, response.data])
    return response.data
  }, [])

  const updateAccount = useCallback(async (id: string, payload: AccountUpdatePayload) => {
    const response = await api.patch<Account>(`${API_BASE_URL}/accounts/${id}`, payload)
    setAccounts((prev) => prev.map((a) => (a.id === id ? response.data : a)))
    return response.data
  }, [])

  const deleteAccount = useCallback(async (id: string) => {
    await api.delete(`${API_BASE_URL}/accounts/${id}`)
    setAccounts((prev) => prev.filter((a) => a.id !== id))
  }, [])

  const connectAccount = useCallback(async (id: string) => {
    await api.post(`${API_BASE_URL}/accounts/${id}/auth/connect`)
    await fetchAccounts()
  }, [fetchAccounts])

  const disconnectAccount = useCallback(async (id: string) => {
    await api.post(`${API_BASE_URL}/accounts/${id}/auth/disconnect`)
    await fetchAccounts()
  }, [fetchAccounts])

  const toggleActive = useCallback(async (id: string, isActive: boolean) => {
    await updateAccount(id, { is_active: isActive })
  }, [updateAccount])

  const toggleAllActive = useCallback(async (isActive: boolean) => {
    await Promise.all(accounts.map((a) => updateAccount(a.id, { is_active: isActive })))
  }, [accounts, updateAccount])

  return {
    accounts,
    loading,
    error,
    fetchAccounts,
    createAccount,
    updateAccount,
    deleteAccount,
    connectAccount,
    disconnectAccount,
    toggleActive,
    toggleAllActive,
  }
}
