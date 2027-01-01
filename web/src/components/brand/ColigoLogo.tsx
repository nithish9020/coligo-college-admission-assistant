import { cn } from '@/lib/utils'

export const ColigoMark = ({ className }: { className?: string }) => (
  <svg viewBox='0 0 24 24' className={cn('h-7 w-7 shrink-0', className)} aria-hidden>
    <rect width='24' height='24' rx='7.5' fill='var(--c-brand)' />
    <path
      d='M16.6 8.6a5.6 5.6 0 1 0 0 6.8'
      fill='none'
      stroke='#fff'
      strokeWidth='2.6'
      strokeLinecap='round'
    />
    <circle cx='16.9' cy='12' r='1.5' fill='#fff' />
  </svg>
)

export const ColigoLogo = ({ compact }: { compact?: boolean }) => (
  <span className='inline-flex items-center gap-2.5' role='img' aria-label='Coligo'>
    <ColigoMark />
    {!compact && (
      <span className='text-[17px] leading-none font-semibold tracking-[-0.02em] text-ink'>
        Coligo
      </span>
    )}
  </span>
)
