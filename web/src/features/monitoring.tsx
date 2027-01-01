import { useState } from 'react'
import { Link } from '@tanstack/react-router'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { CircleCheck, CircleX, Download, TriangleAlert } from 'lucide-react'
import { DataTable } from '@/components/common/DataTable'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorState } from '@/components/common/ErrorState'
import { LoadingSkeleton } from '@/components/common/LoadingSkeleton'
import { Pagination } from '@/components/common/Pagination'
import { Panel } from '@/components/common/Panel'
import { SearchInput } from '@/components/common/SearchInput'
import { Segmented } from '@/components/common/Segmented'
import { SelectDropdown } from '@/components/common/SelectDropdown'
import { PageHeader } from '@/components/layout/PageHeader'
import { SectionBar } from '@/components/layout/SectionBar'
import { Button, buttonVariants } from '@/components/ui/button'
import { api, errorText, fileUrl, get } from '@/lib/api'
import { date, dateTime, fileSize, relative, ROLE, sentence } from '@/lib/format'
import { useAction, useDebounce, useSelectedCollege } from '@/lib/hooks'
import type { AuditItem, CollegeDocument, Monitoring, Page } from '@/lib/types'
import { useAuthStore } from '@/store/useAuthStore'

const STATE = {
  ok: [CircleCheck, 'text-pass'],
  warn: [TriangleAlert, 'text-warn'],
  down: [CircleX, 'text-fail']
} as const

const DocumentLines = ({
  items,
  empty,
  note
}: {
  items: CollegeDocument[]
  empty: string
  note: (d: CollegeDocument) => string
}) =>
  items.length === 0 ? (
    <p className='text-[13px] text-ink-muted'>{empty}</p>
  ) : (
    <ul className='divide-y divide-hairline-soft'>
      {items.map((d) => (
        <li key={d.id} className='py-2.5'>
          <p className='text-[13.5px] font-medium'>{d.title}</p>
          <p className='text-[12px] text-ink-muted'>
            {d.college_name} · {note(d)}
          </p>
        </li>
      ))}
    </ul>
  )

