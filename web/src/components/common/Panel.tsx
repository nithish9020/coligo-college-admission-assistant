import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

/** A titled card. */
export const Panel = ({
  title,
  hint,
  action,
  children,
  className
}: {
  title: string
  hint?: ReactNode
  action?: ReactNode
  children: ReactNode
  className?: string
}) => (
  <section className={cn('surface min-w-0 px-6 py-5', className)}>
    <div className='mb-4 flex flex-wrap items-start justify-between gap-3'>
      <div className='min-w-0'>
        <h2 className='t-title'>{title}</h2>
        {hint && <p className='text-[12px] text-ink-muted'>{hint}</p>}
      </div>
      {action}
    </div>
    {children}
  </section>
)
