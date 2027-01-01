import { useState, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import axios from 'axios'
import { Download } from 'lucide-react'
import { DataTable } from '@/components/common/DataTable'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorState } from '@/components/common/ErrorState'
import { Field } from '@/components/common/Field'
import { LoadingSkeleton } from '@/components/common/LoadingSkeleton'
import { Panel } from '@/components/common/Panel'
import { Segmented } from '@/components/common/Segmented'
import { SelectDropdown } from '@/components/common/SelectDropdown'
import { PageHeader } from '@/components/layout/PageHeader'
import { buttonVariants } from '@/components/ui/button'
import { errorText, get } from '@/lib/api'
import { number } from '@/lib/format'
import { useDebounce } from '@/lib/hooks'
import { ChanceMeter, ListReview, seatColumns, type Chance } from './chances'
import { CutoffTrends } from './cutoff-trends'

const COMMUNITIES = ['OC', 'BC', 'BCM', 'MBC', 'SC', 'SCA', 'ST'].map((v) => ({
  value: v,
  label: v
}))

type Seat = {
  college_code: string
  college_name: string
  branch_name: string
  community: string
  cutoff_mark: number
}

const SeatTable = ({ rows, empty }: { rows: Seat[]; empty: string }) => (
  <DataTable
    data={rows}
    empty={<EmptyState title={empty} message='' />}
    columns={[
      { header: 'Code', cell: (r) => r.college_code },
      {
        header: 'College',
        className: 'max-w-[380px] whitespace-normal font-medium',
        cell: (r) => r.college_name
      },
      {
        header: 'Branch',
        className: 'max-w-[300px] whitespace-normal',
        cell: (r) => r.branch_name
      },
      { header: 'Cutoff', align: 'right', cell: (r) => r.cutoff_mark }
    ]}
  />
)

const Result = ({
  query,
  children
}: {
  query: { error: unknown; isLoading: boolean }
  children: ReactNode
}) =>
  query.error ? (
    <ErrorState message={errorText(query.error)} />
  ) : query.isLoading ? (
    <LoadingSkeleton rows={4} columns={4} />
  ) : (
    children
  )

const MarkInputs = ({
  cutoff,
  setCutoff,
  community,
  setCommunity,
  children
}: {
  cutoff: string
  setCutoff: (v: string) => void
  community: string
  setCommunity: (v: string) => void
  children?: ReactNode
}) => (
  <div className='surface relative z-20 mb-5 flex flex-wrap items-end gap-4 px-6 py-5'>
    <Field
      label='Cutoff, out of 200'
      type='number'
      min={77.5}
      max={200}
      step={0.5}
      value={cutoff}
      onChange={(e) => setCutoff(e.target.value)}
    />
    <SelectDropdown
      label='Community'
      labelPosition='top'
      containerClassName='w-36'
      className='h-10'
      value={community}
      onChange={setCommunity}
      options={COMMUNITIES}
    />
    {children}
  </div>
)

type Mark = { cutoff: string; community: string }
const valid = (cutoff: string) => Number(cutoff) >= 77.5 && Number(cutoff) <= 200
const AskForMark = () => <EmptyState title='Enter a cutoff' message='Any mark from 77.5 to 200.' />

const ChoiceList = ({ cutoff, community }: Mark) => {
  const query = useQuery({
    queryKey: ['choices', cutoff, community],
    queryFn: async () =>
      (
        await axios.get<Record<'ambitious' | 'target' | 'safe', Chance[]>>(
          '/cutoffs/recommendations',
          {
            params: { cutoff, community }
          }
        )
      ).data
  })
  return (
    <Result query={query}>
      {query.data && (
        <div className='space-y-6'>
          {(
            [
              ['ambitious', 'Ambitious', 'Uncertain or unlikely'],
              ['target', 'Target', 'Likely'],
              ['safe', 'Safe', 'Very likely, but never guaranteed']
            ] as const
          ).map(([key, title, hint]) => (
            <section key={key}>
              <h2 className='t-title mb-2'>
                {title} <span className='ml-1 font-normal text-ink-muted'>{hint}</span>
              </h2>
              <DataTable
                data={query.data[key]}
                keyExtractor={(r) => r.college_code + r.branch_code}
                empty={<EmptyState title='No seats in this range' message='' />}
                columns={seatColumns<Chance>()}
              />
            </section>
          ))}
        </div>
      )}
    </Result>
  )
}

