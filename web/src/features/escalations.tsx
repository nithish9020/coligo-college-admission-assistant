import { useState } from 'react'
import { useNavigate, useSearch } from '@tanstack/react-router'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import {
  ArrowUpFromLine,
  BookPlus,
  CircleAlert,
  Download,
  Globe,
  Send,
  Smartphone,
  Sparkles
} from 'lucide-react'
import { toast } from 'sonner'
import { ChatLog } from '@/components/common/ChatLog'
import { DataTable } from '@/components/common/DataTable'
import { Drawer } from '@/components/common/Drawer'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorState } from '@/components/common/ErrorState'
import { TextArea } from '@/components/common/Field'
import { LoadingSkeleton } from '@/components/common/LoadingSkeleton'
import { Pagination } from '@/components/common/Pagination'
import { SearchInput } from '@/components/common/SearchInput'
import { Segmented } from '@/components/common/Segmented'
import { SelectDropdown } from '@/components/common/SelectDropdown'
import { StatusBadge, type StatusTone } from '@/components/common/StatusBadge'
import { PageHeader } from '@/components/layout/PageHeader'
import { SectionBar } from '@/components/layout/SectionBar'
import { Button, buttonVariants } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { useCan } from '@/lib/access'
import { api, errorText, fileUrl, get } from '@/lib/api'
import { dateTime, PRIORITY, relative } from '@/lib/format'
import {
  collegeOptions,
  useAction,
  useColleges,
  useDebounce,
  useSelectedCollege
} from '@/lib/hooks'
import type {
  DraftReply,
  Escalation,
  EscalationDetail,
  EscalationPage,
  EscalationStatus,
  PersonOption,
  Priority,
  ThreadMessage
} from '@/lib/types'
import { cn } from '@/lib/utils'
import { useAuthStore } from '@/store/useAuthStore'
import { AnswerDrawer } from './answer'

const STATUS: Record<EscalationStatus, { label: string; tone: StatusTone }> = {
  pending: { label: 'Waiting', tone: 'warn' },
  in_progress: { label: 'With staff', tone: 'info' },
  resolved: { label: 'Resolved', tone: 'pass' }
}
const PRIORITY_TONE: Record<Priority, StatusTone> = {
  LOW: 'neutral',
  NORMAL: 'neutral',
  HIGH: 'warn',
  URGENT: 'fail'
}
const priorityOptions = (Object.keys(PRIORITY) as Priority[]).map((value) => ({
  value,
  label: PRIORITY[value]
}))

const Due = ({ item }: { item: Escalation }) => {
  if (item.status === 'resolved')
    return <>Resolved {relative(item.resolved_at ?? item.created_at)}</>
  if (item.first_reply_at) return <>Answered {relative(item.first_reply_at)}</>
  if (!item.due_at) return <>—</>
  return item.overdue ? (
    <span className='inline-flex items-center gap-1 font-semibold text-fail'>
      <CircleAlert className='h-3.5 w-3.5' /> Was due {relative(item.due_at)}
    </span>
  ) : (
    <>Due {relative(item.due_at)}</>
  )
}

