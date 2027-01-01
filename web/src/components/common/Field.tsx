import { useId, type ComponentProps, type ReactNode } from 'react'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

type Shared = { label: string; hint?: ReactNode; error?: string; className?: string }

const Shell = ({
  id,
  label,
  hint,
  error,
  className,
  children
}: Shared & { id: string; children: ReactNode }) => (
  <div className={className}>
    <label htmlFor={id} className='mb-1.5 block text-[12.5px] font-semibold text-ink/80'>
      {label}
    </label>
    {children}
    {error ? (
      <p className='mt-1 text-[11.5px] text-fail'>{error}</p>
    ) : (
      hint && <p className='mt-1 text-[11.5px] text-ink-faint'>{hint}</p>
    )}
  </div>
)

/** A labelled text, number or date input. */
export const Field = ({
  label,
  hint,
  error,
  className,
  ...props
}: Shared & Omit<ComponentProps<'input'>, 'className'>) => {
  const id = useId()
  return (
    <Shell {...{ id, label, hint, error, className }}>
      <Input
        id={id}
        aria-invalid={Boolean(error)}
        className={cn(error && 'border-fail')}
        {...props}
      />
    </Shell>
  )
}

export const TextArea = ({
  label,
  hint,
  error,
  className,
  ...props
}: Shared & Omit<ComponentProps<'textarea'>, 'className'>) => {
  const id = useId()
  return (
    <Shell {...{ id, label, hint, error, className }}>
      <textarea
        id={id}
        rows={3}
        className='w-full rounded-3xl border border-hairline bg-subtle px-4 py-3 text-sm text-ink transition-all outline-none placeholder:text-ink-faint hover:border-hairline-strong focus-visible:border-brand focus-visible:bg-canvas focus-visible:ring-4 focus-visible:ring-brand/12'
        {...props}
      />
    </Shell>
  )
}
