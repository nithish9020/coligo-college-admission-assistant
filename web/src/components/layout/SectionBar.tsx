import React from 'react'
import { cn } from '@/lib/utils'

export type SectionBarProps = {
  /** Short machine-style facts (counts, sync time), set in t-caps. */
  meta?: React.ReactNode
  /** Search and filters, left-aligned after the meta. */
  children?: React.ReactNode
  /** Shown on the right; the page decides who may see them. */
  actions?: React.ReactNode
  className?: string
}

/** The one toolbar row under a page title: facts and filters left, actions right. */
export const SectionBar: React.FC<SectionBarProps> = ({ meta, children, actions, className }) => {
  return (
    <div
      className={cn('mb-4 flex min-h-9 flex-wrap items-center justify-between gap-3', className)}
    >
      <div className='flex min-w-0 flex-1 flex-wrap items-center gap-3'>
        {meta && <span className='t-caps'>{meta}</span>}
        {children}
      </div>
      {actions && <div className='flex shrink-0 items-center gap-2'>{actions}</div>}
    </div>
  )
}

export default SectionBar
