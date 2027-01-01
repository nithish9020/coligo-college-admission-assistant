import { useState } from 'react'
import { Link } from '@tanstack/react-router'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { PencilLine, Upload } from 'lucide-react'
import { DataTable } from '@/components/common/DataTable'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorState } from '@/components/common/ErrorState'
import { Pagination } from '@/components/common/Pagination'
import { SearchInput } from '@/components/common/SearchInput'
import { Segmented } from '@/components/common/Segmented'
import { PageHeader } from '@/components/layout/PageHeader'
import { SectionBar } from '@/components/layout/SectionBar'
import { Button, buttonVariants } from '@/components/ui/button'
import { useCan } from '@/lib/access'
import { api, errorText, get } from '@/lib/api'
import { relative } from '@/lib/format'
import { useAction, useDebounce, useSelectedCollege } from '@/lib/hooks'
import type { Gap, GapPage, GapStatus } from '@/lib/types'
import { AnswerDrawer } from './answer'
import { UploadDrawer } from './upload'

const EMPTY: Record<GapStatus, [string, string]> = {
  OPEN: ['No open gaps', 'Questions the assistant cannot answer are collected here.'],
  ANSWERED: ['Nothing answered yet', 'Gaps you close with a document or an answer appear here.'],
  DISMISSED: ['Nothing dismissed', 'Questions you set aside appear here.']
}

const GapsPage = () => {
  const college_id = useSelectedCollege()
  const canEdit = useCan('DOCUMENTS', 'EDIT')
  const [status, setStatus] = useState<GapStatus>('OPEN')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [size, setSize] = useState(20)
  const [uploading, setUploading] = useState<Gap | null>(null)
  const [writing, setWriting] = useState<Gap | null>(null)
  const filters = { status, search: useDebounce(search), college_id }
  const filterKey = JSON.stringify(filters)
  const [lastKey, setLastKey] = useState(filterKey)
  if (lastKey !== filterKey) {
    setLastKey(filterKey)
    setPage(1)
  }
  const { data, error, isLoading, refetch } = useQuery({
    queryKey: ['gaps', filters, page, size],
    queryFn: () => get<GapPage>('/gaps', { ...filters, page, size }),
    placeholderData: keepPreviousData
  })
  const move = useAction(({ id, to }: { id: number; to: 'OPEN' | 'DISMISSED' }) =>
    api.patch(`/gaps/${id}`, { status: to })
  )
  const counts = data?.status_counts ?? {}
  return (
    <div className='animate-rise'>
      <PageHeader title='Knowledge gaps' />
      <p className='-mt-3 mb-5 max-w-2xl text-[13.5px] text-ink-muted'>
        Students asked these and the assistant had no answer. Add a document or write the answer,
        and the next student gets it.
      </p>
      <SectionBar>
        <Segmented<GapStatus>
          ariaLabel='Show'
          value={status}
          onChange={setStatus}
          options={[
            { value: 'OPEN', label: 'Open', count: counts.OPEN ?? 0 },
            { value: 'ANSWERED', label: 'Answered', count: counts.ANSWERED ?? 0 },
            { value: 'DISMISSED', label: 'Dismissed', count: counts.DISMISSED ?? 0 }
          ]}
        />
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder='Search questions'
          containerClassName='max-w-60'
        />
      </SectionBar>
      {error && !data ? (
        <ErrorState message={errorText(error)} onRetry={() => void refetch()} />
      ) : (
        <>
          <DataTable
            data={data?.items ?? []}
            isLoading={isLoading}
            keyExtractor={(g) => String(g.id)}
            empty={<EmptyState title={EMPTY[status][0]} message={EMPTY[status][1]} />}
            columns={[
              {
                header: 'Question',
                className: 'max-w-[440px] whitespace-normal font-medium',
                cell: (g) => <span className='line-clamp-2'>{g.question}</span>
              },
              { header: 'Asked', align: 'right', cell: (g) => `${g.times}×` },
              { header: 'Last asked', cell: (g) => relative(g.last_seen) },
              {
                header: 'College',
                className: 'max-w-[200px] truncate',
                cell: (g) => g.college_name ?? <span className='text-ink-muted'>None named</span>
              },
              {
                header: status === 'OPEN' ? '' : 'Closed by',
                cell: (g) => (
                  <span className='flex items-center justify-end gap-2 max-md:flex-wrap max-md:justify-start'>
                    {g.status !== 'OPEN' && (
                      <span className='mr-auto text-ink-muted'>{g.closed_by_name}</span>
                    )}
                    {g.document_id && g.status === 'ANSWERED' && (
                      <Link
                        to='/documents'
                        search={{ id: g.document_id } as never}
                        className={buttonVariants({ variant: 'outline', size: 'sm' })}
                      >
                        Open document
                      </Link>
                    )}
                    {canEdit && g.status === 'OPEN' && (
                      <>
                        <Button size='sm' variant='outline' onClick={() => setUploading(g)}>
                          <Upload /> Upload a document
                        </Button>
                        <Button size='sm' variant='outline' onClick={() => setWriting(g)}>
                          <PencilLine /> Write the answer
                        </Button>
                        <Button
                          size='sm'
                          variant='plain'
                          disabled={move.isPending}
                          onClick={() => move.mutate({ id: g.id, to: 'DISMISSED' })}
                        >
                          Dismiss
                        </Button>
                      </>
                    )}
                    {canEdit && g.status !== 'OPEN' && (
                      <Button
                        size='sm'
                        variant='plain'
                        disabled={move.isPending}
                        onClick={() => move.mutate({ id: g.id, to: 'OPEN' })}
                      >
                        Reopen
                      </Button>
                    )}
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
      {uploading && (
        <UploadDrawer initial={[]} gap={uploading} onClose={() => setUploading(null)} />
      )}
      {writing && (
        <AnswerDrawer
          question={writing.question}
          collegeId={writing.college_id}
          gapId={writing.id}
          onClose={() => setWriting(null)}
        />
      )}
    </div>
  )
}

export default GapsPage
