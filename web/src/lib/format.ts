import type { Category, Level, Module, Priority, Role } from './types'

const locale = 'en-IN'

export const number = (n: number) => n.toLocaleString(locale)

export const date = (iso: string | null) =>
  iso
    ? new Date(iso).toLocaleDateString(locale, { day: 'numeric', month: 'short', year: 'numeric' })
    : '—'

export const dateTime = (iso: string | null) =>
  iso
    ? new Date(iso).toLocaleString(locale, {
        day: 'numeric',
        month: 'short',
        hour: 'numeric',
        minute: '2-digit'
      })
    : '—'

const spell = (minutes: number) => {
  if (minutes < 60) return `${Math.max(1, Math.round(minutes))} min`
  if (minutes < 48 * 60) return `${Math.round(minutes / 60)} h`
  return `${Math.round(minutes / 1440)} days`
}

/** "3 h ago" or "in 2 days". */
export const relative = (iso: string, now = Date.now()) => {
  const minutes = (new Date(iso).getTime() - now) / 60000
  if (Math.abs(minutes) < 1) return 'just now'
  return minutes < 0 ? `${spell(-minutes)} ago` : `in ${spell(minutes)}`
}

export const hours = (h: number | null) => (h === null ? '—' : spell(h * 60))

export const fileSize = (bytes: number) => {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 ** 2) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / 1024 ** 2).toFixed(1)} MB`
}

export const initials = (name: string) =>
  name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase() ?? '')
    .join('') || '·'

export const ROLE: Record<Role, string> = {
  SUPER_ADMIN: 'Super admin',
  ADMIN: 'College admin',
  MANAGER: 'Department head',
  STAFF: 'Staff',
  AUDITOR: 'Auditor'
}

export const MODULE: Record<Module, { label: string; hint: string }> = {
  DASHBOARD: { label: 'Dashboard', hint: 'Charts and key numbers' },
  DOCUMENTS: { label: 'Documents', hint: 'Upload, name and search documents' },
  ASSISTANT: { label: 'Ask documents', hint: 'Ask questions about the documents' },
  ESCALATIONS: { label: 'Escalations', hint: 'Answer students who need a person' },
  CONVERSATIONS: { label: 'Conversations', hint: 'Read student chats' },
  MONITORING: { label: 'Monitoring', hint: 'System state and activity log' },
  COLLEGES: { label: 'Colleges', hint: 'College details, programmes, facilities' },
  USERS: { label: 'Team', hint: 'Accounts and access' }
}
export const MODULES = Object.keys(MODULE) as Module[]
export const LEVEL: Record<Level, string> = { NONE: 'None', VIEW: 'View', EDIT: 'Edit' }

export const CATEGORY: Record<Category, string> = {
  ADMISSIONS: 'Admissions',
  FEES: 'Fees',
  COURSES: 'Courses',
  PLACEMENTS: 'Placements',
  HOSTEL: 'Hostel',
  SCHOLARSHIPS: 'Scholarships',
  ACCREDITATION: 'Accreditation',
  CIRCULARS: 'Circulars',
  POLICIES: 'Policies',
  OTHER: 'Other'
}
export const CATEGORIES = Object.keys(CATEGORY) as Category[]
export const categoryOptions = CATEGORIES.map((value) => ({ value, label: CATEGORY[value] }))

export const ENTITY = {
  GROUP: 'Group',
  COLLEGE: 'College',
  CAMPUS: 'Campus',
  DEPARTMENT: 'Department',
  OFFICE: 'Office'
} as const

export const PRIORITY: Record<Priority, string> = {
  LOW: 'Low',
  NORMAL: 'Normal',
  HIGH: 'High',
  URGENT: 'Urgent'
}

/** DOCUMENT_UPLOADED -> Document uploaded */
export const sentence = (code: string) => {
  const text = code.replaceAll('_', ' ').toLowerCase()
  return text.charAt(0).toUpperCase() + text.slice(1)
}
