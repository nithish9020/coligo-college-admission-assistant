import { useState, type ReactNode } from 'react'
import { ChevronLeft, ChevronRight, FileText } from 'lucide-react'
import { Legend, TrendChart } from '@/components/charts'
import { StatusBadge, type StatusTone } from '@/components/common/StatusBadge'
import { Button, buttonVariants } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { Range, TONES, type Chance } from './chances'
import { branchName } from './cutoff-trends'

/* What the assistant draws below an answer. Each card is made by a tool on the
   server (see add_card), with the same numbers that the answer may use. */

type Fact = { topic: string; text: string; source: string }
type Seats = {
  cutoff: number
  community: string
  rows: Array<Chance & { tier?: 'ambitious' | 'target' | 'safe' }>
}
type Compare = {
  community: string
  cutoff: number | null
  years: number[]
  colleges: Array<{
    code: string | null
    name: string
    branches: number
    accreditation: string | null
    facts: Fact[]
  }>
  rows: Array<{
    branch: string
    cells: Array<(Chance & { marks: Array<number | null> }) | null>
  }>
}
type Cost = {
  college: string | null
  tuition: number | null
  hostel: number | null
  years: number
  totals: Array<{ label: string; amount: number }>
  schemes: Array<{ name: string; status: string; covers: string; why: string; papers: string }>
}
type CalendarEvent = {
  start: string
  end: string
  title: string
  kind: 'do' | 'result' | 'visit'
  round: number | null
}
type Calendar = {
  year: number
  today: string
  over: boolean
  cutoff: number | null
  round: number | null
  events: CalendarEvent[]
}
export type ChatCard =
  | { kind: 'seats'; data: Seats }
  | { kind: 'compare'; data: Compare }
  | { kind: 'cost'; data: Cost }
  | { kind: 'calendar'; data: Calendar }
  | { kind: 'file'; data: { url: string } }

const COLORS = ['var(--c-series-1)', 'var(--c-series-2)', 'var(--c-series-3)']
const rupees = (amount: number) => `₹${amount.toLocaleString('en-IN')}`

