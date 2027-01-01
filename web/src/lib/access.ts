import { useAuthStore } from '@/store/useAuthStore'
import type { Level, Module, SessionUser } from './types'

const RANK: Record<Level, number> = { NONE: 0, VIEW: 1, EDIT: 2 }

/** Same rule as the server (api/core/access.py), which has the final say. */
export const levelOf = (user: SessionUser | null, module: Module): Level => {
  if (!user) return 'NONE'
  if (user.role === 'SUPER_ADMIN') return 'EDIT'
  if (user.role === 'AUDITOR') return 'VIEW'
  return user.module_access.find((m) => m.module === module)?.access ?? 'NONE'
}

export const can = (user: SessionUser | null, module: Module, needed: Level = 'VIEW') =>
  RANK[levelOf(user, module)] >= RANK[needed]

export const useCan = (module: Module, needed: Level = 'VIEW') =>
  can(
    useAuthStore((s) => s.user),
    module,
    needed
  )
