import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios'
import { useAuthStore } from '@/store/useAuthStore'
import type { SessionUser } from './types'

/** Cookie sign-in: the browser sends the cookies, the page never sees them. */
export const api = axios.create({ baseURL: '/api' })

let refreshing: Promise<SessionUser> | null = null

/** One refresh at a time; every request that failed meanwhile waits for it. */
const refresh = () => {
  refreshing ??= axios
    .post<SessionUser>('/api/auth/refresh')
    .then((res) => res.data)
    .finally(() => {
      refreshing = null
    })
  return refreshing
}

api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const request = error.config as (InternalAxiosRequestConfig & { retried?: boolean }) | undefined
    const url = request?.url ?? ''
    if (error.response?.status !== 401 || !request || request.retried || url === '/auth/login') {
      throw error
    }
    request.retried = true
    try {
      useAuthStore.getState().setUser(await refresh())
    } catch {
      useAuthStore.getState().setUser(null)
      throw error
    }
    return api(request)
  }
)

/** The server's own words when it gave any. */
export const errorText = (error: unknown): string => {
  if (error instanceof AxiosError) {
    const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      return detail
        .map((d: { loc?: unknown[]; msg?: string }) => {
          const field = String(d.loc?.at(-1) ?? '').replaceAll('_', ' ')
          return `${field}: ${(d.msg ?? '').replace(/^Value error, /, '')}`
        })
        .join('. ')
    }
    if (!error.response) return 'The server cannot be reached. Check your connection.'
  }
  return 'Something went wrong. Please try again.'
}

/** Address of a file to download, with the filters that are set. */
export const fileUrl = (path: string, params: Record<string, unknown>) => {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== '' && value !== null && value !== undefined) query.set(key, String(value))
  }
  return `/api${path}?${query}`
}

/** Leaves out empty filters. */
export const get = async <T>(url: string, params: Record<string, unknown> = {}): Promise<T> => {
  const clean = Object.fromEntries(
    Object.entries(params).filter(([, v]) => v !== '' && v !== null && v !== undefined)
  )
  return (await api.get<T>(url, { params: clean })).data
}
