import { useState, type FormEvent } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { KeyRound, Pencil, Plus, Trash2 } from 'lucide-react'
import { Confirm } from '@/components/common/Confirm'
import { DataTable } from '@/components/common/DataTable'
import { Drawer } from '@/components/common/Drawer'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorState } from '@/components/common/ErrorState'
import { Field } from '@/components/common/Field'
import { IconButton } from '@/components/common/IconButton'
import { Pagination } from '@/components/common/Pagination'
import { SearchInput } from '@/components/common/SearchInput'
import { Segmented } from '@/components/common/Segmented'
import { SelectDropdown } from '@/components/common/SelectDropdown'
import { StatusBadge } from '@/components/common/StatusBadge'
import { PageHeader } from '@/components/layout/PageHeader'
import { SectionBar } from '@/components/layout/SectionBar'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { levelOf, useCan } from '@/lib/access'
import { api, errorText, get } from '@/lib/api'
import { initials, LEVEL, MODULE, MODULES, relative, ROLE } from '@/lib/format'
import {
  collegeOptions,
  useAction,
  useColleges,
  useDebounce,
  useSelectedCollege
} from '@/lib/hooks'
import type { Level, Module, Page, Role, User } from '@/lib/types'
import { useAuthStore } from '@/store/useAuthStore'

const LEVELS: Level[] = ['NONE', 'VIEW', 'EDIT']
const ROLE_HINT: Record<Role, string> = {
  SUPER_ADMIN: 'Everything, in every college',
  ADMIN: 'Runs this college and every unit below it',
  MANAGER: 'Manages staff of the same unit',
  STAFF: 'Works in the areas you choose below',
  AUDITOR: 'Reads everything in the college, changes nothing'
}
/** Starting point for a new account; each line can be changed. */
const DEFAULTS: Record<Role, Partial<Record<Module, Level>>> = {
  SUPER_ADMIN: {},
  ADMIN: Object.fromEntries(MODULES.map((m) => [m, 'EDIT'])),
  MANAGER: {
    DASHBOARD: 'VIEW',
    DOCUMENTS: 'EDIT',
    ASSISTANT: 'VIEW',
    ESCALATIONS: 'EDIT',
    CONVERSATIONS: 'VIEW',
    MONITORING: 'VIEW',
    COLLEGES: 'VIEW',
    USERS: 'EDIT'
  },
  STAFF: { DASHBOARD: 'VIEW', DOCUMENTS: 'VIEW', ASSISTANT: 'VIEW', ESCALATIONS: 'EDIT' },
  AUDITOR: {}
}