const SystemTab = () => {
  const college_id = useSelectedCollege()
  const isSuper = useAuthStore((s) => s.user?.role === 'SUPER_ADMIN')
  const { data, error, refetch } = useQuery({
    queryKey: ['monitoring', college_id],
    queryFn: () => get<Monitoring>('/monitoring', { college_id }),
    refetchInterval: 15_000
  })
  const route = useAction(
    async () => (await api.post<{ message: string }>('/monitoring/route-questions')).data,
    { done: (r) => r.message }
  )
  if (error && !data) {
    return <ErrorState message={errorText(error)} onRetry={() => void refetch()} />
  }
  if (!data) return <LoadingSkeleton rows={5} columns={3} />
  const unrouted = data.unrouted_conversations + data.unrouted_escalations
  return (
    <div className='grid items-start gap-5 xl:grid-cols-2'>
      <Panel title='Services'>
        <ul className='divide-y divide-hairline-soft'>
          {data.services.map((s) => {
            const [Icon, tone] = STATE[s.state]
            return (
              <li key={s.name} className='flex items-start gap-3 py-2.5'>
                <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${tone}`} aria-label={s.state} />
                <span className='text-[13.5px] font-medium'>{s.name}</span>
                <span className='ml-auto max-w-[55%] text-right text-[12.5px] text-ink-muted'>
                  {s.detail}
                </span>
              </li>
            )
          })}
        </ul>
        <p className='mt-3 border-t border-hairline-soft pt-3 text-[12.5px] text-ink-muted'>
          {data.processing} being read now · {fileSize(data.storage_bytes)} of files stored
        </p>
      </Panel>
      <Panel
        title='Documents that failed'
        action={
          data.failed.length > 0 && (
            <Link to='/documents' className={buttonVariants({ variant: 'outline', size: 'sm' })}>
              Open documents
            </Link>
          )
        }
      >
        <DocumentLines
          items={data.failed}
          empty='Every document was read.'
          note={(d) => d.error ?? ''}
        />
      </Panel>
      <Panel title='Out of date soon' hint='Valid for 30 more days or less'>
        <DocumentLines
          items={data.expiring}
          empty='Nothing expires in the next 30 days.'
          note={(d) => `valid until ${date(d.valid_until)}`}
        />
      </Panel>
      {isSuper && (
        <Panel
          title='Questions without a college'
          hint='Only platform admins see these'
          action={
            <Button
              size='sm'
              variant='outline'
              disabled={route.isPending || unrouted === 0}
              onClick={() => route.mutate(undefined)}
            >
              Match again
            </Button>
          }
        >
          <p className='text-[13.5px]'>
            {data.unrouted_conversations} chats and {data.unrouted_escalations} open escalations
            name no college in the portal.
          </p>
          <p className='mt-1 text-[12.5px] text-ink-muted'>
            After adding a college or its short name, match again to move them to it.
          </p>
        </Panel>
      )}
    </div>
  )
}

const isEmpty = (value: unknown) => value === null || value === undefined || value === ''
/** PUBLIC -> Public; other values as they are. */
const show = (value: unknown): string =>
  isEmpty(value)
    ? 'empty'
    : typeof value === 'string' && /^[A-Z_]{3,}$/.test(value)
      ? sentence(value)
      : String(value)

const AuditTab = () => {
  const college_id = useSelectedCollege()
  const [search, setSearch] = useState('')
  const [target_type, setType] = useState('')
  const [page, setPage] = useState(1)
  const size = 25
  const filters = { search: useDebounce(search), target_type, college_id }
  const filterKey = JSON.stringify(filters)
  const [lastKey, setLastKey] = useState(filterKey)
  if (lastKey !== filterKey) {
    setLastKey(filterKey)
    setPage(1)
  }
  const { data, error, isLoading } = useQuery({
    queryKey: ['audit', filters, page],
    queryFn: () => get<Page<AuditItem>>('/audit', { ...filters, page, size }),
    placeholderData: keepPreviousData
  })
  if (error && !data) return <ErrorState message={errorText(error)} />
  return (
    <>
      <SectionBar
        actions={
          <a
            href={fileUrl('/audit/export', filters)}
            className={buttonVariants({ variant: 'outline' })}
          >
            <Download /> Export
          </a>
        }
      >
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder='Person or record'
          containerClassName='max-w-72'
        />
        <SelectDropdown
          value={target_type}
          onChange={setType}
          placeholder='All activity'
          options={[
            { value: 'document', label: 'Documents' },
            { value: 'escalation', label: 'Escalations' },
            { value: 'gap', label: 'Knowledge gaps' },
            { value: 'user', label: 'Accounts' },
            { value: 'export', label: 'Exports' },
            { value: 'college', label: 'Colleges' }
          ]}
        />
      </SectionBar>
      <DataTable
        data={data?.items ?? []}
        isLoading={isLoading}
        keyExtractor={(a) => String(a.id)}
        empty={<EmptyState title='No activity' />}
        columns={[
          {
            header: 'When',
            cell: (a) => <span title={relative(a.created_at)}>{dateTime(a.created_at)}</span>
          },
          {
            header: 'Who',
            cell: (a) => (
              <>
                {a.actor_name}
                {a.actor_role && (
                  <span className='block text-[12px] text-ink-muted'>{ROLE[a.actor_role]}</span>
                )}
              </>
            )
          },
          {
            header: 'What',
            className: 'max-w-[460px] whitespace-normal',
            cell: (a) => (
              <>
                <span className='font-medium'>{sentence(a.action)}</span>
                {a.target_name && a.target_name !== a.actor_name && `: ${a.target_name}`}
                {a.changes && (
                  <span className='block text-[12px] break-words text-ink-muted'>
                    {Object.entries(a.changes)
                      .map(
                        ([k, [from, to]]) =>
                          `${sentence(k.replace('access.', ''))}: ${isEmpty(from) ? '' : `${show(from)} to `}${show(to)}`
                      )
                      .join(' · ')}
                  </span>
                )}
              </>
            )
          },
          {
            header: 'College',
            className: 'max-w-[200px] truncate',
            cell: (a) => a.college_name ?? '—'
          },
          { header: 'Address', cell: (a) => a.ip_address ?? '—' }
        ]}
      />
      <Pagination
        currentPage={page}
        pageSize={size}
        totalItems={data?.total ?? 0}
        totalPages={Math.max(1, Math.ceil((data?.total ?? 0) / size))}
        onPageChange={setPage}
      />
    </>
  )
}

const MonitoringPage = () => {
  const [tab, setTab] = useState<'system' | 'audit'>('system')
  return (
    <div className='animate-rise'>
      <PageHeader
        title='Monitoring'
        actions={
          <Segmented
            ariaLabel='View'
            value={tab}
            onChange={setTab}
            options={[
              { value: 'system', label: 'System' },
              { value: 'audit', label: 'Activity log' }
            ]}
          />
        }
      />
      {tab === 'system' ? <SystemTab /> : <AuditTab />}
    </div>
  )
}

export default MonitoringPage
