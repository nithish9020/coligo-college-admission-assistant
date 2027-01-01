import React from 'react'
import { cn } from '@/lib/utils'

export type StatusTone = 'pass' | 'warn' | 'fail' | 'info' | 'neutral'

/** Every state gets a tinted box in its colour: green good, amber or red to act, blue in progress. */
const TONE_BOX: Record<StatusTone, string> = {
  pass: 'bg-pass-soft px-2.5 text-pass',
  warn: 'bg-warn-soft px-2.5 text-warn',
  fail: 'bg-fail-soft px-2.5 text-fail',
  info: 'bg-brand-soft px-2.5 text-brand-ink',
  neutral: 'bg-hover px-2.5 text-ink-muted'
}

const TONE_DOT: Record<StatusTone, string> = {
  pass: 'bg-pass',
  warn: 'bg-warn',
  fail: 'bg-fail',
  info: 'bg-brand',
  neutral: 'bg-ink-faint'
}

export type StatusBadgeProps = {
  label: string
  tone: StatusTone
  pulse?: boolean
  className?: string
}

/** Status with a round dot. */
export const StatusBadge: React.FC<StatusBadgeProps> = ({ label, tone, pulse, className }) => (
  <span
    className={cn(
      't-caps inline-flex h-6 w-fit rounded-full items-center gap-1.5 whitespace-nowrap',
      TONE_BOX[tone],
      className
    )}
  >
    <span
      className={cn('h-1.5 w-1.5 shrink-0 rounded-full', TONE_DOT[tone], pulse && 'animate-pulse')}
    />
    <span className='text-current'>{label}</span>
  </span>
)

export default StatusBadge
