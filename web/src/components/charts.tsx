import { useState, type ReactNode } from 'react'
import { Segmented } from '@/components/common/Segmented'
import { Panel } from '@/components/common/Panel'
import { cn } from '@/lib/utils'

/* Chart rules: one axis, fixed series colours, text in text colours, a hover
   read-out, and a table behind every chart. */

/** Axis top: 1, 2, 5 × 10ⁿ above the peak, and even, so the middle is whole. */
export const niceMax = (peak: number): number => {
  if (peak <= 2) return 2
  const power = 10 ** Math.floor(Math.log10(peak))
  const step = [1, 2, 4, 6, 8, 10].find((s) => s * power >= peak) ?? 10
  return step * power
}

/** Round limits around the data, in even steps so the middle is a whole number. */
export const axisRange = (low: number, high: number): [number, number] => {
  const step = high - low > 40 ? 20 : 10
  const bottom = Math.floor(low / step) * step
  const top = Math.ceil(high / step) * step
  return [bottom, top === bottom ? top + step : top]
}

/** Smooth path that never rises above or dips below its data (monotone cubic). */
export const smoothPath = (points: Array<[number, number]>): string => {
  if (points.length === 0) return ''
  const n = points.length
  const slope = (i: number) => (points[i + 1][1] - points[i][1]) / (points[i + 1][0] - points[i][0])
  const tangents = points.map((_, i) => {
    if (i === 0) return n > 1 ? slope(0) : 0
    if (i === n - 1) return slope(n - 2)
    const [a, b] = [slope(i - 1), slope(i)]
    return a * b <= 0 ? 0 : (2 * a * b) / (a + b)
  })
  let path = `M${points[0][0]},${points[0][1]}`
  for (let i = 0; i < n - 1; i++) {
    const [x0, y0] = points[i]
    const [x1, y1] = points[i + 1]
    const third = (x1 - x0) / 3
    path += `C${x0 + third},${y0 + tangents[i] * third} ${x1 - third},${y1 - tangents[i + 1] * third} ${x1},${y1}`
  }
  return path
}

export const ChartPanel = ({
  title,
  hint,
  chart,
  table,
  legend,
  className
}: {
  title: string
  hint?: ReactNode
  chart: ReactNode
  table: ReactNode
  legend?: ReactNode
  className?: string
}) => {
  const [view, setView] = useState<'chart' | 'table'>('chart')
  return (
    <Panel
      title={title}
      hint={hint}
      className={className}
      action={
        <div className='flex flex-wrap items-center gap-4'>
          {view === 'chart' && legend}
          <Segmented
            ariaLabel={`${title}: view`}
            value={view}
            onChange={setView}
            className='h-8 shadow-none'
            options={[
              { value: 'chart', label: 'Chart' },
              { value: 'table', label: 'Table' }
            ]}
          />
        </div>
      }
    >
      {view === 'chart' ? chart : table}
    </Panel>
  )
}