const Entry = ({
  m,
  whatsapp,
  onTeach
}: {
  m: ThreadMessage
  whatsapp: boolean
  onTeach?: () => void
}) => {
  if (m.kind === 'SYSTEM') {
    return (
      <li className='py-0.5 text-center text-[12px] text-ink-muted'>
        {m.body} by {m.author_name}, {dateTime(m.created_at)}
      </li>
    )
  }
  const student = m.kind === 'STUDENT'
  const note = m.kind === 'NOTE'
  const failed = m.kind === 'REPLY' && m.delivered === false
  return (
    <li className={cn('w-fit max-w-[88%]', !student && 'ml-auto')}>
      <p
        className={cn(
          'rounded-[22px] px-4 py-2.5 text-[13.5px] break-words whitespace-pre-wrap',
          student && 'rounded-bl-md bg-hover',
          note && 'rounded-br-md border border-dashed border-warn-border bg-warn-soft',
          m.kind === 'REPLY' && 'rounded-br-md bg-brand text-white',
          failed && 'bg-fail'
        )}
      >
        {m.body}
      </p>
      <p
        className={cn(
          'mt-1 px-2 text-[11.5px]',
          failed ? 'font-medium text-fail' : 'text-ink-muted',
          !student && 'text-right'
        )}
      >
        {student ? 'Student' : (m.author_name ?? 'Staff')}
        {note && ', note for staff only'}
        {failed && ', not delivered by WhatsApp'}
        {m.kind === 'REPLY' && m.delivered && ', sent'}
        {m.kind === 'REPLY' && !whatsapp && ', shown in the web chat'}, {dateTime(m.created_at)}
        {m.kind === 'REPLY' && onTeach && (
          <button
            type='button'
            onClick={onTeach}
            className='ml-2 inline-flex cursor-pointer items-center gap-1 font-medium text-brand-ink hover:underline'
          >
            <BookPlus className='h-3.5 w-3.5' /> Teach the assistant
          </button>
        )}
      </p>
    </li>
  )
}

const PassUpDialog = ({ id, onClose }: { id: number; onClose: () => void }) => {
  const [note, setNote] = useState('')
  const pass = useAction(
    async () => (await api.post<EscalationDetail>(`/escalations/${id}/escalate`, { note })).data,
    { done: (e) => `Passed up to ${e.assigned_to_name ?? 'your manager'}`, then: onClose }
  )
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className='gap-3 sm:max-w-md'>
        <DialogTitle className='text-[18px]'>Pass this question up</DialogTitle>
        <DialogDescription>
          It goes to the line manager, or to the next college admin above. The priority becomes at
          least high.
        </DialogDescription>
        <TextArea
          label='Note for them (optional)'
          value={note}
          maxLength={1000}
          onChange={(e) => setNote(e.target.value)}
        />
        <div className='flex justify-end gap-2'>
          <Button variant='plain' onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={pass.isPending} onClick={() => pass.mutate(undefined)}>
            <ArrowUpFromLine /> Pass up
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}

const Composer = ({ item }: { item: EscalationDetail }) => {
  const [kind, setKind] = useState<'REPLY' | 'NOTE'>('REPLY')
  const [text, setText] = useState('')
  const [basis, setBasis] = useState<string[] | null>(null)
  const send = useAction(
    async (resolve: boolean) => {
      const body = { message: text, kind, resolve }
      const url = `/escalations/${item.id}/reply`
      return (await api.post<EscalationDetail>(url, body)).data
    },
    {
      then: (detail) => {
        const last = detail.thread.at(-1)
        if (last?.kind === 'REPLY' && last.delivered === false) {
          toast.error('WhatsApp did not accept the message. The question stays open.')
          return
        }
        setText('')
        setBasis(null)
        toast.success(kind === 'NOTE' ? 'Note added' : 'Reply sent')
      }
    }
  )
  const suggest = useAction(
    async () => (await api.post<DraftReply>(`/escalations/${item.id}/draft`)).data,
    {
      then: ({ draft, sources }) => {
        if (!draft) {
          toast.info('The documents do not answer this question, so there is no suggestion.')
          return
        }
        setText(draft)
        setBasis(sources)
      }
    }
  )
  const empty = !text.trim() || send.isPending
  return (
    <div className='w-full'>
      <div className='mb-2 flex items-center justify-between gap-3'>
        <Segmented
          ariaLabel='Message type'
          value={kind}
          onChange={setKind}
          className='h-8 shadow-none'
          options={[
            { value: 'REPLY', label: 'Reply to student' },
            { value: 'NOTE', label: 'Staff note' }
          ]}
        />
        <span className='text-[12px] text-ink-muted'>
          {kind === 'NOTE'
            ? 'The student never sees this'
            : item.channel === 'whatsapp'
              ? 'Sent on WhatsApp'
              : 'Shown in the web chat'}
        </span>
      </div>
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={text.length > 150 ? 7 : 3}
        maxLength={3500}
        aria-label={kind === 'NOTE' ? 'Staff note' : 'Reply to student'}
        className='w-full rounded-3xl border border-hairline bg-canvas px-4 py-3 text-[13.5px] outline-none focus-visible:border-brand focus-visible:ring-4 focus-visible:ring-brand/12'
      />
      {kind === 'REPLY' && basis && (
        <p className='mt-1.5 px-2 text-[12px] text-ink-muted'>
          Suggested{basis.length > 0 && ` from ${basis.join(', ')}`}. Check it before you send it.
        </p>
      )}
      <div className='mt-2 flex flex-wrap justify-end gap-2'>
        {kind === 'REPLY' && (
          <Button
            variant='outline'
            className='mr-auto'
            disabled={Boolean(text.trim()) || suggest.isPending}
            title='Writes a reply from your documents. Nothing is sent until you send it.'
            onClick={() => suggest.mutate(undefined)}
          >
            <Sparkles /> {suggest.isPending ? 'Writing…' : 'Suggest a reply'}
          </Button>
        )}
        {kind === 'NOTE' ? (
          <Button disabled={empty} onClick={() => send.mutate(false)}>
            Add note
          </Button>
        ) : (
          <>
            <Button variant='plain' disabled={empty} onClick={() => send.mutate(false)}>
              Send and keep open
            </Button>
            <Button disabled={empty} onClick={() => send.mutate(true)}>
              <Send /> Send and resolve
            </Button>
          </>
        )}
      </div>
    </div>
  )
}

