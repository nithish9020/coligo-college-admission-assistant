import { describe, expect, it } from 'vitest'
import { axisRange, niceMax, smoothPath } from '@/components/charts'
import { can } from '@/lib/access'
import { flattenTree } from '@/lib/hooks'
import type { College, SessionUser } from '@/lib/types'

describe('charts', () => {
  it('rounds the axis up to an even number', () => {
    expect([0, 2, 3, 7, 11, 95, 140].map(niceMax)).toEqual([2, 2, 4, 8, 20, 100, 200])
  })
  it('puts round limits around the marks', () => {
    expect(axisRange(185.5, 190)).toEqual([180, 190])
    expect(axisRange(190, 190)).toEqual([190, 200])
    expect(axisRange(120, 181)).toEqual([120, 200])
  })
  it('never draws the curve outside the data', () => {
    const path = smoothPath([0, 100, 0, 0, 50].map((y, i) => [i * 10, y]))
    const heights = [...path.matchAll(/,(-?[\d.]+)/g)].map((m) => Number(m[1]))
    expect(Math.min(...heights)).toBeGreaterThanOrEqual(0)
    expect(Math.max(...heights)).toBeLessThanOrEqual(100)
  })
})

it('shows a unit at the top when its parent is out of reach', () => {
  const unit = (id: number, parent_id: number | null) => ({ id, parent_id }) as College
  const rows = flattenTree([unit(3, 2), unit(2, 99), unit(4, 3)])
  expect(rows.map((r) => [r.college.id, r.depth])).toEqual([
    [2, 0],
    [3, 1],
    [4, 2]
  ])
})

it('follows the same access rules as the server', () => {
  const user = (role: string) =>
    ({ role, module_access: [{ module: 'DOCUMENTS', access: 'VIEW' }] }) as unknown as SessionUser
  expect(can(user('STAFF'), 'DOCUMENTS')).toBe(true)
  expect(can(user('STAFF'), 'DOCUMENTS', 'EDIT')).toBe(false)
  expect(can(user('STAFF'), 'USERS')).toBe(false)
  expect(can(user('AUDITOR'), 'USERS')).toBe(true)
  expect(can(user('AUDITOR'), 'USERS', 'EDIT')).toBe(false)
  expect(can(user('SUPER_ADMIN'), 'USERS', 'EDIT')).toBe(true)
  expect(can(null, 'USERS')).toBe(false)
})
