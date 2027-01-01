export const ACCENT_STORAGE_KEY = 'coligo.accent'

export const ACCENTS = [
  { id: 'blue', label: 'Blue', swatch: '#0562ef' },
  { id: 'indigo', label: 'Indigo', swatch: '#4f46e5' },
  { id: 'violet', label: 'Violet', swatch: '#7c3aed' },
  { id: 'teal', label: 'Teal', swatch: '#0d9488' },
  { id: 'pink', label: 'Pink', swatch: '#db2777' },
  { id: 'slate', label: 'Slate', swatch: '#334155' }
] as const

export type AccentId = (typeof ACCENTS)[number]['id']

export const DEFAULT_ACCENT: AccentId = 'blue'