export const DataGrid = ({
  head,
  rows
}: {
  head: string[]
  rows: Array<Array<string | number>>
}) => (
  <div className='max-h-72 overflow-auto rounded-2xl border border-hairline-soft'>
    <table className='w-full text-[12.5px]'>
      <thead className='sticky top-0 bg-rail text-ink-muted'>
        <tr>
          {head.map((h, i) => (
            <th
              key={h}
              className={cn('px-3 py-2 font-semibold', i === 0 ? 'text-left' : 'text-right')}
            >
              {h}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row, r) => (
          <tr key={r} className='border-t border-hairline-soft'>
            {row.map((cell, i) => (
              <td
                key={i}
                className={cn('px-3 py-1.5', i === 0 ? 'text-left' : 'text-right tabular-nums')}
              >
                {cell}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  </div>
)

export type Series = { key: string; label: string; color: string; values: number[] }

const W = 720
const H = 200

export const AreaChart = ({
  labels,
  longLabels,
  series
}: {
  labels: string[]
  longLabels: string[]
  series: Series[]
}) => {
  const [at, setAt] = useState<number | null>(null)
  const top = niceMax(Math.max(0, ...series.flatMap((s) => s.values)))
  const n = labels.length
  const x = (i: number) => (n === 1 ? W / 2 : (i / (n - 1)) * W)
  const y = (v: number) => H - (v / top) * H
  const every = Math.ceil(n / 7)
  const pick = (clientX: number, box: DOMRect) => {
    const i = Math.round(((clientX - box.left) / box.width) * (n - 1))
    setAt(Math.min(n - 1, Math.max(0, i)))
  }
  return (
    <div className='flex'>
      <div className='relative w-9 shrink-0' style={{ height: H }}>
        {[top, top / 2, 0].map((t) => (
          <span
            key={t}
            className='absolute right-2 -translate-y-1/2 text-[11px] text-ink-muted tabular-nums'
            style={{ top: y(t) }}
          >
            {t}
          </span>
        ))}
      </div>
      <div className='min-w-0 flex-1'>
        <div
          className='relative cursor-crosshair rounded-xl outline-none focus-visible:ring-2 focus-visible:ring-brand/40'
          style={{ height: H }}
          tabIndex={0}
          role='img'
          aria-label={`${series.map((s) => s.label).join(', ')} by day. Use the arrow keys, or the Table view.`}
          onPointerMove={(e) => pick(e.clientX, e.currentTarget.getBoundingClientRect())}
          onPointerLeave={() => setAt(null)}
          onBlur={() => setAt(null)}
          onKeyDown={(e) => {
            const move = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
            if (move) setAt(Math.min(n - 1, Math.max(0, (at ?? n - 1) + move)))
          }}
        >
          <svg
            viewBox={`0 0 ${W} ${H}`}
            preserveAspectRatio='none'
            className='absolute inset-0 h-full w-full overflow-visible'
          >
            {[top, top / 2, 0].map((t) => (
              <line
                key={t}
                x1={0}
                x2={W}
                y1={y(t)}
                y2={y(t)}
                stroke='var(--c-hairline)'
                vectorEffect='non-scaling-stroke'
              />
            ))}
            {series.map((s) => {
              const line = smoothPath(s.values.map((v, i) => [x(i), y(v)]))
              return (
                <g key={s.key}>
                  <path
                    d={`${line}L${x(n - 1)},${H}L${x(0)},${H}Z`}
                    fill={s.color}
                    opacity={0.08}
                  />
                  <path
                    d={line}
                    fill='none'
                    stroke={s.color}
                    strokeWidth={2}
                    strokeLinecap='round'
                    strokeLinejoin='round'
                    vectorEffect='non-scaling-stroke'
                  />
                </g>
              )
            })}
          </svg>
          {at !== null && (
            <>
              <span
                className='absolute inset-y-0 w-px bg-hairline-strong'
                style={{ left: `${(x(at) / W) * 100}%` }}
              />
              {series.map((s) => (
                <span
                  key={s.key}
                  className='absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-white'
                  style={{
                    left: `${(x(at) / W) * 100}%`,
                    top: y(s.values[at]),
                    background: s.color
                  }}
                />
              ))}
              <div
                className='pointer-events-none absolute top-0 z-10 min-w-36 rounded-2xl border border-hairline-soft bg-white px-3.5 py-2.5 text-[12px] shadow-pop'
                style={{
                  left: `${(x(at) / W) * 100}%`,
                  transform: at > n / 2 ? 'translateX(calc(-100% - 12px))' : 'translateX(12px)'
                }}
              >
                <p className='mb-1 text-ink-muted'>{longLabels[at]}</p>
                {series.map((s) => (
                  <p key={s.key} className='flex items-center gap-2 whitespace-nowrap'>
                    <span className='h-0.5 w-3 rounded-full' style={{ background: s.color }} />
                    <strong className='tabular-nums'>{s.values[at]}</strong>
                    <span className='text-ink-muted'>{s.label}</span>
                  </p>
                ))}
              </div>
            </>
          )}
        </div>
        <div className='relative mt-2 h-4'>
          {labels.map((label, i) =>
            i % every === 0 && (i === 0 || n - 1 - i >= every / 2) ? (
              <span
                key={i}
                className={cn(
                  'absolute text-[11px] whitespace-nowrap text-ink-muted',
                  i > 0 && '-translate-x-1/2'
                )}
                style={{ left: `${(x(i) / W) * 100}%` }}
              >
                {label}
              </span>
            ) : null
          )}
        </div>
      </div>
    </div>
  )
}

export const Legend = ({
  series
}: {
  series: Array<{ key: string; label: string; color: string }>
}) => (
  <ul className='flex flex-wrap items-center gap-3.5 text-[12px] text-ink-muted'>
    {series.map((s) => (
      <li key={s.key} className='flex items-center gap-1.5'>
        <span className='h-1 w-3.5 rounded-full' style={{ background: s.color }} />
        {s.label}
      </li>
    ))}
  </ul>
)

/** One hue, light to dark. Zero is the neutral track, so gaps stand out. */
const shade = (count: number, max: number) =>
  count === 0
    ? 'var(--c-hover)'
    : `color-mix(in srgb, var(--c-brand) ${Math.round(22 + (count / max) * 78)}%, white)`

export const Heatmap = ({
  rows,
  columns,
  value,
  describe,
  showValues = false,
  rowWidth = 'minmax(2.5rem, auto)'
}: {
  rows: string[]
  columns: string[]
  value: (row: number, column: number) => number
  describe: (row: number, column: number, count: number) => string
  /** Print the number in each cell (only for grids with room for it). */
  showValues?: boolean
  rowWidth?: string
}) => {
  const [tip, setTip] = useState<{ text: string; x: number; y: number } | null>(null)
  // At least 4, so a single item never looks like a peak.
  const max = Math.max(4, ...rows.flatMap((_, r) => columns.map((_, c) => value(r, c))))
  const show = (text: string, cell: HTMLElement) => {
    const grid = cell.offsetParent as HTMLElement
    const left = cell.offsetLeft + cell.offsetWidth / 2
    setTip({ text, x: Math.min(Math.max(left, 90), grid.scrollWidth - 90), y: cell.offsetTop })
  }
  return (
    <div>
      <div className='overflow-x-auto pt-9 -mt-9'>
        <div
          className='relative grid min-w-[560px] gap-[3px]'
          style={{
            gridTemplateColumns: `${rowWidth} repeat(${columns.length}, minmax(0, 1fr))`
          }}
          onPointerLeave={() => setTip(null)}
        >
          {rows.map((row, r) => [
            <span
              key={`r${r}`}
              title={row}
              className='self-center truncate pr-2 text-[12px] text-ink-muted'
            >
              {row}
            </span>,
            ...columns.map((_, c) => {
              const count = value(r, c)
              const text = describe(r, c, count)
              return (
                <button
                  key={`${r}-${c}`}
                  type='button'
                  tabIndex={-1}
                  aria-label={text}
                  onPointerEnter={(e) => show(text, e.currentTarget)}
                  className='flex h-7 min-w-0 items-center justify-center rounded-[9px] text-[11.5px] font-medium transition-transform hover:scale-110'
                  style={{
                    background: shade(count, max),
                    color: count / max > 0.5 ? '#fff' : 'var(--c-ink)'
                  }}
                >
                  {showValues && count > 0 ? count : ''}
                </button>
              )
            })
          ])}
          <span />
          {columns.map((c, i) => (
            <span
              key={i}
              className='truncate pt-1 text-center text-[11px] text-ink-muted'
              title={c}
            >
              {c}
            </span>
          ))}
          {tip && (
            <span
              className='pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-[calc(100%+6px)] rounded-full bg-night px-3 py-1 text-[12px] whitespace-nowrap text-white'
              style={{ left: tip.x, top: tip.y }}
            >
              {tip.text}
            </span>
          )}
        </div>
      </div>
      <div className='mt-3 flex items-center justify-end gap-1.5 text-[11.5px] text-ink-muted'>
        0
        {[0, 0.25, 0.5, 0.75, 1].map((step) => (
          <span
            key={step}
            className='h-3 w-5 rounded-md'
            style={{ background: shade(step * max, max) }}
          />
        ))}
        {max}
      </div>
    </div>
  )
}

/** Ranked horizontal bars, one colour, value at the end. */
export const BarList = ({
  items,
  empty,
  max: full
}: {
  items: Array<{ key: string; label: string; count: number; text?: string }>
  empty: string
  /** Full length of a bar; the longest item when left out. */
  max?: number
}) => {
  if (items.length === 0) return <p className='text-[13px] text-ink-muted'>{empty}</p>
  const max = full ?? Math.max(1, ...items.map((i) => i.count))
  return (
    <ul className='space-y-3'>
      {items.map((item) => (
        <li key={item.key}>
          <p className='mb-1 flex justify-between gap-3 text-[13px]'>
            <span className='truncate'>{item.label}</span>
            <span className='shrink-0 font-medium tabular-nums'>{item.text ?? item.count}</span>
          </p>
          <div className='h-2 rounded-full bg-hover'>
            <div
              className='h-full rounded-full bg-brand'
              style={{ width: `${(item.count / max) * 100}%` }}
            />
          </div>
        </li>
      ))}
    </ul>
  )
}

export type TrendSeries = {
  key: string
  label: string
  color: string
  values: Array<number | null>
}

/** Lines over a few years. The axis does not start at zero (marks sit close
 *  together), so there is no filled area. A year without data is a gap. */
export const TrendChart = ({
  labels,
  series,
  unit
}: {
  labels: string[]
  series: TrendSeries[]
  unit: string
}) => {
  const [at, setAt] = useState<number | null>(null)
  const marks = series.flatMap((s) => s.values.filter((v) => v !== null))
  if (marks.length === 0) return <p className='text-[13px] text-ink-muted'>No marks to show.</p>
  const [low, high] = axisRange(Math.min(...marks), Math.max(...marks))
  const n = labels.length
  const x = (i: number) => (n === 1 ? 50 : 6 + (i / (n - 1)) * 88)
  const y = (v: number) => H - ((v - low) / (high - low)) * H
  const ticks = [high, (high + low) / 2, low]
  const pick = (clientX: number, box: DOMRect) => {
    const share = ((clientX - box.left) / box.width) * 100
    const i = Math.round(((share - 6) / 88) * (n - 1))
    setAt(Math.min(n - 1, Math.max(0, i)))
  }
  return (
    <div className='flex'>
      <div className='relative w-11 shrink-0' style={{ height: H }}>
        {ticks.map((t) => (
          <span
            key={t}
            className='absolute right-2 -translate-y-1/2 text-[11px] text-ink-muted tabular-nums'
            style={{ top: y(t) }}
          >
            {t}
          </span>
        ))}
      </div>
      <div className='min-w-0 flex-1'>
        <div
          className='relative cursor-crosshair rounded-xl outline-none focus-visible:ring-2 focus-visible:ring-brand/40'
          style={{ height: H }}
          tabIndex={0}
          role='img'
          aria-label={`${series.map((s) => s.label).join(', ')}: ${unit} by year. Use the arrow keys, or the Table view.`}
          onPointerMove={(e) => pick(e.clientX, e.currentTarget.getBoundingClientRect())}
          onPointerLeave={() => setAt(null)}
          onBlur={() => setAt(null)}
          onKeyDown={(e) => {
            const move = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
            if (move) setAt(Math.min(n - 1, Math.max(0, (at ?? n - 1) + move)))
          }}
        >
          <svg
            viewBox={`0 0 100 ${H}`}
            preserveAspectRatio='none'
            className='absolute inset-0 h-full w-full overflow-visible'
          >
            {ticks.map((t) => (
              <line
                key={t}
                x1={0}
                x2={100}
                y1={y(t)}
                y2={y(t)}
                stroke='var(--c-hairline)'
                vectorEffect='non-scaling-stroke'
              />
            ))}
            {series.flatMap((s) =>
              s.values.slice(1).map((value, i) => {
                const before = s.values[i]
                return before === null || value === null ? null : (
                  <line
                    key={`${s.key}-${i}`}
                    x1={x(i)}
                    y1={y(before)}
                    x2={x(i + 1)}
                    y2={y(value)}
                    stroke={s.color}
                    strokeWidth={2}
                    strokeLinecap='round'
                    vectorEffect='non-scaling-stroke'
                  />
                )
              })
            )}
          </svg>
          {at !== null && (
            <span
              className='absolute inset-y-0 w-px bg-hairline-strong'
              style={{ left: `${x(at)}%` }}
            />
          )}
          {series.flatMap((s) =>
            s.values.map((value, i) =>
              value === null ? null : (
                <span
                  key={`${s.key}-${i}`}
                  className='absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-white'
                  style={{ left: `${x(i)}%`, top: y(value), background: s.color }}
                />
              )
            )
          )}
          {at !== null && (
            <div
              className='pointer-events-none absolute top-0 z-10 min-w-36 rounded-2xl border border-hairline-soft bg-white px-3.5 py-2.5 text-[12px] shadow-pop'
              style={{
                left: `${x(at)}%`,
                transform: at >= n / 2 ? 'translateX(calc(-100% - 12px))' : 'translateX(12px)'
              }}
            >
              <p className='mb-1 text-ink-muted'>{labels[at]}</p>
              {series.map((s) => (
                <p key={s.key} className='flex items-center gap-2'>
                  <span
                    className='h-0.5 w-3 shrink-0 rounded-full'
                    style={{ background: s.color }}
                  />
                  <strong className='tabular-nums'>{s.values[at] ?? 'No data'}</strong>
                  <span className='max-w-56 truncate text-ink-muted'>{s.label}</span>
                </p>
              ))}
            </div>
          )}
        </div>
        <div className='relative mt-2 h-4'>
          {labels.map((label, i) => (
            <span
              key={label}
              className='absolute -translate-x-1/2 text-[11px] text-ink-muted'
              style={{ left: `${x(i)}%` }}
            >
              {label}
            </span>
          ))}
        </div>
      </div>
    </div>
  )
}
