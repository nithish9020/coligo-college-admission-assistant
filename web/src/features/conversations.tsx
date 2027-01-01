import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Globe, Smartphone } from 'lucide-react'
import { ChatLog } from '@/components/common/ChatLog'
import { DataTable } from '@/components/common/DataTable'
import { Drawer } from '@/components/common/Drawer'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorState } from '@/components/common/ErrorState'
import { Pagination } from '@/components/common/Pagination'
import { SearchInput } from '@/components/common/SearchInput'
import { Segmented } from '@/components/common/Segmented'
import { PageHeader } from '@/components/layout/PageHeader'
import { SectionBar } from '@/components/layout/SectionBar'
import { errorText, get } from '@/lib/api'
import { relative } from '@/lib/format'
import { useDebounce, useSelectedCollege } from '@/lib/hooks'
import type { Conversation, ConversationDetail, Page } from '@/lib/types'

const Transcript = ({ id, onClose }: { id: number; onClose: () => void }) => {
  const { data, error } = useQuery({
    queryKey: ['conversation', id],
    queryFn: () => get<ConversationDetail>(`/conversations/${id}`)
  })
  return (
    <Drawer
      title={data?.student ?? 'Conversation'}
      description={
        data && `${data.college_name ?? 'No college named'} · ${data.message_count} messages`
      }
      onClose={onClose}
    >
      {error && <ErrorState message={errorText(error)} />}
      {data && <ChatLog turns={data.messages} />}
    </Drawer>
  )
}

const ConversationsPage = () => {
  const college_id = useSelectedCollege()
  const [channel, setChannel] = useState('')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [openId, setOpenId] = useState<number | null>(null)
  const size = 20
  const filters = { channel, search: useDebounce(search), college_id }
  const filterKey = JSON.stringify(filters)
  const [lastKey, setLastKey] = useState(filterKey)
  if (lastKey !== filterKey) {
    setLastKey(filterKey)
    setPage(1)
  }
  const { data, error, isLoading, refetch } = useQuery({
    queryKey: ['conversations', filters, page],
    queryFn: () => get<Page<Conversation>>('/conversations', { ...filters, page, size }),
    placeholderData: keepPreviousData,
    refetchInterval: 30_000
  })
  return (
    <div className='animate-rise'>
      <PageHeader title='Conversations' />
      <SectionBar>
        <Segmented
          ariaLabel='Channel'
          value={channel}
          onChange={setChannel}
          options={[
            { value: '', label: 'All' },
            { value: 'whatsapp', label: 'WhatsApp' },
            { value: 'web', label: 'Web' }
          ]}
        />
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder='Search messages'
          containerClassName='max-w-72'
        />
      </SectionBar>
      {error && !data ? (
        <ErrorState message={errorText(error)} onRetry={() => void refetch()} />
      ) : (
        <>
          <DataTable
            data={data?.items ?? []}
            isLoading={isLoading}
            keyExtractor={(c) => String(c.id)}
            onRowClick={(c) => setOpenId(c.id)}
            empty={
              <EmptyState
                title='No conversations'
                message='A chat appears here once the student names one of your colleges.'
              />
            }
            columns={[
              {
                header: 'Student',
                cell: (c) => (
                  <button type='button' className='flex cursor-pointer items-center gap-2'>
                    {c.channel === 'whatsapp' ? (
                      <Smartphone className='h-4 w-4 text-ink-faint' />
                    ) : (
                      <Globe className='h-4 w-4 text-ink-faint' />
                    )}
                    <span className='font-medium'>{c.student}</span>
                  </button>
                )
              },
              {
                header: 'College',
                className: 'max-w-[220px] truncate',
                cell: (c) => c.college_name ?? <span className='text-ink-muted'>None named</span>
              },
              {
                header: 'Last message',
                className: 'max-w-[420px] truncate text-ink-muted',
                cell: (c) => c.last_message
              },
              { header: 'Messages', align: 'right', cell: (c) => c.message_count },
              { header: 'Active', cell: (c) => relative(c.last_message_at) }
            ]}
          />
          <Pagination
            currentPage={page}
            pageSize={size}
            totalItems={data?.total ?? 0}
            totalPages={Math.max(1, Math.ceil((data?.total ?? 0) / size))}
            onPageChange={setPage}
          />
        </>
      )}
      {openId !== null && <Transcript id={openId} onClose={() => setOpenId(null)} />}
    </div>
  )
}

export default ConversationsPage
