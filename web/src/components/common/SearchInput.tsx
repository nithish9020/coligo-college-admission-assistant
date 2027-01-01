import React from 'react'
import { Search, X } from 'lucide-react'
import { cn } from '@/lib/utils'
import { IconButton } from './IconButton'

export type SearchInputProps = Omit<React.InputHTMLAttributes<HTMLInputElement>, 'onChange'> & {
  value: string
  onChange: (value: string) => void
  placeholder?: string
  containerClassName?: string
  className?: string
  onClear?: () => void
  ref?: React.Ref<HTMLInputElement>
}

export const SearchInput: React.FC<SearchInputProps> = ({
  value,
  onChange,
  placeholder = 'Search...',
  containerClassName,
  className,
  onClear,
  ...props
}) => {
  const handleClear = () => {
    onChange('')
    onClear?.()
  }

  return (
    <div className={cn('relative flex items-center w-full max-w-sm', containerClassName)}>
      <Search className='absolute left-3.5 h-4 w-4 text-ink-faint pointer-events-none' />
      <input
        type='text'
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className={cn(
          'h-10 w-full rounded-full border border-hairline bg-white pl-10 pr-9 text-[13px] text-ink placeholder:text-ink-faint transition-all hover:border-hairline-strong focus:border-brand focus:outline-none focus:ring-4 focus:ring-brand/12',
          className
        )}
        {...props}
      />
      {value && (
        <IconButton
          icon={<X className='h-3.5 w-3.5' />}
          onClick={handleClear}
          aria-label='Clear search'
          className='absolute right-2 h-6 w-6 p-0.5 text-ink-faint hover:text-ink hover:bg-hover transition-colors'
        />
      )}
    </div>
  )
}
