import React from 'react'
import { cn } from '@/lib/utils'

export type PageHeaderProps = {
  title: React.ReactNode
  /** Short machine-style facts after the title, e.g. a count. */
  meta?: React.ReactNode
  /** Leading control such as a back link. */
  leading?: React.ReactNode
  /** At most one primary action, plus secondary buttons. */
  actions?: React.ReactNode
  className?: string
}

/** The one page header used on every screen: title, optional meta, actions on the right. */
export const PageHeader: React.FC<PageHeaderProps> = ({
  title,
  meta,
  leading,
  actions,
  className
}) => (
  <header
    className={cn('mb-6 flex min-h-9 flex-wrap items-center justify-between gap-3', className)}
  >
    <div className='flex min-w-0 items-center gap-3'>
      {leading}
      <h1 className='t-display truncate'>{title}</h1>
      {meta && <span className='t-caps'>{meta}</span>}
    </div>
    {actions && <div className='flex max-w-full flex-wrap items-center gap-2'>{actions}</div>}
  </header>
)

export default PageHeader
