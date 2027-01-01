import React from 'react'
import { cn } from '@/lib/utils'

export type EmptyStateProps = {
  title?: string
  message?: string
  action?: React.ReactNode
  className?: string
}

export const EmptyState: React.FC<EmptyStateProps> = ({
  title = 'No results found',
  message = 'Try adjusting your search or filter criteria.',
  action,
  className
}) => {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center rounded-[26px] border border-dashed border-hairline-strong bg-canvas/70 px-8 py-14 text-center',
        className
      )}
    >
      <h3 className='t-title'>{title}</h3>
      {message && <p className='mt-1 max-w-sm text-[13px] text-ink-muted'>{message}</p>}
      {action && <div className='mt-5'>{action}</div>}
    </div>
  )
}