const UserDrawer = ({ user, onClose }: { user: User | null; onClose: () => void }) => {
  const me = useAuthStore((s) => s.user)!
  const selected = useSelectedCollege()
  const { data: colleges = [] } = useColleges()
  const readOnly = user !== null && !user.can_manage
  const startRole: Role = user?.role ?? 'STAFF'
  const capped = (role: Role) =>
    Object.fromEntries(
      MODULES.map((m) => {
        const wanted = DEFAULTS[role][m] ?? 'NONE'
        const mine = levelOf(me, m)
        return [m, LEVELS[Math.min(LEVELS.indexOf(wanted), LEVELS.indexOf(mine))]]
      })
    ) as Record<Module, Level>
  const [form, setForm] = useState({
    name: user?.name ?? '',
    email: user?.email ?? '',
    employee_id: user?.employee_id ?? '',
    phone_number: user?.phone_number ?? '',
    password: '',
    role: startRole,
    status: user?.status ?? 'ACTIVE',
    college_id: String(user?.college_id ?? selected ?? me.college_id ?? ''),
    manager_id: String(user?.manager_id ?? ''),
    access_expires_at: user?.access_expires_at?.slice(0, 10) ?? ''
  })
  const [access, setAccess] = useState<Record<Module, Level>>(() =>
    user
      ? (Object.fromEntries(
          MODULES.map((m) => [m, user.module_access.find((a) => a.module === m)?.access ?? 'NONE'])
        ) as Record<Module, Level>)
      : capped(startRole)
  )
  const { data: people } = useQuery({
    queryKey: ['users', 'managers'],
    queryFn: () => get<Page<User>>('/users', { size: 200, status: 'ACTIVE' })
  })
  const roles: Role[] =
    me.role === 'SUPER_ADMIN'
      ? user
        ? ['ADMIN', 'MANAGER', 'STAFF', 'AUDITOR']
        : ['ADMIN', 'MANAGER', 'STAFF', 'AUDITOR', 'SUPER_ADMIN']
      : me.role === 'ADMIN'
        ? [
            // A college admin adds other admins only in the units below.
            ...(Number(form.college_id) !== me.college_id ? (['ADMIN'] as const) : []),
            'MANAGER',
            'STAFF',
            'AUDITOR'
          ]
        : ['STAFF']
  const roleOptions = (roles.includes(form.role) ? roles : [form.role, ...roles]).map((r) => ({
    value: r,
    label: ROLE[r]
  }))
  const matrix = form.role !== 'SUPER_ADMIN' && form.role !== 'AUDITOR'
  const save = useAction(
    (): Promise<unknown> => {
      const shared = {
        name: form.name.trim(),
        email: form.email.trim(),
        employee_id: form.employee_id.trim(),
        phone_number: form.phone_number.trim() || null,
        role: form.role,
        manager_id: form.manager_id ? Number(form.manager_id) : null,
        // The last day is included.
        access_expires_at: form.access_expires_at
          ? new Date(`${form.access_expires_at}T23:59:59`).toISOString()
          : null,
        module_access: matrix ? MODULES.map((module) => ({ module, access: access[module] })) : []
      }
      return user
        ? api.patch(`/users/${user.id}`, { ...shared, status: form.status })
        : api.post('/users', {
            ...shared,
            password: form.password,
            college_id: form.college_id ? Number(form.college_id) : null
          })
    },
    { done: user ? 'Saved' : 'Account created', then: onClose }
  )
  const field = (key: 'name' | 'email' | 'employee_id' | 'phone_number' | 'password') => ({
    value: form[key],
    disabled: readOnly,
    onChange: (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value })
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    save.mutate(undefined)
  }

  return (
    <Drawer
      title={user ? user.name : 'Add a person'}
      description={user ? (user.college_name ?? 'All colleges') : undefined}
      onClose={onClose}
      footer={
        readOnly ? (
          <p className='mr-auto text-[12.5px] text-ink-muted'>You cannot change this account.</p>
        ) : (
          <>
            <Button variant='plain' onClick={onClose}>
              Cancel
            </Button>
            <Button type='submit' form='person' disabled={save.isPending}>
              {user ? 'Save changes' : 'Create account'}
            </Button>
          </>
        )
      }
    >
      <form id='person' onSubmit={submit} className='space-y-5'>
        <Field label='Name' required maxLength={120} {...field('name')} />
        <Field label='Email' type='email' required {...field('email')} />
        <div className='grid gap-4 sm:grid-cols-2'>
          <Field label='Employee ID' required maxLength={40} {...field('employee_id')} />
          <Field label='Phone (optional)' type='tel' {...field('phone_number')} />
        </div>
        {!user && (
          <Field
            label='First password'
            type='text'
            autoComplete='off'
            required
            minLength={8}
            hint='At least 8 characters, with letters and numbers. They choose their own at the first sign-in.'
            {...field('password')}
          />
        )}
        {!user && form.role !== 'SUPER_ADMIN' && colleges.length > 1 && (
          <SelectDropdown
            label='College'
            labelPosition='top'
            fullWidth
            searchable={colleges.length > 8}
            value={form.college_id}
            onChange={(college_id) => setForm({ ...form, college_id })}
            options={collegeOptions(colleges)}
          />
        )}
        <div>
          <SelectDropdown<Role>
            label='Role'
            labelPosition='top'
            fullWidth
            disabled={readOnly || user?.role === 'SUPER_ADMIN'}
            value={form.role}
            onChange={(role) => {
              setForm({ ...form, role })
              setAccess(capped(role))
            }}
            options={roleOptions}
          />
          <p className='mt-1 text-[11.5px] text-ink-muted'>{ROLE_HINT[form.role]}</p>
        </div>
        {form.role !== 'SUPER_ADMIN' && (
          <SelectDropdown
            label='Line manager'
            labelPosition='top'
            fullWidth
            searchable
            disabled={readOnly}
            placeholder='None'
            value={form.manager_id}
            onChange={(manager_id) => setForm({ ...form, manager_id })}
            options={(people?.items ?? [])
              .filter((p) => p.id !== user?.id && p.role !== 'AUDITOR')
              .map((p) => ({ value: String(p.id), label: `${p.name}, ${ROLE[p.role]}` }))}
          />
        )}
        <Field
          label='Access ends (optional)'
          type='date'
          disabled={readOnly}
          hint='The account stops working after this day'
          value={form.access_expires_at}
          onChange={(e) => setForm({ ...form, access_expires_at: e.target.value })}
        />
        {user && (
          <div className='flex items-center justify-between gap-3 rounded-3xl bg-rail p-4'>
            <p className='text-[13px] font-semibold'>Account</p>
            <Segmented
              ariaLabel='Account status'
              value={form.status}
              onChange={(status) => !readOnly && setForm({ ...form, status })}
              className='h-8 shadow-none'
              options={[
                { value: 'ACTIVE', label: 'Active' },
                { value: 'INACTIVE', label: 'Switched off' }
              ]}
            />
          </div>
        )}
        {matrix && (
          <fieldset>
            <legend className='mb-2 text-[12.5px] font-semibold text-ink/80'>
              What they can do
            </legend>
            <div className='divide-y divide-hairline-soft rounded-3xl border border-hairline px-4'>
              {MODULES.map((m) => (
                <div key={m} className='flex items-center justify-between gap-3 py-2.5'>
                  <span className='min-w-0'>
                    <span className='block text-[13px] font-medium'>{MODULE[m].label}</span>
                    <span className='block text-[12px] text-ink-muted'>{MODULE[m].hint}</span>
                  </span>
                  <Segmented<Level>
                    ariaLabel={MODULE[m].label}
                    value={access[m]}
                    onChange={(level) => !readOnly && setAccess({ ...access, [m]: level })}
                    className='h-8 shrink-0 shadow-none'
                    options={LEVELS.filter(
                      (l) => l === access[m] || LEVELS.indexOf(l) <= LEVELS.indexOf(levelOf(me, m))
                    ).map((value) => ({ value, label: LEVEL[value] }))}
                  />
                </div>
              ))}
            </div>
          </fieldset>
        )}
      </form>
    </Drawer>
  )
}

