import { cn } from '@/lib/utils'

export type SegmentedOption<T extends string | number> = {
  value: T
  label: string
  count?: number
}

export type SegmentedProps<T extends string | number> = {
  options: SegmentedOption<T>[]
  value: T
  onChange: (value: T) => void
  ariaLabel: string
  className?: string
}

/** The one tab/toggle control used across screens. */
export function Segmented<T extends string | number>({
  options,
  value,
  onChange,
  ariaLabel,
  className
}: SegmentedProps<T>) {
  return (
    <div
      role='tablist'
      aria-label={ariaLabel}
      className={cn(
        'no-scrollbar inline-flex h-9 w-fit max-w-full items-center overflow-x-auto gap-0.5 rounded-full border border-hairline-soft bg-canvas p-1 shadow-card',
        className
      )}
    >
      {options.map((option) => {
        const isActive = option.value === value
        return (
          <button
            key={String(option.value)}
            type='button'
            role='tab'
            aria-selected={isActive}
            onClick={() => onChange(option.value)}
            className={cn(
              'inline-flex h-full shrink-0 cursor-pointer items-center gap-1.5 rounded-full px-3.5 whitespace-nowrap text-[12.5px] font-medium transition-colors',
              isActive ? 'bg-brand text-white' : 'text-ink-muted hover:bg-hover hover:text-ink'
            )}
          >
            {option.label}
            {option.count !== undefined && (
              <span className={cn('text-[11px]', isActive ? 'text-white/70' : 'text-ink-faint')}>
                {option.count}
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}

export default Segmented