type Rank = {
  round_number: number
  overall_rank_min: number
  overall_rank_max: number
  mark_high: number
  mark_low: number
}

const RankResult = ({ cutoff }: { cutoff: string }) => {
  const query = useQuery({
    queryKey: ['rank', cutoff],
    queryFn: () => get<Rank | null>('/tools/rank', { cutoff })
  })
  const r = query.data
  return (
    <Result query={query}>
      {r && (
        <div className='grid gap-4 md:grid-cols-3'>
          {[
            ['Counselling round', `Round ${r.round_number}`],
            [
              'General rank in this round',
              `${number(r.overall_rank_min)} to ${number(r.overall_rank_max)}`
            ],
            ['Marks in this round', `${r.mark_high} to ${r.mark_low}`]
          ].map(([label, value]) => (
            <div key={label} className='surface px-6 py-5'>
              <p className='t-label'>{label}</p>
              <p className='mt-1 text-[22px] font-semibold tracking-tight'>{value}</p>
            </div>
          ))}
          <p className='text-[13px] text-ink-muted md:col-span-3'>
            From the official TNEA 2026 schedule. The figures change every year.
          </p>
        </div>
      )}
    </Result>
  )
}

type Upward = { college_name: string; branch: string; targets: Chance[] }

const UpwardResult = ({
  cutoff,
  community,
  college,
  branch
}: Mark & { college: string; branch: string }) => {
  const query = useQuery({
    queryKey: ['upward', cutoff, community, college, branch],
    queryFn: () => get<Upward | null>('/tools/upward', { cutoff, community, college, branch })
  })
  return (
    <Result query={query}>
      <DataTable
        data={query.data?.targets ?? []}
        keyExtractor={(r) => r.branch_code}
        empty={
          <EmptyState
            title='No higher seat was found'
            message='Check the college name, or this seat is already among the highest there.'
          />
        }
        columns={seatColumns<Chance>()}
      />
      <p className='mt-4 text-[12.5px] text-ink-muted'>
        To hold a seat with Accept and Upward, the student must report to the TFC and pay. If not,
        the seat is lost.
      </p>
    </Result>
  )
}

const CutoffSearch = () => {
  const [form, setForm] = useState({ college: '', branch: '', community: 'BC' })
  const settled = useDebounce(form)
  const query = useQuery({
    queryKey: ['cutoffs', settled],
    queryFn: async () =>
      (
        await axios.get<Seat[]>('/cutoffs/search', {
          params: Object.fromEntries(
            Object.entries({ ...settled, limit: 100 }).filter(([, v]) => v)
          )
        })
      ).data
  })
  return (
    <>
      <div className='surface relative z-20 mb-5 flex flex-wrap items-end gap-4 px-6 py-5'>
        <Field
          label='College name or code'
          value={form.college}
          onChange={(e) => setForm({ ...form, college: e.target.value })}
        />
        <Field
          label='Branch'
          value={form.branch}
          onChange={(e) => setForm({ ...form, branch: e.target.value })}
        />
        <SelectDropdown
          label='Community'
          labelPosition='top'
          containerClassName='w-36'
          className='h-10'
          value={form.community}
          onChange={(community) => setForm({ ...form, community })}
          options={COMMUNITIES}
        />
      </div>
      <Result query={query}>
        <SeatTable rows={query.data ?? []} empty='No cutoffs match' />
      </Result>
    </>
  )
}

type Placement = {
  name: string
  highest_ctc: string
  average_ctc: string
  placement_rate: string
  top_recruiters: string[]
}

