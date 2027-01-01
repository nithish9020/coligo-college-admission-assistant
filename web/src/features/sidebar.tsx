import { useState } from 'react'
import { Link, useRouterState } from '@tanstack/react-router'
import {
  Activity,
  Building2,
  Check,
  ChevronsUpDown,
  CircleQuestionMark,
  FileText,
  GraduationCap,
  KeyRound,
  LayoutDashboard,
  LifeBuoy,
  LogOut,
  Menu,
  MessagesSquare,
  PanelLeftClose,
  PanelLeftOpen,
  Sparkles,
  Users,
  type LucideIcon
} from 'lucide-react'
import { ColigoLogo } from '@/components/brand/ColigoLogo'
import { Popover, PopoverClose, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { ACCENTS } from '@/constants/theme.constants'
import { can } from '@/lib/access'
import { initials, ROLE } from '@/lib/format'
import { flattenTree, useColleges, useIsPhone } from '@/lib/hooks'
import type { Module, SessionUser } from '@/lib/types'
import { cn } from '@/lib/utils'
import { useAccentStore } from '@/store/useAccentStore'
import { useAuthStore } from '@/store/useAuthStore'
import { useCollegeStore } from '@/store/useCollegeStore'
import { NotificationBell } from './notifications'

type NavItem = { to: string; label: string; icon: LucideIcon; module?: Module }

export const NAV: Array<{ label: string; items: NavItem[] }> = [
  {
    label: 'Work',
    items: [
      { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, module: 'DASHBOARD' },
      { to: '/documents', label: 'Documents', icon: FileText, module: 'DOCUMENTS' },
      { to: '/gaps', label: 'Knowledge gaps', icon: CircleQuestionMark, module: 'DOCUMENTS' },
      { to: '/ask', label: 'Ask documents', icon: Sparkles, module: 'ASSISTANT' }
    ]
  },
  {
    label: 'Students',
    items: [
      { to: '/escalations', label: 'Escalations', icon: LifeBuoy, module: 'ESCALATIONS' },
      {
        to: '/conversations',
        label: 'Conversations',
        icon: MessagesSquare,
        module: 'CONVERSATIONS'
      },
      { to: '/admission-tools', label: 'Admission tools', icon: GraduationCap }
    ]
  },
  {
    label: 'Manage',
    items: [
      { to: '/colleges', label: 'Colleges', icon: Building2, module: 'COLLEGES' },
      { to: '/team', label: 'Team', icon: Users, module: 'USERS' },
      { to: '/monitoring', label: 'Monitoring', icon: Activity, module: 'MONITORING' }
    ]
  }
]

const Avatar = ({ name, active }: { name: string; active?: boolean }) => (
  <span
    className={cn(
      'flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold',
      active ? 'bg-brand text-white' : 'bg-brand-soft text-brand-ink'
    )}
  >
    {initials(name)}
  </span>
)

const CollegeSwitcher = ({ compact }: { compact: boolean }) => {
  const { data: colleges = [] } = useColleges()
  const { collegeId, setCollegeId } = useCollegeStore()
  const current = colleges.find((c) => c.id === collegeId)
  const only = colleges.length === 1 ? colleges[0] : undefined
  const name = current?.college_name ?? only?.college_name ?? 'All my colleges'
  const option = 'flex w-full cursor-pointer items-center gap-2.5 rounded-2xl py-2 pr-3 text-left'
  return (
    <Popover>
      <PopoverTrigger
        aria-label='Choose a college'
        title={name}
        disabled={colleges.length < 2}
        className={cn(
          'flex w-full items-center gap-2.5 rounded-full border border-hairline-soft bg-subtle p-1.5 text-left transition-colors enabled:cursor-pointer enabled:hover:bg-hover',
          compact && 'justify-center border-transparent bg-transparent p-0'
        )}
      >
        <Avatar name={name} />
        {!compact && (
          <>
            <span className='min-w-0 flex-1 truncate text-[13px] font-medium'>{name}</span>
            {colleges.length > 1 && (
              <ChevronsUpDown className='mr-2 h-3.5 w-3.5 shrink-0 text-ink-faint' />
            )}
          </>
        )}
      </PopoverTrigger>
      <PopoverContent side='bottom' className='max-h-96 w-80 overflow-y-auto p-2'>
        {[{ college: null, depth: 0 }, ...flattenTree(colleges)].map(({ college, depth }) => {
          const label = college?.college_name ?? 'All my colleges'
          const selected = (college?.id ?? null) === collegeId
          return (
            <PopoverClose
              key={college?.id ?? 0}
              onClick={() => setCollegeId(college?.id ?? null)}
              style={{ paddingLeft: 8 + depth * 16 }}
              className={cn(option, selected ? 'bg-brand-soft' : 'hover:bg-hover')}
            >
              <Avatar name={label} active={selected} />
              <span className='min-w-0 flex-1 truncate text-[13px]'>{label}</span>
              {selected && <Check className='h-4 w-4 shrink-0 text-brand' />}
            </PopoverClose>
          )
        })}
      </PopoverContent>
    </Popover>
  )
}

const AccountMenu = ({
  user,
  compact,
  onChangePassword
}: {
  user: SessionUser
  compact: boolean
  onChangePassword: () => void
}) => {
  const logout = useAuthStore((s) => s.logout)
  const { accent, setAccent } = useAccentStore()
  const row =
    'flex w-full cursor-pointer items-center gap-2.5 rounded-2xl px-3 py-2 text-left text-[13px] hover:bg-hover'
  return (
    <Popover>
      <PopoverTrigger
        aria-label='Your account'
        className={cn(
          'flex w-full cursor-pointer items-center gap-2.5 rounded-full p-1.5 text-left hover:bg-hover',
          compact && 'justify-center p-0'
        )}
      >
        <Avatar name={user.name} />
        {!compact && (
          <>
            <span className='flex min-w-0 flex-1 flex-col'>
              <span className='truncate text-[13px] leading-tight font-medium'>{user.name}</span>
              <span className='truncate text-[11.5px] leading-tight text-ink-muted'>
                {ROLE[user.role]}
              </span>
            </span>
            <ChevronsUpDown className='mr-2 h-3.5 w-3.5 shrink-0 text-ink-faint' />
          </>
        )}
      </PopoverTrigger>
      <PopoverContent side='top' className='w-64 p-2'>
        <div className='px-3 py-2'>
          <p className='truncate text-[13px] font-medium'>{user.name}</p>
          <p className='truncate text-[12px] text-ink-muted'>{user.email}</p>
        </div>
        <div className='px-3 pt-1 pb-3'>
          <p className='mb-2 text-[12px] text-ink-muted'>Colour</p>
          <div role='radiogroup' aria-label='Colour' className='flex gap-2'>
            {ACCENTS.map((option) => (
              <button
                key={option.id}
                type='button'
                role='radio'
                aria-checked={accent === option.id}
                aria-label={option.label}
                title={option.label}
                onClick={() => setAccent(option.id)}
                className={cn(
                  'size-6 cursor-pointer rounded-full ring-2 ring-offset-2',
                  accent === option.id ? 'ring-ink' : 'ring-transparent'
                )}
                style={{ backgroundColor: option.swatch }}
              />
            ))}
          </div>
        </div>
        <PopoverClose onClick={onChangePassword} className={row}>
          <KeyRound className='h-4 w-4 text-ink-faint' /> Change password
        </PopoverClose>
        <PopoverClose onClick={() => void logout()} className={row}>
          <LogOut className='h-4 w-4 text-ink-faint' /> Sign out
        </PopoverClose>
      </PopoverContent>
    </Popover>
  )
}

export const Sidebar = ({
  user,
  onChangePassword
}: {
  user: SessionUser
  onChangePassword: () => void
}) => {
  const path = useRouterState({ select: (s) => s.location.pathname })
  const phone = useIsPhone()
  const [narrow, setNarrow] = useState(() => window.innerWidth < 1100)
  const [open, setOpen] = useState(false)
  const compact = narrow && !phone
  const Toggle = compact ? PanelLeftOpen : PanelLeftClose
  const toggle = (
    <button
      type='button'
      onClick={() => (phone ? setOpen(false) : setNarrow(!narrow))}
      aria-label={phone ? 'Close the menu' : compact ? 'Expand the menu' : 'Collapse the menu'}
      className='flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-full text-ink-faint hover:bg-hover hover:text-ink'
    >
      <Toggle className='h-4 w-4' />
    </button>
  )
  const menu = (
    <aside
      className={cn(
        'surface flex shrink-0 flex-col overflow-hidden rounded-[30px] transition-[width] duration-200',
        phone ? 'absolute inset-y-3 left-3' : 'my-3 ml-3',
        compact ? 'w-[68px]' : 'w-[248px]'
      )}
    >
      <div
        className={cn(
          'flex shrink-0 items-center gap-2 pt-5 pb-4',
          compact ? 'flex-col' : 'justify-between pr-3 pl-5'
        )}
      >
        <ColigoLogo compact={compact} />
        <div className={cn('flex items-center gap-1', compact && 'flex-col')}>
          {!phone && <NotificationBell />}
          {toggle}
        </div>
      </div>
      <div className='px-3 pb-4'>
        <CollegeSwitcher compact={compact} />
      </div>
      <nav aria-label='Main' className='no-scrollbar flex-1 overflow-y-auto px-3 pb-4'>
        {NAV.map((group) => {
          const items = group.items.filter((i) => !i.module || can(user, i.module))
          if (items.length === 0) return null
          return (
            <div key={group.label} className='mb-4'>
              {!compact && (
                <p className='mb-1 px-3 text-[11.5px] font-medium text-ink-muted'>{group.label}</p>
              )}
              <ul className='flex flex-col gap-0.5'>
                {items.map(({ to, label, icon: Icon }) => {
                  const active = path === to || path.startsWith(`${to}/`)
                  return (
                    <li key={to}>
                      <Link
                        to={to}
                        onClick={() => setOpen(false)}
                        title={compact ? label : undefined}
                        aria-label={label}
                        aria-current={active ? 'page' : undefined}
                        className={cn(
                          'group flex h-10 items-center gap-3 rounded-full px-3.5 text-[13.5px] transition-colors',
                          compact && 'justify-center px-0',
                          active
                            ? 'bg-brand-soft font-semibold text-brand-ink'
                            : 'text-ink-muted hover:bg-hover hover:text-ink'
                        )}
                      >
                        <Icon
                          className={cn('h-[18px] w-[18px] shrink-0', active && 'text-brand')}
                        />
                        {!compact && <span className='truncate'>{label}</span>}
                      </Link>
                    </li>
                  )
                })}
              </ul>
            </div>
          )
        })}
      </nav>
      <div className='shrink-0 border-t border-hairline-soft p-3'>
        <AccountMenu user={user} compact={compact} onChangePassword={onChangePassword} />
      </div>
    </aside>
  )
  if (!phone) return menu
  return (
    <>
      <header className='surface mx-3 mt-3 flex shrink-0 items-center gap-2 rounded-full py-2 pr-3 pl-2'>
        <button
          type='button'
          aria-label='Open the menu'
          aria-expanded={open}
          onClick={() => setOpen(true)}
          className='flex h-9 w-9 cursor-pointer items-center justify-center rounded-full hover:bg-hover'
        >
          <Menu className='h-5 w-5' />
        </button>
        <ColigoLogo />
        <span className='ml-auto'>
          <NotificationBell />
        </span>
      </header>
      {open && (
        <div
          className='fixed inset-0 z-40 bg-ink/25'
          onClick={(e) => e.target === e.currentTarget && setOpen(false)}
          onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}
        >
          {menu}
        </div>
      )}
    </>
  )
}
