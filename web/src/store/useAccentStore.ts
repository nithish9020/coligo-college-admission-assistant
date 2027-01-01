import { create } from 'zustand'
import { applyAccent, readAccent } from '@/lib/accent'
import type { AccentId } from '@/constants/theme.constants'

type AccentState = {
  accent: AccentId
  setAccent: (accent: AccentId) => void
}

export const useAccentStore = create<AccentState>((set) => ({
  accent: readAccent(),
  setAccent: (accent) => {
    applyAccent(accent, true)
    set({ accent })
  }
}))
