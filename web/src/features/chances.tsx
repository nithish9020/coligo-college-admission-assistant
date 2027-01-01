import { useRef, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { CircleAlert, CircleCheck, Info, Upload } from 'lucide-react'
import { DataTable, type ColumnDef } from '@/components/common/DataTable'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorState } from '@/components/common/ErrorState'
import { TextArea } from '@/components/common/Field'
import { LoadingSkeleton } from '@/components/common/LoadingSkeleton'
import { Panel } from '@/components/common/Panel'
import { SelectDropdown } from '@/components/common/SelectDropdown'
import { StatusBadge, type StatusTone } from '@/components/common/StatusBadge'
import { Button } from '@/components/ui/button'
import { api, errorText, get } from '@/lib/api'
import { branchName } from './cutoff-trends'

type Mark = { cutoff: string; community: string }

export type Chance = {
  college_code: string
  college_name: string
  branch_code: string
  branch_name: string
  closing: number | null
  year: number | null
  label: string
  low: number | null
  high: number | null
}

export const TONES: Record<string, StatusTone> = {
  'Very likely': 'pass',
  Likely: 'info',
  Uncertain: 'warn',
  Unlikely: 'fail',
  'Very unlikely': 'fail'
}

const percent = (share: number) => `${Math.round(share * 100)}%`

/** Where the chance lies between 0 and 100%, from the lower to the higher year. */
export const Range = ({ low, high }: { low: number | null; high: number | null }) => {
  if (low === null || high === null) return <span className='text-ink-muted'>Too little data</span>
  const [from, to] = [percent(low), percent(high)]
  return (
    <div className='flex items-center gap-3'>
      <div className='relative h-2 w-28 shrink-0 rounded-full bg-hover' aria-hidden>
        <span
          className='absolute h-2 min-w-2 rounded-full bg-brand'
          style={{ left: `${Math.min(low * 100, 93)}%`, width: percent(high - low) }}
        />
      </div>
      <span className='whitespace-nowrap tabular-nums'>
        {from === to ? from : `${from} to ${to}`}
      </span>
    </div>
  )
}

const chanceColumns = <T extends Chance>(): ColumnDef<T>[] => [
  {
    header: 'Closed at',
    align: 'right',
    cell: (r) =>
      r.closing === null ? (
        <span className='text-ink-muted'>No mark</span>
      ) : (
        <span className='whitespace-nowrap'>
          {r.closing} <span className='text-ink-muted'>in {r.year}</span>
        </span>
      )
  },
  {
    header: 'Chance',
    cell: (r) => <StatusBadge label={r.label} tone={TONES[r.label] ?? 'neutral'} />
  },
  { header: 'Range', cell: (r) => <Range low={r.low} high={r.high} /> }
]

export const seatColumns = <T extends Chance>(): ColumnDef<T>[] => [
  {
    header: 'College',
    className: 'max-w-[320px] whitespace-normal font-medium',
    cell: (r) => (
      <>
        {r.college_name} <span className='font-normal text-ink-muted'>{r.college_code}</span>
      </>
    )
  },
  {
    header: 'Branch',
    className: 'max-w-[260px] whitespace-normal',
    cell: (r) => (
      <>
        {branchName(r.branch_name)} <span className='text-ink-muted'>{r.branch_code}</span>
      </>
    )
  },
  ...chanceColumns<T>()
]

const Note = () => (
  <p className='mt-4 text-[12.5px] text-ink-muted'>
    An estimate for the next counselling, from how closing marks moved between the official 2023,
    2024 and 2025 lists. Most marks went up in both years. It is not a guarantee.
  </p>
)

export const ChanceMeter = ({ cutoff, community }: Mark) => {
  const [college, setCollege] = useState('')
  const { data: colleges = [] } = useQuery({
    queryKey: ['cutoff-colleges'],
    queryFn: () => get<Array<{ code: string; name: string }>>('/tools/colleges'),
    staleTime: Infinity
  })
  const { data, error, isLoading } = useQuery({
    queryKey: ['chance', college, cutoff, community],
    queryFn: () => get<Chance[]>('/tools/chance', { college_code: college, cutoff, community }),
    enabled: Boolean(college && cutoff)
  })
  return (
    <>
      <SelectDropdown
        label='College'
        labelPosition='top'
        containerClassName='mb-5'
        fullWidth
        searchable
        placeholder='Choose a college'
        value={college}
        onChange={setCollege}
        options={colleges.map((c) => ({ value: c.code, label: `${c.name} (${c.code})` }))}
      />
      {!college || !cutoff ? (
        <EmptyState
          title='Enter a cutoff and choose a college'
          message='See how likely the mark is to get each branch there.'
        />
      ) : error ? (
        <ErrorState message={errorText(error)} />
      ) : isLoading || !data ? (
        <LoadingSkeleton rows={6} columns={4} />
      ) : (
        <>
          <DataTable
            data={data}
            keyExtractor={(r) => r.branch_code}
            empty={<EmptyState title='No marks for this college' message='' />}
            columns={[
              {
                header: 'Branch',
                className: 'whitespace-normal font-medium',
                cell: (r) => branchName(r.branch_name)
              },
              ...chanceColumns<Chance>()
            ]}
          />
          <Note />
        </>
      )}
    </>
  )
}

