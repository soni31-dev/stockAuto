import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"
import { isAxiosError } from "axios"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

/** Pull FastAPI's `detail` out of an unknown thrown value, if it has one. */
export function getErrorDetail(err: unknown): string | undefined {
  if (isAxiosError(err)) {
    const detail = err.response?.data?.detail
    if (typeof detail === 'string') return detail
  }
  return err instanceof Error ? err.message : undefined
}

/** HTTP 429. Refreshing is paused and will catch up; not worth an error message. */
export function isRateLimited(err: unknown): boolean {
  return isAxiosError(err) && err.response?.status === 429
}

export function formatINR(amount: number | string): string {
  const num = typeof amount === 'string' ? parseFloat(amount) : amount
  if (isNaN(num)) return '₹0.00'
  return '₹' + num.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}
