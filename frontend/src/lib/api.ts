import axios from 'axios'
import { TOKEN_KEY } from '@/lib/constants'
import { pauseRefresh, refreshWorks } from '@/lib/refreshPause'

const api = axios.create({
  baseURL: '',
  headers: { 'Content-Type': 'application/json' },
})

// Request interceptor: attach JWT token
api.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_KEY)
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// Response interceptor: handle 401 by clearing token and redirecting
api.interceptors.response.use(
  (response) => {
    refreshWorks()
    return response
  },
  (error) => {
    if (error.response?.status === 429) pauseRefresh(error.response.headers?.['retry-after'])
    if (error.response?.status === 401) {
      localStorage.removeItem(TOKEN_KEY)
      if (window.location.pathname !== '/login') {
        window.location.href = '/login'
      }
    }
    return Promise.reject(error)
  }
)

export default api
