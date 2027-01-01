import { useNavigate } from '@tanstack/react-router'
import { useQuery } from '@tanstack/react-query'
import { Bell } from 'lucide-react'
import { Popover, PopoverClose, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { api, get } from '@/lib/api'
import { relative } from '@/lib/format'
import { useAction } from '@/lib/hooks'
import type { Notification, NotificationList } from '@/lib/types'
import { cn } from '@/lib/utils'

export const NotificationBell = () => {
  const navigate = useNavigate()
  const { data } = useQuery({
    queryKey: ['notifications'],
    queryFn: () => get<NotificationList>('/notifications'),
    refetchInterval: 30_000
  })
  const read = useAction((id?: number) =>
    api.post('/notifications/read', null, { params: id ? { id } : {} })
  )
  const unread = data?.unread ?? 0
  const items = data?.items ?? []
  const open = (n: Notification) => {
    if (!n.read_at) read.mutate(n.id)
    void navigate({
      to: n.module === 'DOCUMENTS' ? '/documents' : '/escalations',
      search: (n.target_id ? { id: n.target_id } : {}) as never
    })
  }
  return (
    <Popover>
      <PopoverTrigger
        aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'}
        className='relative flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-full text-ink-faint hover:bg-hover hover:text-ink'
      >
        <Bell className='h-4 w-4' />
        {unread > 0 && (
          <span className='absolute -top-0.5 -right-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-brand px-1 text-[10px] font-semibold text-white'>
            {unread > 9 ? '9+' : unread}
          </span>
        )}
      </PopoverTrigger>
      <PopoverContent side='bottom' align='start' className='w-88 max-w-[90vw] p-2'>
        <div className='flex items-center justify-between px-3 py-2'>
          <p className='text-[13.5px] font-semibold'>Notifications</p>
          {unread > 0 && (
            <button
              type='button'
              className='cursor-pointer text-[12px] font-medium text-brand-ink hover:underline'
              onClick={() => read.mutate(undefined)}
            >
              Mark all as read
            </button>
          )}
        </div>
        {items.length === 0 ? (
          <p className='px-3 pt-1 pb-4 text-[13px] text-ink-muted'>
            New and late questions appear here.
          </p>
        ) : (
          <ul className='max-h-96 overflow-y-auto'>
            {items.map((n) => (
              <li key={n.id}>
                <PopoverClose
                  onClick={() => open(n)}
                  className='flex w-full cursor-pointer gap-2.5 rounded-2xl px-3 py-2.5 text-left hover:bg-hover'
                >
                  <span
                    className={cn(
                      'mt-1.5 size-2 shrink-0 rounded-full',
                      n.read_at ? 'bg-transparent' : 'bg-brand'
                    )}
                  />
                  <span className='min-w-0 flex-1'>
                    <span className={cn('block text-[13px]', !n.read_at && 'font-semibold')}>
                      {n.title}
                      {!n.read_at && <span className='sr-only'>, unread</span>}
                    </span>
                    <span className='line-clamp-2 text-[12px] text-ink-muted'>{n.body}</span>
                    <span className='text-[11.5px] text-ink-muted'>{relative(n.created_at)}</span>
                  </span>
                </PopoverClose>
              </li>
            ))}
          </ul>
        )}
      </PopoverContent>
    </Popover>
  )
}
