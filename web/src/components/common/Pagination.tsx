import React from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { SelectDropdown } from '@/components/common/SelectDropdown'
const PAGINATION_TEXT = { OF: 'of', ROWS: 'Rows', PREVIOUS: 'Previous', NEXT: 'Next' }
import { cn } from '@/lib/utils'

export type PaginationProps = {
  currentPage: number
  totalPages: number
  totalItems: number
  pageSize: number
  pageSizeOptions?: number[]
  onPageChange: (page: number) => void
  onPageSizeChange?: (pageSize: number) => void
  className?: string
}

export const Pagination: React.FC<PaginationProps> = ({
  currentPage,
  totalPages,
  totalItems,
  pageSize,
  pageSizeOptions = [10, 20, 30, 50],
  onPageChange,
  onPageSizeChange,
  className
}) => {
  if (totalItems === 0) return null

  const startItem = Math.min((currentPage - 1) * pageSize + 1, totalItems)
  const endItem = Math.min(currentPage * pageSize, totalItems)

  const getPageNumbers = () => {
    const pages: (number | string)[] = []
    if (totalPages <= 5) {
      for (let i = 1; i <= totalPages; i++) pages.push(i)
    } else {
      if (currentPage <= 3) {
        pages.push(1, 2, 3, '...', totalPages)
      } else if (currentPage >= totalPages - 2) {
        pages.push(1, '...', totalPages - 2, totalPages - 1, totalPages)
      } else {
        pages.push(1, '...', currentPage - 1, currentPage, currentPage + 1, '...', totalPages)
      }
    }
    return pages
  }

  const pageSizeSelectOptions = pageSizeOptions.map((opt) => ({
    value: String(opt),
    label: String(opt)
  }))

  return (
    <div
      className={cn(
        'flex flex-wrap items-center justify-between mt-3 gap-4 rounded-full border border-hairline-soft bg-white/80 py-2.5 pl-5 pr-2.5 text-xs text-ink-muted select-none',
        className
      )}
    >
      <div className='font-medium text-ink-muted'>
        <span className='font-semibold text-ink'>
          {startItem}-{endItem}
        </span>{' '}
        {PAGINATION_TEXT.OF} <span className='font-semibold text-ink'>{totalItems}</span>
      </div>

      <div className='flex items-center gap-3'>
        {onPageSizeChange && (
          <div className='mr-2'>
            <SelectDropdown
              label={PAGINATION_TEXT.ROWS}
              value={String(pageSize)}
              onChange={(val) => onPageSizeChange(Number(val))}
              options={pageSizeSelectOptions}
              dropUp
            />
          </div>
        )}

        <Button
          type='button'
          variant='ghost'
          size='sm'
          onClick={() => onPageChange(currentPage - 1)}
          disabled={currentPage <= 1}
          className='gap-1 text-xs'
        >
          <ChevronLeft className='h-3.5 w-3.5' />
          <span>{PAGINATION_TEXT.PREVIOUS}</span>
        </Button>

        <div className='flex items-center gap-0.5 rounded-full bg-hover p-0.5'>
          {getPageNumbers().map((page, idx) =>
            typeof page === 'number' ? (
              <Button
                key={idx}
                type='button'
                variant={currentPage === page ? 'default' : 'ghost'}
                size='sm'
                onClick={() => onPageChange(page)}
                className='h-7 min-w-[1.75rem] px-2 text-xs font-semibold'
              >
                {page}
              </Button>
            ) : (
              <span key={idx} className='px-1 text-ink-faint'>
                ...
              </span>
            )
          )}
        </div>

        <Button
          type='button'
          variant='ghost'
          size='sm'
          onClick={() => onPageChange(currentPage + 1)}
          disabled={currentPage >= totalPages}
          className='gap-1 text-xs'
        >
          <span>{PAGINATION_TEXT.NEXT}</span>
          <ChevronRight className='h-3.5 w-3.5' />
        </Button>
      </div>
    </div>
  )
}
