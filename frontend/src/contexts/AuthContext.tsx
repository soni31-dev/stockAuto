import { createContext, useContext, useCallback, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '@/hooks/useAuth'
import api from '@/lib/api'
import { API_BASE_URL } from '@/lib/constants'
import type { LoginResponse } from '@/lib/types'

interface AuthContextType {
  isAuthenticated: boolean
  login: (username: string, password: string) => Promise<void>
  logout: () => void
}

const AuthContext = createContext<AuthContextType | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const { isAuthenticated, saveToken, clearToken } = useAuth()
  const navigate = useNavigate()

  const login = useCallback(async (username: string, password: string) => {
    const response = await api.post<LoginResponse>(
      `${API_BASE_URL}/auth/token`,
      { username, password }
    )
    saveToken(response.data.access_token)
    navigate('/')
  }, [saveToken, navigate])

  const logout = useCallback(() => {
    clearToken()
    navigate('/login')
  }, [clearToken, navigate])

  return (
    <AuthContext.Provider value={{ isAuthenticated, login, logout }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuthContext() {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuthContext must be used within an AuthProvider')
  }
  return context
}