const DetailDrawer = ({ id, onClose }: { id: number; onClose: () => void }) => {
  const canEdit = useCan('ESCALATIONS', 'EDIT')
  const { data: colleges = [] } = useColleges()
  const [tab, setTab] = useState<'thread' | 'chat'>('thread')
  const [passing, setPassing] = useState(false)
  const canTeach = useCan('DOCUMENTS', 'EDIT')
  const [teaching, setTeaching] = useState<string | null>(null)
  const { data: item, error } = useQuery({
    queryKey: ['escalation', id],
    queryFn: () => get<EscalationDetail>(`/escalations/${id}`),
    refetchInterval: 15_000
  })
  const { data: people = [] } = useQuery({
    queryKey: ['assignees', id, item?.college_id],
    queryFn: () => get<PersonOption[]>(`/escalations/${id}/assignees`),
    enabled: canEdit && Boolean(item)
  })
  const update = useAction(
    (body: Record<string, unknown>) => api.patch(`/escalations/${id}`, body),
    { done: 'Updated' }
  )
  if (!item) {
    return (
      <Drawer title='Question' onClose={onClose}>
        {error ? (
          <ErrorState message={errorText(error)} />
        ) : (
          <LoadingSkeleton rows={4} columns={2} />
        )}
      </Drawer>
    )
  }
  const open = item.status !== 'resolved'
  const options = people.map((p) => ({
    value: String(p.id),
    label: p.college_name ? `${p.name}, ${p.college_name}` : p.name
  }))
  // A platform admin holding it is not offered as a choice, but is shown.
  if (item.assigned_to_id && !options.some((o) => o.value === String(item.assigned_to_id))) {
    options.push({ value: String(item.assigned_to_id), label: item.assigned_to_name ?? 'Assigned' })
  }

  return (
    <Drawer
      title={`Question #${item.id}`}
      description={
        <>
          {item.sender} · {item.college_name ?? 'Not routed yet'} · <Due item={item} />
        </>
      }
      onClose={onClose}
      footer={canEdit && open && <Composer item={item} />}
    >
      <div className='mb-5 flex flex-wrap items-center gap-2'>
        <StatusBadge {...STATUS[item.status]} />
        <StatusBadge tone={PRIORITY_TONE[item.priority]} label={PRIORITY[item.priority]} />
        {item.level > 1 && <StatusBadge tone='neutral' label={`Level ${item.level}`} />}
        {canEdit && (
          <span className='ml-auto flex gap-2'>
            {item.status === 'pending' && item.channel === 'whatsapp' && (
              <Button
                size='sm'
                variant='outline'
                title='The assistant stops answering this student until the question is resolved'
                onClick={() => update.mutate({ status: 'in_progress' })}
              >
                Take over chat
              </Button>
            )}
            {open ? (
              <>
                <Button size='sm' variant='plain' onClick={() => setPassing(true)}>
                  <ArrowUpFromLine /> Pass up
                </Button>
                <Button
                  size='sm'
                  variant='plain'
                  onClick={() => update.mutate({ status: 'resolved' })}
                >
                  Resolve
                </Button>
              </>
            ) : (
              <Button
                size='sm'
                variant='plain'
                onClick={() => update.mutate({ status: 'pending' })}
              >
                Reopen
              </Button>
            )}
          </span>
        )}
      </div>
      {item.reason && <p className='mb-4 text-[13px] text-ink-muted'>Why: {item.reason}</p>}
      {canEdit && open && (
        <div className='mb-6 grid gap-3 rounded-3xl bg-rail p-4 sm:grid-cols-2'>
          <SelectDropdown
            label='Assigned to'
            labelPosition='top'
            fullWidth
            placeholder='Nobody'
            value={String(item.assigned_to_id ?? '')}
            onChange={(v) => update.mutate({ assigned_to_id: v ? Number(v) : null })}
            options={options}
          />
          <SelectDropdown
            label='Priority'
            labelPosition='top'
            fullWidth
            value={item.priority}
            onChange={(priority) => update.mutate({ priority })}
            options={priorityOptions}
          />
          {colleges.length > 1 && (
            <SelectDropdown
              label='College'
              labelPosition='top'
              fullWidth
              searchable
              containerClassName='sm:col-span-2'
              value={String(item.college_id ?? '')}
              onChange={(v) => update.mutate({ college_id: Number(v) })}
              options={collegeOptions(colleges)}
            />
          )}
        </div>
      )}
      <Segmented
        ariaLabel='View'
        value={tab}
        onChange={setTab}
        className='mb-4 h-8 shadow-none'
        options={[
          { value: 'thread', label: 'Question and replies' },
          { value: 'chat', label: 'Full chat', count: item.transcript.length }
        ]}
      />
      {tab === 'thread' ? (
        <ol className='space-y-3'>
          {!item.thread.some((m) => m.kind === 'STUDENT') && (
            <li className='w-fit max-w-[88%] rounded-[22px] rounded-bl-md bg-hover px-4 py-2.5 text-[13.5px] whitespace-pre-wrap'>
              {item.query_text}
            </li>
          )}
          {item.thread.map((m) => (
            <Entry
              key={m.id}
              m={m}
              whatsapp={item.channel === 'whatsapp'}
              onTeach={canTeach ? () => setTeaching(m.body) : undefined}
            />
          ))}
        </ol>
      ) : item.transcript.length ? (
        <ChatLog turns={item.transcript} />
      ) : (
        <p className='text-[13px] text-ink-muted'>No chat was saved for this question.</p>
      )}
      {teaching !== null && (
        <AnswerDrawer
          question={item.query_text.slice(0, 500)}
          answer={teaching}
          collegeId={item.college_id}
          onClose={() => setTeaching(null)}
        />
      )}
      {passing && <PassUpDialog id={id} onClose={() => setPassing(false)} />}
    </Drawer>
  )
}

