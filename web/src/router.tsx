import { lazy, Suspense, useState, type ComponentType } from 'react'
import {
  createRootRoute,
  createRoute,
  createRouter,
  Navigate,
  Outlet
} from '@tanstack/react-router'
import { ColigoMark } from '@/components/brand/ColigoLogo'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorState } from '@/components/common/ErrorState'
import { LoadingSkeleton } from '@/components/common/LoadingSkeleton'
import { ChangePasswordDialog, ChangePasswordPage, LoginPage } from '@/features/auth'
import { NAV, Sidebar } from '@/features/sidebar'
import { can } from '@/lib/access'
import type { Module } from '@/lib/types'
import { useAuthStore, useSession } from '@/store/useAuthStore'

const Splash = () => (
  <div className='page-wash flex h-screen items-center justify-center' role='status'>
    <ColigoMark className='h-10 w-10 animate-pulse' />
    <span className='sr-only'>Loading</span>
  </div>
)

const Shell = () => {
  const { user, ready } = useSession()
  const [changing, setChanging] = useState(false)
  if (!ready) return <Splash />
  if (!user) return <Navigate to='/login' />
  if (user.must_change_password) return <Navigate to='/change-password' />
  return (
    <div className='page-wash flex h-dvh overflow-hidden text-ink max-md:flex-col'>
      <Sidebar user={user} onChangePassword={() => setChanging(true)} />
      <main className='min-w-0 flex-1 overflow-x-hidden overflow-y-auto px-8 pt-7 pb-10 max-md:px-3 max-md:pt-5'>
        <Suspense fallback={<LoadingSkeleton rows={6} columns={4} />}>
          <Outlet />
        </Suspense>
      </main>
      {changing && <ChangePasswordDialog onClose={() => setChanging(false)} />}
    </div>
  )
}

/** The first page this person may open. */
const Home = () => {
  const user = useAuthStore((s) => s.user)
  const first = NAV.flatMap((g) => g.items).find((i) => !i.module || can(user, i.module))
  return <Navigate to={first?.to ?? '/admission-tools'} />
}

const page = (module: Module | null, Page: ComponentType) => {
  const Guarded = () => {
    const user = useAuthStore((s) => s.user)
    if (module && !can(user, module)) {
      return (
        <EmptyState
          title='You do not have access to this page'
          message='Ask your college admin if you need it.'
        />
      )
    }
    return <Page />
  }
  return Guarded
}

const root = createRootRoute({
  component: Outlet,
  errorComponent: () => (
    <div className='page-wash flex h-screen items-center justify-center p-6'>
      <ErrorState
        title='This page stopped working'
        message='Reload to try again.'
        onRetry={() => window.location.reload()}
      />
    </div>
  ),
  notFoundComponent: () => <Navigate to='/' />
})
const shell = createRoute({ getParentRoute: () => root, id: 'shell', component: Shell })

const inShell = (path: string, module: Module | null, component: ComponentType) =>
  createRoute({ getParentRoute: () => shell, path, component: page(module, component) })

const pages = [
  createRoute({ getParentRoute: () => shell, path: '/', component: Home }),
  inShell(
    '/dashboard',
    'DASHBOARD',
    lazy(() => import('@/features/dashboard'))
  ),
  inShell(
    '/documents',
    'DOCUMENTS',
    lazy(() => import('@/features/documents'))
  ),
  inShell(
    '/gaps',
    'DOCUMENTS',
    lazy(() => import('@/features/gaps'))
  ),
  inShell(
    '/ask',
    'ASSISTANT',
    lazy(() => import('@/features/ask'))
  ),
  inShell(
    '/escalations',
    'ESCALATIONS',
    lazy(() => import('@/features/escalations'))
  ),
  inShell(
    '/conversations',
    'CONVERSATIONS',
    lazy(() => import('@/features/conversations'))
  ),
  inShell(
    '/admission-tools',
    null,
    lazy(() => import('@/features/tools'))
  ),
  inShell(
    '/colleges',
    'COLLEGES',
    lazy(() => import('@/features/colleges'))
  ),
  inShell(
    '/team',
    'USERS',
    lazy(() => import('@/features/team'))
  ),
  inShell(
    '/monitoring',
    'MONITORING',
    lazy(() => import('@/features/monitoring'))
  )
]

const StudentChat = lazy(() => import('@/features/student-chat'))

const tree = root.addChildren([
  shell.addChildren(pages),
  createRoute({ getParentRoute: () => root, path: '/login', component: LoginPage }),
  createRoute({
    getParentRoute: () => root,
    path: '/change-password',
    component: ChangePasswordPage
  }),
  createRoute({
    getParentRoute: () => root,
    path: '/demo',
    component: () => (
      <Suspense fallback={<Splash />}>
        <StudentChat />
      </Suspense>
    )
  })
])

export const router = createRouter({ routeTree: tree })