const ResetDialog = ({ user, onClose }: { user: User; onClose: () => void }) => {
  const [password, setPassword] = useState('')
  const reset = useAction(() => api.post(`/users/${user.id}/password`, { password }), {
    done: `Password reset. ${user.name} chooses a new one at the next sign-in.`,
    then: onClose
  })
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className='gap-4 sm:max-w-md'>
        <DialogTitle className='text-[18px]'>Reset password</DialogTitle>
        <DialogDescription>
          {user.name} is signed out everywhere and signs in again with this password.
        </DialogDescription>
        <form
          className='space-y-4'
          onSubmit={(e) => {
            e.preventDefault()
            reset.mutate(undefined)
          }}
        >
          <Field
            label='New password'
            autoComplete='off'
            required
            minLength={8}
            hint='At least 8 characters, with letters and numbers'
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <div className='flex justify-end gap-2'>
            <Button variant='plain' onClick={onClose}>
              Cancel
            </Button>
            <Button type='submit' disabled={reset.isPending}>
              Reset password
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}

const TeamPage = () => {
  const college_id = useSelectedCollege()
  const canEdit = useCan('USERS', 'EDIT')
  const myRole = useAuthStore((s) => s.user?.role)
  const mayAdd = canEdit && myRole !== 'STAFF'
  const [search, setSearch] = useState('')
  const [role, setRole] = useState('')
  const [page, setPage] = useState(1)
  const [size, setSize] = useState(20)
  const [open, setOpen] = useState<{ kind: 'form' | 'reset' | 'delete'; user: User | null } | null>(
    null
  )
  const close = () => setOpen(null)
  const filters = { search: useDebounce(search), role, college_id }
  const filterKey = JSON.stringify(filters)
  const [lastKey, setLastKey] = useState(filterKey)
  if (lastKey !== filterKey) {
    setLastKey(filterKey)
    setPage(1)
  }
  const { data, error, isLoading, refetch } = useQuery({
    queryKey: ['users', filters, page, size],
    queryFn: () => get<Page<User>>('/users', { ...filters, page, size }),
    placeholderData: keepPreviousData
  })
  const remove = useAction((id: number) => api.delete(`/users/${id}`), {
    done: 'Account removed',
    then: close
  })

  return (
    <div className='animate-rise'>
      <PageHeader
        title='Team'
        actions={
          mayAdd && (
            <Button onClick={() => setOpen({ kind: 'form', user: null })}>
              <Plus /> Add a person
            </Button>
          )
        }
      />
      <SectionBar>
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder='Name, email or employee ID'
          containerClassName='max-w-72'
        />
        <SelectDropdown
          value={role}
          onChange={setRole}
          placeholder='All roles'
          options={(Object.keys(ROLE) as Role[]).map((value) => ({ value, label: ROLE[value] }))}
        />
      </SectionBar>
      {error && !data ? (
        <ErrorState message={errorText(error)} onRetry={() => void refetch()} />
      ) : (
        <>
          <DataTable
            data={data?.items ?? []}
            isLoading={isLoading}
            keyExtractor={(u) => String(u.id)}
            onRowClick={(user) => setOpen({ kind: 'form', user })}
            empty={<EmptyState title='Nobody found' />}
            columns={[
              {
                header: 'Name',
                cell: (u) => (
                  <button
                    type='button'
                    className='flex cursor-pointer items-center gap-3 text-left'
                  >
                    <span className='flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-brand-soft text-[11.5px] font-semibold text-brand-ink'>
                      {initials(u.name)}
                    </span>
                    <span>
                      <span className='block text-[13.5px] font-medium'>{u.name}</span>
                      <span className='block text-[12px] text-ink-muted'>{u.email}</span>
                    </span>
                  </button>
                )
              },
              { header: 'Role', cell: (u) => ROLE[u.role] },
              {
                header: 'College',
                className: 'max-w-[240px] truncate',
                cell: (u) => u.college_name ?? 'All colleges'
              },
              {
                header: 'Account',
                cell: (u) =>
                  u.status === 'INACTIVE' ? (
                    <StatusBadge tone='neutral' label='Off' />
                  ) : u.access_expires_at && new Date(u.access_expires_at) < new Date() ? (
                    <StatusBadge tone='warn' label='Ended' />
                  ) : (
                    <StatusBadge tone='pass' label='Active' />
                  )
              },
              {
                header: 'Last sign-in',
                cell: (u) => (u.last_login_at ? relative(u.last_login_at) : 'Never')
              },
              {
                header: <span className='sr-only'>Actions</span>,
                align: 'right',
                cell: (u) =>
                  u.can_manage && (
                    // These buttons sit in a row that opens on click.
                    <span className='inline-flex gap-1' onClick={(e) => e.stopPropagation()}>
                      <IconButton
                        title='Edit'
                        icon={<Pencil />}
                        onClick={() => setOpen({ kind: 'form', user: u })}
                      />
                      <IconButton
                        title='Reset password'
                        icon={<KeyRound />}
                        onClick={() => setOpen({ kind: 'reset', user: u })}
                      />
                      <IconButton
                        title='Remove'
                        icon={<Trash2 />}
                        onClick={() => setOpen({ kind: 'delete', user: u })}
                      />
                    </span>
                  )
              }
            ]}
          />
          <Pagination
            currentPage={page}
            pageSize={size}
            totalItems={data?.total ?? 0}
            totalPages={Math.max(1, Math.ceil((data?.total ?? 0) / size))}
            onPageChange={setPage}
            onPageSizeChange={(n) => {
              setSize(n)
              setPage(1)
            }}
          />
        </>
      )}
      {open?.kind === 'form' && (
        <UserDrawer key={open.user?.id ?? 'new'} user={open.user} onClose={close} />
      )}
      {open?.kind === 'reset' && open.user && <ResetDialog user={open.user} onClose={close} />}
      {open?.kind === 'delete' && open.user && (
        <Confirm
          title={`Remove ${open.user.name}?`}
          message='They are signed out at once and cannot sign in again. Their past work stays in the records.'
          action='Remove'
          busy={remove.isPending}
          onConfirm={() => remove.mutate(open.user!.id)}
          onClose={close}
        />
      )}
    </div>
  )
}

export default TeamPage