const Card = ({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) => (
  <section className='surface animate-rise min-w-0 rounded-tl-lg px-5 py-5 sm:px-6'>
    <h2 className='t-title'>{title}</h2>
    {hint && <p className='text-[12.5px] text-ink-muted'>{hint}</p>}
    <div className='mt-4'>{children}</div>
  </section>
)

const SmallNote = ({ children }: { children: ReactNode }) => (
  <p className='mt-4 text-[12px] text-ink-muted'>{children}</p>
)

const SeatRow = ({ seat }: { seat: Chance }) => (
  <li className='grid gap-x-4 gap-y-2 rounded-2xl bg-subtle px-4 py-3 sm:grid-cols-[minmax(0,1fr)_auto]'>
    <div className='min-w-0'>
      <p className='text-[13.5px] font-medium'>{branchName(seat.branch_name)}</p>
      <p className='text-[12.5px] text-ink-muted'>
        {seat.college_name} ({seat.college_code})
      </p>
    </div>
    <div className='flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[12.5px] sm:w-[19rem] sm:justify-between'>
      <StatusBadge label={seat.label} tone={TONES[seat.label] ?? 'neutral'} />
      <Range low={seat.low} high={seat.high} />
      <p className='w-full text-ink-muted'>
        {seat.closing === null ? 'No mark recorded' : `Closed at ${seat.closing} in ${seat.year}`}
      </p>
    </div>
  </li>
)

const TIERS = [
  ['ambitious', 'Ambitious'],
  ['target', 'Target'],
  ['safe', 'Safe']
] as const

const SeatsCard = ({ data }: { data: Seats }) => {
  const groups = data.rows.some((r) => r.tier)
    ? TIERS.map(([tier, title]) => ({ title, rows: data.rows.filter((r) => r.tier === tier) }))
    : [{ title: '', rows: data.rows }]
  return (
    <Card title='Your chances' hint={`Cutoff ${data.cutoff}, ${data.community}`}>
      <div className='space-y-5'>
        {groups
          .filter((g) => g.rows.length > 0)
          .map((g) => (
            <div key={g.title}>
              {g.title && <h3 className='mb-2 text-[13px] font-semibold'>{g.title}</h3>}
              <ul className='space-y-2'>
                {g.rows.map((seat) => (
                  <SeatRow key={seat.college_code + seat.branch_code} seat={seat} />
                ))}
              </ul>
            </div>
          ))}
      </div>
      <SmallNote>
        Estimated from how closing marks moved in the official 2023, 2024 and 2025 lists. Not a
        guarantee.
      </SmallNote>
    </Card>
  )
}

const TOPICS = ['Fees', 'Hostel', 'Placements', 'Scholarships', 'Accreditation']

const CompareCard = ({ data }: { data: Compare }) => {
  const [picked, setPicked] = useState(0)
  const { colleges, rows, years } = data
  const shown = rows[picked]
  const series = colleges.map((c, i) => ({
    key: c.name,
    label: c.name,
    color: COLORS[i],
    values: shown?.cells[i]?.marks ?? years.map(() => null)
  }))
  const known = (topic: string) =>
    colleges.some(
      (c) =>
        c.facts.some((f) => f.topic === topic) || (topic === 'Accreditation' && c.accreditation)
    )
  const topics = TOPICS.filter(known)
  const missing = ['Fees', 'Hostel', 'Placements'].filter((t) => !known(t))
  const head = 'px-3 py-2 text-left align-top'
  return (
    <Card
      title='Side by side'
      hint={
        rows.length === 0
          ? 'From the colleges’ own documents'
          : `Closing marks for ${data.community}${data.cutoff === null ? '' : `, chance at ${data.cutoff}`}`
      }
    >
      {shown && (
        <div className='mb-6'>
          {rows.length > 1 && (
            <div
              className='mb-4 flex flex-wrap gap-2'
              role='group'
              aria-label='Branch in the chart'
            >
              {rows.map((r, i) => (
                <Button
                  key={r.branch}
                  size='sm'
                  variant={i === picked ? 'default' : 'plain'}
                  aria-pressed={i === picked}
                  onClick={() => setPicked(i)}
                >
                  {r.branch}
                </Button>
              ))}
            </div>
          )}
          <div className='mb-4'>
            <Legend series={series} />
          </div>
          <TrendChart labels={years.map(String)} series={series} unit='closing mark' />
        </div>
      )}
      <div className='overflow-x-auto rounded-2xl border border-hairline-soft'>
        <table className='w-full min-w-[520px] text-[12.5px]'>
          <thead className='bg-rail'>
            <tr>
              <td className='w-28' />
              {colleges.map((c, i) => (
                <th key={c.name} scope='col' className={cn(head, 'font-semibold')}>
                  <span
                    className='mr-2 inline-block size-2 rounded-full'
                    style={{ background: COLORS[i] }}
                  />
                  {c.name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.branch} className='border-t border-hairline-soft'>
                <th scope='row' className={cn(head, 'font-medium')}>
                  {r.branch}
                </th>
                {r.cells.map((cell, i) => (
                  <td key={i} className={head}>
                    {!cell ? (
                      <span className='text-ink-muted'>Not listed</span>
                    ) : (
                      <>
                        <p className='mb-1'>
                          {cell.closing === null ? (
                            'No mark'
                          ) : (
                            <>
                              <strong className='text-[14px]'>{cell.closing}</strong>{' '}
                              <span className='text-ink-muted'>in {cell.year}</span>
                            </>
                          )}
                        </p>
                        {cell.label && (
                          <StatusBadge label={cell.label} tone={TONES[cell.label] ?? 'neutral'} />
                        )}
                      </>
                    )}
                  </td>
                ))}
              </tr>
            ))}
            {topics.map((topic) => (
              <tr key={topic} className='border-t border-hairline-soft'>
                <th scope='row' className={cn(head, 'font-medium')}>
                  {topic}
                </th>
                {colleges.map((c) => {
                  const facts = c.facts.filter((f) => f.topic === topic)
                  return (
                    <td key={c.name} className={head}>
                      {topic === 'Accreditation' && c.accreditation && <p>{c.accreditation}</p>}
                      {facts.map((f) => (
                        <p key={f.text} className='mb-1' title={`From ${f.source}`}>
                          {f.text}
                        </p>
                      ))}
                      {facts.length === 0 && !(topic === 'Accreditation' && c.accreditation) && (
                        <span className='text-ink-muted'>No document yet</span>
                      )}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <SmallNote>
        {rows.length > 0 && 'Marks are from the official lists. '}
        {topics.length > 0 && 'The rest is from the colleges’ own documents. '}
        {missing.length > 0 &&
          `No document has been uploaded yet about: ${missing.join(', ').toLowerCase()}.`}
      </SmallNote>
    </Card>
  )
}

const FITS: Record<string, [string, StatusTone]> = {
  'may qualify': ['You may qualify', 'pass'],
  'need to know': ['Tell me more', 'info'],
  'does not fit': ['Does not fit', 'neutral']
}

const CostCard = ({ data }: { data: Cost }) => {
  const top = Math.max(1, ...data.totals.map((t) => t.amount))
  const order = Object.keys(FITS)
  const schemes = [...data.schemes].sort(
    (a, b) => order.indexOf(a.status) - order.indexOf(b.status)
  )
  const yearly = [
    data.tuition === null ? '' : `tuition ${rupees(data.tuition)}`,
    data.hostel === null ? '' : `hostel ${rupees(data.hostel)}`
  ].filter(Boolean)
  return (
    <Card
      title={data.totals.length ? `Your ${data.years} years` : 'Help with fees'}
      hint={[data.college, yearly.length ? `${yearly.join(' and ')} a year` : '']
        .filter(Boolean)
        .join(', ')}
    >
      {data.totals.length > 0 && (
        <ul className='mb-6 space-y-3.5'>
          {data.totals.map((t, i) => (
            <li key={t.label}>
              <div className='mb-1.5 flex items-baseline justify-between gap-4 text-[13px]'>
                <span>{t.label}</span>
                <strong className='text-[16px] tabular-nums'>{rupees(t.amount)}</strong>
              </div>
              <div className='h-2.5 rounded-full bg-hover' aria-hidden>
                <div
                  className={cn('h-full rounded-full', i === 0 ? 'bg-ink-faint' : 'bg-brand')}
                  style={{ width: `${(t.amount / top) * 100}%` }}
                />
              </div>
            </li>
          ))}
        </ul>
      )}
      <ul className='grid gap-3 sm:grid-cols-2'>
        {schemes.map((s) => {
          const [label, tone] = FITS[s.status] ?? [s.status, 'neutral']
          return (
            <li
              key={s.name}
              className={cn(
                'rounded-3xl bg-subtle px-4 py-4 text-[12.5px]',
                s.status === 'does not fit' && 'opacity-70'
              )}
            >
              <StatusBadge label={label} tone={tone} />
              <p className='mt-2 text-[13.5px] font-semibold'>{s.name}</p>
              <p className='mt-1 text-ink-muted'>{s.why}</p>
              {s.status !== 'does not fit' && (
                <>
                  <p className='mt-2'>{s.covers}</p>
                  <p className='mt-2 text-ink-muted'>Keep ready: {s.papers}</p>
                </>
              )}
            </li>
          )
        })}
      </ul>
      <SmallNote>
        Rules from the TNEA 2026 brochure.
        {data.totals.length > 0 &&
          ' The total keeps the fee the same every year and leaves out other fees.'}{' '}
        The college and the TFC decide in the end.
      </SmallNote>
    </Card>
  )
}

const KINDS = [
  { key: 'do', label: 'Your turn', color: COLORS[0] },
  { key: 'result', label: 'Results', color: COLORS[1] },
  { key: 'visit', label: 'Checks and joining', color: COLORS[2] }
]
const colorOf = (kind: string) => KINDS.find((k) => k.key === kind)?.color
const iso = (year: number, month: number, day: number) =>
  `${year}-${String(month + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`
const shortDay = (date: string) =>
  new Date(`${date}T00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })

const CalendarCard = ({ data }: { data: Calendar }) => {
  const { events, year } = data
  const months = [...new Set(events.flatMap((e) => [e.start, e.end]))]
    .map((d) => Number(d.slice(5, 7)) - 1)
    .sort((a, b) => a - b)
  const [first, last] = [months[0], months[months.length - 1]]
  const next = events.find((e) => e.end >= data.today)
  const start = next ?? events.find((e) => e.round !== null) ?? events[0]
  const [month, setMonth] = useState(Number(start.start.slice(5, 7)) - 1)
  const [lit, setLit] = useState<CalendarEvent | null>(null)
  const days = new Date(year, month + 1, 0).getDate()
  const offset = (new Date(year, month, 1).getDay() + 6) % 7 // weeks start on Monday
  const inMonth = events.filter(
    (e) => e.start <= iso(year, month, days) && e.end >= iso(year, month, 1)
  )
  const name = new Date(year, month, 1).toLocaleDateString('en-IN', { month: 'long' })
  return (
    <Card
      title={`TNEA ${year} calendar`}
      hint={
        data.over
          ? `These dates are over. The ${year + 1} dates will be on tneaonline.org.`
          : data.round
            ? `Your round is ${data.round}, for a cutoff of ${data.cutoff}`
            : 'Every round'
      }
    >
      <div className='grid gap-6 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]'>
        <div>
          <div className='mb-3 flex items-center justify-between'>
            <Button
              variant='plain'
              size='icon'
              aria-label='Previous month'
              disabled={month <= first}
              onClick={() => setMonth(month - 1)}
            >
              <ChevronLeft />
            </Button>
            <p className='text-[14px] font-semibold' aria-live='polite'>
              {name} {year}
            </p>
            <Button
              variant='plain'
              size='icon'
              aria-label='Next month'
              disabled={month >= last}
              onClick={() => setMonth(month + 1)}
            >
              <ChevronRight />
            </Button>
          </div>
          <div className='grid grid-cols-7 gap-1 text-center text-[12px]'>
            {['M', 'T', 'W', 'T', 'F', 'S', 'S'].map((d, i) => (
              <span key={i} className='py-1 text-ink-muted'>
                {d}
              </span>
            ))}
            {Array.from({ length: offset }, (_, i) => (
              <span key={`blank-${i}`} />
            ))}
            {Array.from({ length: days }, (_, i) => {
              const date = iso(year, month, i + 1)
              const here = events.filter((e) => e.start <= date && e.end >= date)
              const on = lit ? here.includes(lit) : here.length > 0
              const color = colorOf((lit && on ? lit : here[0])?.kind ?? '')
              return (
                <span
                  key={date}
                  title={here.map((e) => e.title).join(', ') || undefined}
                  className={cn(
                    'flex aspect-square flex-col items-center justify-center rounded-xl tabular-nums',
                    on ? 'font-semibold' : 'text-ink-muted',
                    date === data.today && 'ring-2 ring-ink'
                  )}
                  style={on ? { background: `color-mix(in srgb, ${color} 16%, white)` } : undefined}
                >
                  {i + 1}
                  <span className='flex h-1.5 gap-0.5' aria-hidden>
                    {here.map((e) => (
                      <span
                        key={e.title}
                        className='size-1.5 rounded-full'
                        style={{ background: colorOf(e.kind) }}
                      />
                    ))}
                  </span>
                </span>
              )
            })}
          </div>
        </div>
        <ul className='space-y-1.5 self-start' onPointerLeave={() => setLit(null)}>
          {inMonth.map((e) => (
            <li key={`${e.round}-${e.title}`}>
              <button
                type='button'
                onPointerEnter={() => setLit(e)}
                onFocus={() => setLit(e)}
                onBlur={() => setLit(null)}
                className='flex w-full gap-3 rounded-2xl px-3 py-2 text-left text-[13px] hover:bg-hover'
              >
                <span
                  className='mt-1.5 size-2 shrink-0 rounded-full'
                  style={{ background: colorOf(e.kind) }}
                />
                <span>
                  {e.title}
                  <span className='block text-[12px] text-ink-muted'>
                    {e.start === e.end
                      ? shortDay(e.start)
                      : `${shortDay(e.start)} to ${shortDay(e.end)}`}
                    {e.round !== null && `, round ${e.round}`}
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <div className='mt-4'>
        <Legend series={KINDS} />
      </div>
      <SmallNote>From the official schedule, subject to approval from AICTE.</SmallNote>
    </Card>
  )
}

const FileCard = ({ data }: { data: { url: string } }) => (
  <a
    href={data.url}
    target='_blank'
    rel='noreferrer'
    className={buttonVariants({ variant: 'outline' })}
  >
    <FileText /> Open your choice list
  </a>
)

export const ChatCards = ({ cards }: { cards: ChatCard[] }) => (
  <div className='mt-3 space-y-3'>
    {cards.map((card) => {
      switch (card.kind) {
        case 'seats':
          return <SeatsCard key={card.kind} data={card.data} />
        case 'compare':
          return <CompareCard key={card.kind} data={card.data} />
        case 'cost':
          return <CostCard key={card.kind} data={card.data} />
        case 'calendar':
          return <CalendarCard key={card.kind} data={card.data} />
        case 'file':
          return <FileCard key={card.kind} data={card.data} />
      }
    })}
  </div>
)

/** What the assistant did, by the tools that it really called. */
const STEPS: Record<string, string> = {
  check_admission_chance: 'Worked out your chance',
  review_choice_list: 'Checked your choice list',
  list_available_colleges: 'Looked up the colleges',
  query_college_cutoffs: 'Read the official cutoffs',
  compare_colleges_cutoffs: 'Compared the colleges',
  get_choice_filling_recommendations_tool: 'Found seats for your mark',
  search_admission_brochures: 'Searched the documents',
  calculate_cutoff_from_marks: 'Calculated your cutoff',
  predict_tnea_rank_tool: 'Looked up your round',
  download_choice_sheet_pdf_tool: 'Made a PDF',
  simulate_upward_movement_tool: 'Checked upward movement',
  plan_college_cost: 'Checked fees and scholarships',
  show_counselling_calendar: 'Opened the calendar'
}
export const stepsOf = (sources: string[]) => [
  ...new Set(sources.flatMap((s) => (STEPS[s] ? [STEPS[s]] : [])))
]
