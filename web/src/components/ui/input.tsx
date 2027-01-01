import * as React from 'react'
import { cn } from '@/lib/utils'

export type InputProps = React.ComponentProps<'input'>

const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ className, type, ...props }, ref) => {
    return (
      <input
        type={type}
        ref={ref}
        data-slot='input'
        className={cn(
          'flex h-10 w-full rounded-2xl border border-hairline bg-subtle px-3.5 py-2 text-sm text-ink placeholder:text-ink-faint transition-all outline-none',
          'hover:border-hairline-strong focus-visible:border-brand focus-visible:bg-canvas focus-visible:ring-4 focus-visible:ring-brand/12',
          'disabled:cursor-not-allowed disabled:opacity-60 disabled:bg-hover',
          className
        )}
        {...props}
      />
    )
  }
)
Input.displayName = 'Input'

export { Input }