const Placements = () => {
  const query = useQuery({
    queryKey: ['placements'],
    queryFn: () => get<Placement[]>('/tools/placements')
  })
  return (
    <Result query={query}>
      <div className='grid gap-5 lg:grid-cols-2'>
        {query.data?.map((p) => (
          <Panel key={p.name} title={p.name}>
            <dl className='space-y-1.5 text-[13px]'>
              {[
                ['Highest', p.highest_ctc],
                ['Average', p.average_ctc],
                ['Placed', p.placement_rate]
              ].map(([label, value]) => (
                <div key={label} className='flex gap-4'>
                  <dt className='w-16 shrink-0 text-ink-muted'>{label}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
            <p className='mt-3 text-[12.5px] text-ink-muted'>{p.top_recruiters.join(', ')}</p>
          </Panel>
        ))}
      </div>
    </Result>
  )
}

const ToolsPage = () => {
  const [tab, setTab] = useState<
    'chance' | 'choices' | 'review' | 'rank' | 'upward' | 'cutoffs' | 'trends' | 'placements'
  >('chance')
  const [cutoff, setCutoff] = useState('')
  const [community, setCommunity] = useState('BC')
  const [college, setCollege] = useState('')
  const [branch, setBranch] = useState('')
  const settled = useDebounce({ cutoff, community, college, branch })
  const inputs = { cutoff, setCutoff, community, setCommunity }
  return (
    <div className='animate-rise'>
      <PageHeader title='Admission tools' />
      <Segmented
        ariaLabel='Tool'
        value={tab}
        onChange={setTab}
        className='mb-5'
        options={[
          { value: 'chance', label: 'Chance' },
          { value: 'choices', label: 'Choice list' },
          { value: 'review', label: 'Check a list' },
          { value: 'rank', label: 'Rank' },
          { value: 'upward', label: 'Upward movement' },
          { value: 'cutoffs', label: 'Past cutoffs' },
          { value: 'trends', label: 'Cutoff trends' },
          { value: 'placements', label: 'Placements' }
        ]}
      />
      {tab === 'chance' && (
        <>
          <MarkInputs {...inputs} />
          <ChanceMeter cutoff={valid(settled.cutoff) ? settled.cutoff : ''} community={community} />
        </>
      )}
      {tab === 'review' && (
        <>
          <MarkInputs {...inputs} />
          <ListReview cutoff={valid(cutoff) ? cutoff : ''} community={community} />
        </>
      )}
      {tab === 'choices' && (
        <>
          <MarkInputs {...inputs}>
            {valid(cutoff) && (
              <a
                href={`/api/tools/choice-sheet?cutoff=${cutoff}&community=${community}`}
                className={buttonVariants({ variant: 'outline', className: 'h-10' })}
              >
                <Download /> Download PDF
              </a>
            )}
          </MarkInputs>
          {valid(settled.cutoff) ? <ChoiceList {...settled} /> : <AskForMark />}
        </>
      )}
      {tab === 'rank' && (
        <>
          <MarkInputs {...inputs} />
          {valid(settled.cutoff) ? <RankResult cutoff={settled.cutoff} /> : <AskForMark />}
        </>
      )}
      {tab === 'upward' && (
        <>
          <MarkInputs {...inputs}>
            <Field
              label='College allotted'
              value={college}
              onChange={(e) => setCollege(e.target.value)}
            />
            <Field
              label='Branch allotted'
              value={branch}
              onChange={(e) => setBranch(e.target.value)}
            />
          </MarkInputs>
          {valid(settled.cutoff) && settled.college.length > 1 && settled.branch.length > 1 ? (
            <UpwardResult {...settled} />
          ) : (
            <EmptyState
              title='Enter the mark and the seat'
              message='See which better seats at the same college could open up in a later round.'
            />
          )}
        </>
      )}
      {tab === 'cutoffs' && <CutoffSearch />}
      {tab === 'trends' && <CutoffTrends />}
      {tab === 'placements' && <Placements />}
    </div>
  )
}

export default ToolsPage
