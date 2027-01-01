import React from 'react'
import { ArrowDown, ArrowUp } from 'lucide-react'
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell
} from '@/components/ui/table'
import { useIsPhone } from '@/lib/hooks'
import { cn } from '@/lib/utils'
import { LoadingSkeleton } from './LoadingSkeleton'

export type SortDirection = 'asc' | 'desc'

export type SortState = {
  key: string
  direction: SortDirection
}

export type ColumnDef<T> = {
  header: React.ReactNode
  cell: (item: T, index: number) => React.ReactNode
  /** Stable id; needed for sorting. */
  key?: string
  sortable?: boolean
  align?: 'left' | 'right'
  className?: string
  headerClassName?: string
}

export type DataTableProps<T> = {
  data: T[]
  columns: ColumnDef<T>[]
  className?: string
  containerClassName?: string
  keyExtractor?: (item: T, index: number) => string
  rowClassName?: (item: T, index: number) => string
  /** Shows a skeleton in place of the rows. */
  isLoading?: boolean
  /** Rendered instead of the table when there are no rows. */
  empty?: React.ReactNode
  onRowClick?: (item: T, index: number) => void
  /** Controlled sort: the table only shows the arrows and reports clicks. */
  sort?: SortState | null
  onSortChange?: (sort: SortState) => void
}

export const nextSort = (current: SortState | null | undefined, key: string): SortState =>
  current?.key === key && current.direction === 'asc'
    ? { key, direction: 'desc' }
    : { key, direction: 'asc' }

export function DataTable<T>({
  data,
  columns,
  className,
  containerClassName,
  keyExtractor,
  rowClassName,
  isLoading = false,
  empty,
  onRowClick,
  sort,
  onSortChange
}: DataTableProps<T>) {
  const phone = useIsPhone()
  if (isLoading) {
    return <LoadingSkeleton rows={5} columns={columns.length} />
  }
  if (data.length === 0 && empty) {
    return <>{empty}</>
  }
  if (phone) {
    return (
      <ul className='space-y-3'>
        {data.map((item, row) => (
          <li
            key={keyExtractor ? keyExtractor(item, row) : row}
            className={cn('surface p-4 text-[13px]', onRowClick && 'cursor-pointer')}
            onClick={onRowClick ? () => onRowClick(item, row) : undefined}
          >
            {columns.map((col, i) =>
              i === 0 || !col.header ? (
                <div key={col.key ?? i} className={i === 0 ? 'mb-2' : 'mt-3'}>
                  {col.cell(item, row)}
                </div>
              ) : (
                <div key={col.key ?? i} className='flex items-baseline gap-3 py-1'>
                  <span className='w-28 shrink-0 text-[12px] text-ink-muted'>{col.header}</span>
                  <div className='min-w-0 flex-1 break-words'>{col.cell(item, row)}</div>
                </div>
              )
            )}
          </li>
        ))}
      </ul>
    )
  }
  return (
    <Table className={className} containerClassName={containerClassName}>
      <TableHeader>
        <TableRow>
          {columns.map((col, idx) => {
            const sortable = Boolean(col.sortable && col.key && onSortChange)
            const active = sortable && sort?.key === col.key
            const Arrow = sort?.direction === 'desc' ? ArrowDown : ArrowUp
            return (
              <TableHead
                key={col.key ?? idx}
                className={cn(col.align === 'right' && 'text-right', col.headerClassName)}
                aria-sort={
                  active ? (sort?.direction === 'asc' ? 'ascending' : 'descending') : undefined
                }
              >
                {sortable ? (
                  <button
                    type='button'
                    className='inline-flex items-center gap-1 hover:text-ink'
                    onClick={() => onSortChange?.(nextSort(sort, col.key as string))}
                  >
                    {col.header}
                    {active && <Arrow className='h-3 w-3' />}
                  </button>
                ) : (
                  col.header
                )}
              </TableHead>
            )
          })}
        </TableRow>
      </TableHeader>
      <TableBody>
        {data.map((item, rowIdx) => (
          <TableRow
            key={keyExtractor ? keyExtractor(item, rowIdx) : rowIdx}
            className={cn(onRowClick && 'cursor-pointer', rowClassName?.(item, rowIdx))}
            onClick={onRowClick ? () => onRowClick(item, rowIdx) : undefined}
          >
            {columns.map((col, colIdx) => (
              <TableCell
                key={col.key ?? colIdx}
                className={cn(col.align === 'right' && 'text-right', col.className)}
              >
                {col.cell(item, rowIdx)}
              </TableCell>
            ))}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
