import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChartPanel, DataGrid, Legend, TrendChart } from '@/components/charts'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorState } from '@/components/common/ErrorState'
import { LoadingSkeleton } from '@/components/common/LoadingSkeleton'
import { SelectDropdown } from '@/components/common/SelectDropdown'
import { errorText, get } from '@/lib/api'
import type { CutoffPoint } from '@/lib/types'

const COMMUNITIES = ['OC', 'BC', 'BCM', 'MBC', 'SC', 'SCA', 'ST']
const COLORS = ['var(--c-series-1)', 'var(--c-series-2)', 'var(--c-series-3)']

/** "COMPUTER SCIENCE AND ENGINEERING" -> "Computer science and engineering" */
export const branchName = (name: string) =>
  name === name.toUpperCase()
    ? (name.charAt(0) + name.slice(1).toLowerCase())
        .replace('(ss)', '(SS)')
        .replace(/\bai\b/, 'AI')
        .replace('tamil', 'Tamil')
    : name

export const CutoffTrends = () => {
  const [college, setCollege] = useState('')
  const [community, setCommunity] = useState('BC')
  // Each place keeps its colour; null means "not chosen yet".
  const [chosen, setChosen] = useState<string[] | null>(null)
  const { data: colleges = [] } = useQuery({
    queryKey: ['cutoff-colleges'],
    queryFn: () => get<Array<{ code: string; name: string }>>('/tools/colleges'),
    staleTime: Infinity
  })
  const {
    data = [],
    error,
    isLoading
  } = useQuery({
    queryKey: ['cutoff-history', college],
    queryFn: () => get<CutoffPoint[]>('/tools/cutoff-history', { college_code: college }),
    enabled: Boolean(college),
    staleTime: Infinity
  })
  const rows = data.filter((r) => r.community === community && r.mark !== null)
  const years = [...new Set(data.map((r) => r.year))].sort()
  const names = new Map(data.map((r) => [r.branch_code, branchName(r.branch)]))
  const mark = (branch: string, year: number) =>
    rows.find((r) => r.branch_code === branch && r.year === year)?.mark ?? null
  // To start: the three branches with the most years, then the highest marks.
  const score = (code: string) => {
    const marks = rows.filter((r) => r.branch_code === code).map((r) => r.mark ?? 0)
    return marks.length * 1000 + Math.max(0, ...marks)
  }
  const ranked = [...names.keys()].sort((a, b) => score(b) - score(a))
  const places = chosen ?? ranked.slice(0, 3)
  const series = places.flatMap((code, i) =>
    code && names.has(code)
      ? [
          {
            key: code,
            label: names.get(code) ?? code,
            color: COLORS[i],
            values: years.map((year) => mark(code, year))
          }
        ]
      : []
  )
  const options = [...names].map(([value, label]) => ({ value, label }))
  return (
    <>
      <div className='mb-5 grid gap-3 sm:grid-cols-[minmax(0,1fr)_10rem]'>
        <SelectDropdown
          label='College'
          labelPosition='top'
          fullWidth
          searchable
          placeholder='Choose a college'
          value={college}
          onChange={(value) => {
            setCollege(value)
            setChosen(null)
          }}
          options={colleges.map((c) => ({ value: c.code, label: `${c.name} (${c.code})` }))}
        />
        <SelectDropdown
          label='Community'
          labelPosition='top'
          fullWidth
          value={community}
          onChange={setCommunity}
          options={COMMUNITIES.map((value) => ({ value, label: value }))}
        />
      </div>
      {!college ? (
        <EmptyState
          title='Choose a college'
          message='See how its closing marks moved from year to year.'
        />
      ) : error ? (
        <ErrorState message={errorText(error)} />
      ) : isLoading ? (
        <LoadingSkeleton rows={4} columns={3} />
      ) : (
        <>
          <div className='mb-5 grid gap-3 md:grid-cols-3'>
            {COLORS.map((_, i) => (
              <SelectDropdown
                key={i}
                label={`Branch ${i + 1}`}
                labelPosition='top'
                fullWidth
                searchable
                placeholder='None'
                value={places[i] ?? ''}
                onChange={(value) =>
                  setChosen(COLORS.map((_, j) => (j === i ? value : (places[j] ?? ''))))
                }
                options={options.filter((o) => o.value === places[i] || !places.includes(o.value))}
              />
            ))}
          </div>
          <ChartPanel
            title={`Closing marks for ${community}`}
            hint='Out of 200. The scale does not start at zero. Official TNEA data.'
            legend={<Legend series={series} />}
            chart={<TrendChart labels={years.map(String)} series={series} unit='closing mark' />}
            table={
              <DataGrid
                head={['Branch', ...years.map(String)]}
                rows={ranked.map((code) => [
                  names.get(code) ?? code,
                  ...years.map((year) => mark(code, year) ?? 'No data')
                ])}
              />
            }
          />
        </>
      )}
    </>
  )
}
