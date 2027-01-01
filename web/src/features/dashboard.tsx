import { useState } from 'react'
import { Link } from '@tanstack/react-router'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ArrowDownRight, ArrowUpRight, Clock, Printer, TriangleAlert } from 'lucide-react'
import {
  AreaChart,
  BarList,
  ChartPanel,
  DataGrid,
  Heatmap,
  Legend,
  type Series
} from '@/components/charts'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorState } from '@/components/common/ErrorState'
import { LoadingSkeleton } from '@/components/common/LoadingSkeleton'
import { Panel } from '@/components/common/Panel'
import { Segmented } from '@/components/common/Segmented'
import { PageHeader } from '@/components/layout/PageHeader'
import { Button, buttonVariants } from '@/components/ui/button'
import { useCan } from '@/lib/access'
import { errorText, get } from '@/lib/api'
import { CATEGORIES, CATEGORY, hours, number, relative } from '@/lib/format'
import { useSelectedCollege } from '@/lib/hooks'
import type { Dashboard, Escalation, Rate } from '@/lib/types'
import { cn } from '@/lib/utils'

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const clock = (hour: number) => `${hour % 12 || 12} ${hour < 12 ? 'am' : 'pm'}`
const people = (n: number, one: string, many = `${one}s`) => `${number(n)} ${n === 1 ? one : many}`

const Tile = ({
  label,
  value,
  hint,
  tone
}: {
  label: string
  value: string
  hint: React.ReactNode
  tone?: 'warn'
}) => (
  <div className='surface px-5 py-4'>
    <p className='t-label'>{label}</p>
    <p
      className={cn(
        'mt-1 truncate text-[28px] leading-9 font-semibold tracking-tight',
        tone === 'warn' ? 'text-fail' : 'text-ink'
      )}
    >
      {value}
    </p>
    <p className='mt-0.5 text-[12px] text-ink-muted'>{hint}</p>
  </div>
)

const Change = ({ now, before, days }: { now: number; before: number; days: number }) => {
  if (before === 0) return <>None in the {days} days before</>
  const percent = Math.round(((now - before) / before) * 100)
  const Icon = percent < 0 ? ArrowDownRight : ArrowUpRight
  return (
    <span className='inline-flex items-center gap-1'>
      <Icon className='h-3.5 w-3.5' />
      {Math.abs(percent)}% {percent < 0 ? 'fewer' : 'more'} than the {days} days before
    </span>
  )
}

export const AttentionRow = ({ item }: { item: Escalation }) => (
  <li className='flex items-center gap-3 py-3'>
    <div className='min-w-0 flex-1'>
      <p className='truncate text-[13.5px] font-medium'>{item.query_text}</p>
      <p className='truncate text-[12px] text-ink-muted'>
        {item.college_name ?? 'Not routed yet'} · {item.assigned_to_name ?? 'Nobody assigned'}
      </p>
    </div>
    {item.due_at && !item.first_reply_at && (
      <span
        className={cn(
          'flex shrink-0 items-center gap-1 text-[12px]',
          item.overdue ? 'font-semibold text-fail' : 'text-ink-muted'
        )}
      >
        {item.overdue ? (
          <TriangleAlert className='h-3.5 w-3.5' />
        ) : (
          <Clock className='h-3.5 w-3.5' />
        )}
        {item.overdue ? 'Was due' : 'Due'} {relative(item.due_at)}
      </span>
    )}
    <Link
      to='/escalations'
      search={{ id: item.id } as never}
      className={buttonVariants({ variant: 'outline', size: 'sm' })}
    >
      Open
    </Link>
  </li>
)

const rateItems = (rates: Rate[]) =>
  rates.map((r) => {
    const percent = Math.round((r.on_time / r.total) * 100)
    return {
      key: r.name,
      label: r.name,
      count: percent,
      text: `${percent}%, ${r.on_time} of ${r.total}`
    }
  })

