import { ACCENTS, ACCENT_STORAGE_KEY, DEFAULT_ACCENT } from '@/constants/theme.constants'
import type { AccentId } from '@/constants/theme.constants'

const isAccent = (value: string | null): value is AccentId =>
  ACCENTS.some((accent) => accent.id === value)

/** The accent saved in this browser, or blue. */
export function readAccent(): AccentId {
  try {
    const stored = window.localStorage.getItem(ACCENT_STORAGE_KEY)
    return isAccent(stored) ? stored : DEFAULT_ACCENT
  } catch {
    return DEFAULT_ACCENT
  }
}

/** Swap the brand colour variables (index.css `[data-accent]`) and remember the choice. */
export function applyAccent(accent: AccentId, save = false): void {
  const root = document.documentElement
  if (accent === DEFAULT_ACCENT) delete root.dataset.accent
  else root.dataset.accent = accent
  if (save) {
    try {
      window.localStorage.setItem(ACCENT_STORAGE_KEY, accent)
    } catch {
      // Private mode or storage full: the colour still applies for this visit.
    }
  }
}