type View = 'open' | 'mine' | 'overdue' | EscalationStatus

const EscalationsPage = () => {
  const college_id = useSelectedCollege()
  const me = useAuthStore((s) => s.user)
  const navigate = useNavigate()
  const { id } = useSearch({ strict: false }) as { id?: number }
  const open = (next?: number) =>
    void navigate({ to: '/escalations', search: (next ? { id: next } : {}) as never })
  const [view, setView] = useState<View | 'all'>('all')
  const [priority, setPriority] = useState('')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [size, setSize] = useState(20)
  const filters = { priority, search: useDebounce(search), college_id }
  const narrowed = {
    ...filters,
    status: view in STATUS ? view : undefined,
    mine: view === 'mine' || undefined,
    overdue: view === 'overdue' || undefined
  }
  const filterKey = JSON.stringify(narrowed)
  const [lastKey, setLastKey] = useState(filterKey)
  if (lastKey !== filterKey) {
    setLastKey(filterKey)
    setPage(1)
  }
  const { data, error, isLoading, refetch } = useQuery({
    queryKey: ['escalations', narrowed, page, size],
    queryFn: () => get<EscalationPage>('/escalations', { ...narrowed, page, size }),
    placeholderData: keepPreviousData,
    refetchInterval: 20_000
  })
  const counts = data?.status_counts ?? {}
  // "Mine" narrows the counts too, so they are only shown on the other views.
  const count = (n?: number) => (view === 'mine' ? undefined : (n ?? 0))

  return (
    <div className='animate-rise'>
      <PageHeader
        title='Escalations'
        actions={
          <a
            href={fileUrl('/escalations/export', narrowed)}
            className={buttonVariants({ variant: 'outline' })}
          >
            <Download /> Export
          </a>
        }
      />
      <SectionBar>
        <Segmented<View | 'all'>
          ariaLabel='Show'
          value={view}
          onChange={setView}
          options={[
            { value: 'all', label: 'All' },
            { value: 'pending', label: 'Waiting', count: count(counts.pending) },
            { value: 'in_progress', label: 'With staff', count: count(counts.in_progress) },
            { value: 'overdue', label: 'Overdue', count: count(data?.overdue) },
            { value: 'resolved', label: 'Resolved', count: count(counts.resolved) },
            ...(me?.role === 'AUDITOR' ? [] : [{ value: 'mine' as const, label: 'Mine' }])
          ]}
        />
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder='Search questions'
          containerClassName='max-w-60'
        />
        <SelectDropdown
          value={priority}
          onChange={setPriority}
          placeholder='Any priority'
          options={priorityOptions}
        />
      </SectionBar>
      {error && !data ? (
        <ErrorState message={errorText(error)} onRetry={() => void refetch()} />
      ) : (
        <>
          <DataTable
            data={data?.items ?? []}
            isLoading={isLoading}
            keyExtractor={(e) => String(e.id)}
            onRowClick={(e) => open(e.id)}
            empty={
              <EmptyState
                title='No questions here'
                message='Questions the assistant cannot answer, or that need a person, arrive here.'
              />
            }
            columns={[
              {
                header: 'Question',
                className: 'max-w-[420px]',
                cell: (e) => (
                  <button type='button' className='block max-w-full cursor-pointer text-left'>
                    <span className='block truncate text-[13.5px] font-medium'>{e.query_text}</span>
                    <span className='flex items-center gap-1.5 text-[12px] text-ink-muted'>
                      {e.channel === 'whatsapp' ? (
                        <Smartphone className='h-3 w-3' />
                      ) : (
                        <Globe className='h-3 w-3' />
                      )}
                      {e.sender}, {relative(e.created_at)}
                    </span>
                  </button>
                )
              },
              {
                header: 'College',
                className: 'max-w-[200px] truncate',
                cell: (e) =>
                  e.college_name ?? <span className='text-ink-muted'>Not routed yet</span>
              },
              { header: 'Status', cell: (e) => <StatusBadge {...STATUS[e.status]} /> },
              {
                header: 'Priority',
                cell: (e) => (
                  <StatusBadge tone={PRIORITY_TONE[e.priority]} label={PRIORITY[e.priority]} />
                )
              },
              {
                header: 'Assigned to',
                cell: (e) => e.assigned_to_name ?? <span className='text-ink-muted'>Nobody</span>
              },
              {
                header: 'Reply',
                cell: (e) => (
                  <span className='text-ink-muted'>
                    <Due item={e} />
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
      {id && <DetailDrawer key={id} id={id} onClose={() => open()} />}
    </div>
  )
}

export default EscalationsPage
