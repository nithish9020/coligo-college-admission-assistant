import { Button as ButtonPrimitive } from '@base-ui/react/button'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const buttonVariants = cva(
  "group/button inline-flex shrink-0 items-center justify-center gap-1.5 rounded-full border border-transparent bg-clip-padding text-sm font-medium whitespace-nowrap transition-colors duration-100 outline-none select-none focus-visible:ring-2 focus-visible:ring-link focus-visible:ring-offset-1 disabled:pointer-events-none disabled:opacity-45 aria-invalid:border-destructive aria-invalid:ring-2 aria-invalid:ring-destructive/20 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4 cursor-pointer",
  {
    variants: {
      variant: {
        default:
          'bg-brand text-white shadow-[0_6px_16px_-6px_var(--c-brand-ring)] hover:bg-brand-hover active:bg-brand-ink',
        brand:
          'bg-brand text-white hover:bg-brand-hover active:bg-brand-ink disabled:bg-hairline disabled:text-ink-faint disabled:shadow-none disabled:cursor-not-allowed',
        outline:
          'border-brand/25 bg-brand-soft text-brand-ink hover:border-brand/45 hover:bg-brand/15 aria-expanded:bg-brand/15 aria-expanded:text-brand-ink',
        plain:
          'border-hairline-strong bg-canvas text-ink hover:border-ink/30 hover:bg-hover aria-expanded:bg-hover aria-expanded:text-ink',
        success: 'border-pass/25 bg-pass-soft text-pass hover:border-pass/45 hover:bg-pass/15',
        caution: 'border-warn-border bg-warn-soft text-warn hover:border-warn/50 hover:bg-warn/15',
        danger: 'border-fail-border bg-fail-soft text-fail hover:border-fail/50 hover:bg-fail/15',
        secondary:
          'bg-hover text-ink hover:bg-hairline aria-expanded:bg-hairline aria-expanded:text-ink',
        ghost:
          'text-ink-muted hover:bg-hover hover:text-ink aria-expanded:bg-hover aria-expanded:text-ink',
        positive: 'bg-pass text-white hover:bg-pass/90 focus-visible:ring-pass/30',
        destructive: 'bg-fail text-white hover:bg-fail/90 focus-visible:ring-fail/30',
        link: 'text-link underline-offset-4 hover:underline'
      },
      size: {
        default: 'h-9 px-4 text-[13.5px]',
        sm: 'h-8 px-3 text-[12.5px]',
        lg: 'h-11 px-6 text-[14px]',
        icon: 'size-9',
        'icon-sm': 'size-8'
      }
    },
    defaultVariants: {
      variant: 'default',
      size: 'default'
    }
  }
)

export type ButtonProps = ButtonPrimitive.Props & VariantProps<typeof buttonVariants>

function Button({ className, variant = 'default', size = 'default', ...props }: ButtonProps) {
  return (
    <ButtonPrimitive
      data-slot='button'
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Button, buttonVariants }