const Body = ({ data, canReply }: { data: Dashboard; canReply: boolean }) => {
  const { kpis, daily } = data
  const day = (iso: string, weekday = false) =>
    new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', {
      day: 'numeric',
      month: 'short',
      ...(weekday && { weekday: 'short' })
    })
  const series: Series[] = [
    {
      key: 'q',
      label: 'Questions',
      color: 'var(--c-series-1)',
      values: daily.map((d) => d.questions)
    },
    {
      key: 'e',
      label: 'Escalations',
      color: 'var(--c-series-2)',
      values: daily.map((d) => d.escalations)
    },
    {
      key: 'r',
      label: 'Resolved',
      color: 'var(--c-series-3)',
      values: daily.map((d) => d.resolved)
    }
  ]
  const heat = new Map(data.heatmap.map((c) => [`${c.weekday}-${c.hour}`, c.count]))
  const at = (w: number, h: number) => heat.get(`${w}-${h}`) ?? 0
  const wanted = (r: number, c: number) => data.demand[r].counts[data.demand_branches[c]] ?? 0
  const canFill = useCan('DOCUMENTS')
  const covered = (r: number, c: number) => data.coverage[r].counts[CATEGORIES[c]] ?? 0

  return (
    <div className='space-y-5'>
      <div className='grid grid-cols-2 gap-4 lg:grid-cols-3 2xl:grid-cols-6'>
        <Tile
          label='Student questions'
          value={number(kpis.questions)}
          hint={<Change now={kpis.questions} before={kpis.questions_before} days={data.days} />}
        />
        <Tile
          label='Students'
          value={number(kpis.students)}
          hint={`Asked in the last ${data.days} days`}
        />
        <Tile
          label='Documents'
          value={number(kpis.documents)}
          hint={
            kpis.documents_failed > 0
              ? `${people(kpis.documents_failed, 'document')} failed`
              : `${people(kpis.passages, 'passage')} in search`
          }
        />
        <Tile
          label='Open escalations'
          value={number(kpis.open_escalations)}
          tone={kpis.overdue_escalations > 0 ? 'warn' : undefined}
          hint={
            kpis.overdue_escalations > 0 ? `${kpis.overdue_escalations} overdue` : 'None overdue'
          }
        />
        <Tile
          label='Resolved'
          value={kpis.resolution_rate === null ? '—' : `${Math.round(kpis.resolution_rate * 100)}%`}
          hint={
            kpis.resolution_rate === null
              ? 'No escalations in this period'
              : `${people(kpis.resolved, 'escalation')} in this period`
          }
        />
        <Tile
          label='First reply'
          value={hours(kpis.avg_first_reply_hours)}
          hint={
            kpis.avg_resolution_hours === null
              ? 'Average wait for a person'
              : `${hours(kpis.avg_resolution_hours)} to resolve, on average`
          }
        />
      </div>

      <div className='grid gap-5 xl:grid-cols-[minmax(0,1.8fr)_minmax(0,1fr)]'>
        <ChartPanel
          title='Questions and escalations by day'
          legend={<Legend series={series} />}
          chart={
            <AreaChart
              labels={daily.map((d) => day(d.day))}
              longLabels={daily.map((d) => day(d.day, true))}
              series={series}
            />
          }
          table={
            <DataGrid
              head={['Day', ...series.map((s) => s.label)]}
              rows={[...daily]
                .reverse()
                .map((d) => [day(d.day, true), d.questions, d.escalations, d.resolved])}
            />
          }
        />
        <Panel title='What students ask about' hint='Sorted by the words in each question'>
          <BarList
            empty='No questions in this period.'
            items={data.topics.map((t) => ({ ...t, label: t.key }))}
          />
        </Panel>
      </div>

      <ChartPanel
        title='When students ask'
        hint='Questions by weekday and hour, India time'
        chart={
          <Heatmap
            rows={WEEKDAYS}
            columns={Array.from({ length: 24 }, (_, h) => (h % 3 === 0 ? clock(h) : ''))}
            value={at}
            describe={(w, h, n) => `${WEEKDAYS[w]} ${clock(h)}: ${people(n, 'question')}`}
          />
        }
        table={
          <DataGrid
            head={['Hour', ...WEEKDAYS]}
            rows={Array.from({ length: 24 }, (_, h) => [
              clock(h),
              ...WEEKDAYS.map((_, w) => at(w, h))
            ])}
          />
        }
      />

      <div className='grid gap-5 xl:grid-cols-[minmax(0,1.8fr)_minmax(0,1fr)]'>
        <ChartPanel
          title='Most wanted branches'
          hint='Questions that name a college and a branch'
          chart={
            data.demand.length === 0 ? (
              <p className='text-[13px] text-ink-muted'>
                No question named both a college and a branch in this period.
              </p>
            ) : (
              <Heatmap
                showValues
                rowWidth='minmax(7rem, 11rem)'
                rows={data.demand.map((d) => d.college)}
                columns={data.demand_branches}
                value={wanted}
                describe={(r, c, n) =>
                  `${data.demand[r].college}, ${data.demand_branches[c]}: ${people(n, 'question')}`
                }
              />
            )
          }
          table={
            <DataGrid
              head={['College', ...data.demand_branches]}
              rows={data.demand.map((d, r) => [
                d.college,
                ...data.demand_branches.map((_, c) => wanted(r, c))
              ])}
            />
          }
        />
        <Panel
          title='Questions without an answer'
          hint='Open knowledge gaps by topic'
          action={
            canFill && (
              <Link to='/gaps' className={buttonVariants({ variant: 'outline', size: 'sm' })}>
                Fill the gaps
              </Link>
            )
          }
        >
          <BarList
            empty='Every question had an answer in this period.'
            items={data.unanswered.map((t) => ({ ...t, label: t.key }))}
          />
        </Panel>
      </div>

      {data.coverage.length > 0 && (
        <ChartPanel
          title='Document coverage'
          hint='Searchable documents per college. Empty cells are topics the assistant cannot answer from your documents.'
          chart={
            <Heatmap
              showValues
              rowWidth='minmax(7rem, 12rem)'
              rows={data.coverage.map((c) => c.college_name)}
              columns={CATEGORIES.map((c) => CATEGORY[c])}
              value={covered}
              describe={(r, c, n) =>
                `${data.coverage[r].college_name}, ${CATEGORY[CATEGORIES[c]]}: ${people(n, 'document')}`
              }
            />
          }
          table={
            <DataGrid
              head={['College', ...CATEGORIES.map((c) => CATEGORY[c])]}
              rows={data.coverage.map((row, r) => [
                row.college_name,
                ...CATEGORIES.map((_, c) => covered(r, c))
              ])}
            />
          }
        />
      )}

      <div
        className={cn(
          'grid gap-5',
          canReply && 'xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)_minmax(0,1fr)]'
        )}
      >
        {canReply && (
          <Panel title='Needs an answer first'>
            {data.attention.length === 0 ? (
              <p className='text-[13px] text-ink-muted'>Every question has been answered.</p>
            ) : (
              <ul className='divide-y divide-hairline-soft'>
                {data.attention.map((item) => (
                  <AttentionRow key={item.id} item={item} />
                ))}
              </ul>
            )}
          </Panel>
        )}
        <Panel title='Open escalations by college'>
          <BarList
            empty='No open escalations.'
            items={data.escalations_by_college
              .map((c) => ({
                key: String(c.college_id),
                label: c.college_name,
                count: c.pending + c.in_progress
              }))
              .filter((c) => c.count > 0)}
          />
        </Panel>
        {canReply && (
          <Panel title='Who is working on them'>
            {data.workload.length === 0 ? (
              <p className='text-[13px] text-ink-muted'>No open escalations.</p>
            ) : (
              <ul className='space-y-2.5'>
                {data.workload.map((p) => (
                  <li key={p.name} className='flex items-center justify-between gap-3 text-[13px]'>
                    <span className='truncate'>{p.name}</span>
                    <span className='shrink-0 text-ink-muted'>
                      {p.open} open
                      {p.overdue > 0 && (
                        <strong className='ml-2 font-semibold text-fail'>
                          {p.overdue} overdue
                        </strong>
                      )}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        )}
      </div>

      <div className='grid gap-5 md:grid-cols-2 xl:grid-cols-4'>
        <Panel title='Did the answer help?'>
          <p className='text-[28px] leading-9 font-semibold tracking-tight'>
            {data.answers_rated === 0
              ? '—'
              : `${Math.round((data.answers_helpful / data.answers_rated) * 100)}%`}
          </p>
          <p className='mt-1 text-[12.5px] text-ink-muted'>
            {data.answers_rated === 0
              ? 'No student has rated an answer in this period.'
              : `${number(data.answers_helpful)} of ${people(data.answers_rated, 'rated answer')} helped`}
          </p>
        </Panel>
        <Panel title='Where students ask'>
          <BarList
            empty='No questions in this period.'
            items={data.channels.map((c) => ({ ...c, label: c.key }))}
          />
        </Panel>
        <Panel title='Language' hint='Judged by the words used'>
          <BarList
            empty='No questions in this period.'
            items={data.languages.map((c) => ({ ...c, label: c.key }))}
          />
        </Panel>
        <Panel
          title='Most used documents'
          hint={`Since upload. ${people(data.unused_documents, 'public document')} never used.`}
        >
          <BarList
            empty='No document has been used in a student answer yet.'
            items={data.top_documents.map((d, i) => ({ ...d, key: `${i}`, label: d.key }))}
          />
        </Panel>
      </div>

      <div className={cn('grid gap-5', canReply ? 'xl:grid-cols-3' : 'xl:grid-cols-2')}>
        <Panel title='How long open questions have waited'>
          <BarList empty='' items={data.ageing.map((a) => ({ ...a, label: a.key }))} />
        </Panel>
        <Panel
          title='Answered on time, by college'
          hint='Share of questions answered by the due time'
        >
          <BarList
            max={100}
            empty='No question was due in this period.'
            items={rateItems(data.on_time_by_college)}
          />
        </Panel>
        {canReply && (
          <Panel title='Answered on time, by person' hint='Counted for whoever holds the question'>
            <BarList
              max={100}
              empty='No assigned question was due in this period.'
              items={rateItems(data.on_time_by_person)}
            />
          </Panel>
        )}
      </div>
    </div>
  )
}

const DashboardPage = () => {
  const [days, setDays] = useState(30)
  const college_id = useSelectedCollege()
  const canReply = useCan('ESCALATIONS')
  const { data, error, isFetching, refetch } = useQuery({
    queryKey: ['dashboard', days, college_id],
    queryFn: () => get<Dashboard>('/dashboard', { days, college_id }),
    placeholderData: keepPreviousData,
    refetchInterval: 60_000
  })
  const isEmpty = data && data.kpis.documents === 0 && data.kpis.questions === 0
  return (
    <div className='animate-rise'>
      <PageHeader
        title='Dashboard'
        actions={
          <>
            <Button variant='outline' className='print:hidden' onClick={() => window.print()}>
              <Printer /> Print or save PDF
            </Button>
            <Segmented
              ariaLabel='Period'
              value={days}
              onChange={setDays}
              options={[7, 30, 90].map((value) => ({ value, label: `${value} days` }))}
            />
          </>
        }
      />
      {error && !data && (
        <ErrorState
          title='The dashboard did not load'
          message={errorText(error)}
          onRetry={() => void refetch()}
        />
      )}
      {!data && !error && <LoadingSkeleton rows={6} columns={5} />}
      {isEmpty && (
        <EmptyState
          className='mb-5'
          title='Nothing to show for this period yet'
          message='Upload a document to start. Student questions appear here as they come in.'
        />
      )}
      {data && (
        <div className={cn('transition-opacity', isFetching && 'opacity-70')}>
          <Body data={data} canReply={canReply} />
        </div>
      )}
    </div>
  )
}

export default DashboardPage
