import { useEffect } from 'react'
import { create } from 'zustand'
import { api } from '@/lib/api'
import { queryClient } from '@/lib/queryClient'
import type { SessionUser } from '@/lib/types'
import { useCollegeStore } from './useCollegeStore'

type AuthState = {
  user: SessionUser | null
  /** False until the first check with the server has finished. */
  ready: boolean
  setUser: (user: SessionUser | null) => void
  load: () => Promise<void>
  login: (email: string, password: string) => Promise<void>
  changePassword: (current: string, next: string) => Promise<void>
  logout: () => Promise<void>
}

export const useAuthStore = create<AuthState>((set, state) => ({
  user: null,
  ready: false,
  setUser: (user) => {
    // Another person's data must never stay on screen.
    if (user?.id !== state().user?.id) {
      queryClient.clear()
      useCollegeStore.getState().setCollegeId(null)
    }
    set({ user })
  },
  load: async () => {
    try {
      state().setUser((await api.get<SessionUser>('/auth/me')).data)
    } catch {
      state().setUser(null)
    } finally {
      set({ ready: true })
    }
  },
  login: async (email, password) => {
    const { data } = await api.post<SessionUser>('/auth/login', { email, password })
    state().setUser(data)
    set({ ready: true })
  },
  changePassword: async (current_password, new_password) => {
    const body = { current_password, new_password }
    state().setUser((await api.post<SessionUser>('/auth/change-password', body)).data)
  },
  logout: async () => {
    try {
      await api.post('/auth/logout')
    } finally {
      state().setUser(null)
    }
  }
}))

/** The signed-in person, asking the server once per visit. */
export const useSession = () => {
  const { user, ready, load } = useAuthStore()
  useEffect(() => {
    if (!ready) void load()
  }, [ready, load])
  return { user, ready }
}