type Review = {
  choices: Array<Chance & { position: number }>
  unread: Array<{ line: string; problem: string }>
  findings: Array<{ level: 'problem' | 'advice' | 'good'; title: string; detail: string }>
  suggestions: Chance[]
}

const ICONS = {
  problem: <CircleAlert className='mt-0.5 h-4 w-4 shrink-0 text-fail' aria-label='Problem' />,
  advice: <Info className='mt-0.5 h-4 w-4 shrink-0 text-brand' aria-label='Advice' />,
  good: <CircleCheck className='mt-0.5 h-4 w-4 shrink-0 text-pass' aria-label='Good' />
}

const ReviewResult = ({ data }: { data: Review }) => (
  <div className='mt-6 space-y-6'>
    <Panel title='What we found'>
      <ul className='space-y-3.5'>
        {data.findings.map((f) => (
          <li key={f.title} className='flex gap-3 text-[13.5px]'>
            {ICONS[f.level]}
            <div>
              <p className='font-semibold'>{f.title}</p>
              <p className='text-ink-muted'>{f.detail}</p>
            </div>
          </li>
        ))}
      </ul>
      {data.unread.length > 0 && (
        <ul className='mt-4 space-y-1.5 rounded-2xl bg-subtle px-4 py-3 text-[13px]'>
          {data.unread.map((u, i) => (
            <li key={i}>
              {u.line} <span className='text-ink-muted'>{u.problem}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
    {data.suggestions.length > 0 && (
      <section>
        <h2 className='t-title mb-2'>Safe seats to consider</h2>
        <DataTable
          data={data.suggestions}
          keyExtractor={(r) => r.college_code + r.branch_code}
          columns={seatColumns<Chance>()}
        />
      </section>
    )}
    {data.choices.length > 0 && (
      <section>
        <h2 className='t-title mb-2'>The list</h2>
        <DataTable
          data={data.choices}
          keyExtractor={(r) => String(r.position)}
          columns={[
            { header: 'Choice', cell: (r) => r.position },
            ...seatColumns<Review['choices'][number]>()
          ]}
        />
        <Note />
      </section>
    )}
  </div>
)

export const ListReview = ({ cutoff, community }: Mark) => {
  const [text, setText] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const read = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData()
      form.append('file', file)
      return (await api.post<{ text: string }>('/tools/read-list', form)).data.text
    },
    onSuccess: setText
  })
  const review = useMutation({
    mutationFn: async (body: { choices: string; cutoff: number; community: string }) =>
      (await api.post<Review>('/tools/review', body)).data
  })
  // A result belongs to the list, mark and community it was made from.
  const made = review.variables
  const current =
    made?.choices === text && made.cutoff === Number(cutoff) && made.community === community
  const error = read.error ?? review.error
  return (
    <>
      <div className='surface px-6 py-5'>
        <TextArea
          label='Choice list, in order'
          hint='One choice on each line, with the college and the branch. Codes or names both work.'
          rows={8}
          maxLength={20000}
          placeholder={'2718 CS\n2711 IT\nKumaraguru ECE'}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <div className='mt-4 flex flex-wrap items-center gap-3'>
          <Button
            disabled={!cutoff || text.trim().length < 2 || review.isPending}
            onClick={() => review.mutate({ choices: text, cutoff: Number(cutoff), community })}
          >
            {review.isPending ? 'Checking' : 'Check the list'}
          </Button>
          <Button
            variant='outline'
            disabled={read.isPending}
            onClick={() => input.current?.click()}
          >
            <Upload /> {read.isPending ? 'Reading' : 'Read from a file'}
          </Button>
          <input
            ref={input}
            type='file'
            hidden
            accept='.pdf,.docx,.txt,.csv'
            aria-label='Choose a choice list file'
            onChange={(e) => {
              const file = e.target.files?.[0]
              if (file) read.mutate(file)
              e.target.value = ''
            }}
          />
          {!cutoff && (
            <span className='text-[12.5px] text-ink-muted'>Enter a cutoff from 77.5 to 200.</span>
          )}
        </div>
      </div>
      {error && (
        <div className='mt-5'>
          <ErrorState message={errorText(error)} />
        </div>
      )}
      {review.data && current && <ReviewResult data={review.data} />}
    </>
  )
}
