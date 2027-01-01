import { useEffect, useState, useSyncExternalStore } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { useCollegeStore } from '@/store/useCollegeStore'
import { errorText, get } from './api'
import type { College } from './types'

export const useDebounce = <T>(value: T, delay = 300): T => {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay)
    return () => clearTimeout(timer)
  }, [value, delay])
  return settled
}

const phone = () => window.matchMedia('(max-width: 767px)')
const onPhoneChange = (update: () => void) => {
  const query = phone()
  query.addEventListener('change', update)
  return () => query.removeEventListener('change', update)
}
export const useIsPhone = () => useSyncExternalStore(onPhoneChange, () => phone().matches)

/** Run a change, say what happened, and refresh what is on screen. */
export const useAction = <In, Out>(
  run: (input: In) => Promise<Out>,
  options: { done?: string | ((out: Out) => string | undefined); then?: (out: Out) => void } = {}
) => {
  const client = useQueryClient()
  return useMutation({
    mutationFn: run,
    onSuccess: (out) => {
      void client.invalidateQueries()
      const text = typeof options.done === 'function' ? options.done(out) : options.done
      if (text) toast.success(text)
      options.then?.(out)
    },
    onError: (error) => toast.error(errorText(error))
  })
}

export const useColleges = () =>
  useQuery({ queryKey: ['colleges'], queryFn: () => get<College[]>('/colleges') })

/** The college picked in the sidebar; null means all the person can reach. */
export const useSelectedCollege = () => useCollegeStore((s) => s.collegeId)

export type TreeRow = { college: College; depth: number }

/** Parents first, children indented below them. A unit whose parent is out of
 *  reach is shown at the top level. */
export const flattenTree = (colleges: College[]): TreeRow[] => {
  const ids = new Set(colleges.map((c) => c.id))
  const children = new Map<number | null, College[]>()
  for (const c of colleges) {
    const parent = c.parent_id !== null && ids.has(c.parent_id) ? c.parent_id : null
    children.set(parent, [...(children.get(parent) ?? []), c])
  }
  const rows: TreeRow[] = []
  const walk = (parent: number | null, depth: number) => {
    for (const college of children.get(parent) ?? []) {
      rows.push({ college, depth })
      walk(college.id, depth + 1)
    }
  }
  walk(null, 0)
  return rows
}

export const collegeOptions = (colleges: College[]) =>
  flattenTree(colleges).map(({ college, depth }) => ({
    value: String(college.id),
    label: `${'\u2003'.repeat(depth)}${college.college_name}`
  }))
