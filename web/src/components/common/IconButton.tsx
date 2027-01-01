import React from 'react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

export type IconButtonProps = {
  icon: React.ReactNode
  title?: string
  'aria-label'?: string
  className?: string
  disabled?: boolean
  onClick?: (event: React.MouseEvent<HTMLButtonElement>) => void
}

export const IconButton: React.FC<IconButtonProps> = ({
  icon,
  title,
  'aria-label': ariaLabel,
  className,
  disabled,
  onClick
}) => {
  return (
    <Button
      type='button'
      variant='ghost'
      size='icon'
      title={title}
      aria-label={ariaLabel || title}
      disabled={disabled}
      onClick={onClick}
      className={cn(
        'h-8 w-8 text-ink-faint transition-colors hover:bg-brand-soft hover:text-brand',
        className
      )}
    >
      {icon}
    </Button>
  )
}
