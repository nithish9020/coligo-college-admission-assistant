import React from 'react'
import { CloudOff, RotateCw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

export type ErrorStateProps = {
  title?: string
  message?: string
  onRetry?: () => void
  className?: string
}

export const ERROR_STATE_TEXT = {
  RETRY: 'Retry'
} as const

export const ErrorState: React.FC<ErrorStateProps> = ({
  title = 'Something went wrong',
  message = 'We encountered an error while loading the data.',
  onRetry,
  className
}) => {
  return (
    <div
      className={cn(
        'flex items-start gap-3 rounded-3xl border border-fail-border bg-canvas px-5 py-4 text-left',
        className
      )}
    >
      <CloudOff className='mt-0.5 h-4 w-4 shrink-0 text-fail' />
      <div className='min-w-0 flex-1'>
        <h3 className='t-title'>{title}</h3>
        <p className='mt-0.5 max-w-lg text-[13px] text-ink-muted'>{message}</p>
        {onRetry && (
          <Button type='button' size='sm' variant='outline' onClick={onRetry} className='mt-3'>
            <RotateCw className='h-3.5 w-3.5' />
            <span>{ERROR_STATE_TEXT.RETRY}</span>
          </Button>
        )}
      </div>
    </div>
  )
}
