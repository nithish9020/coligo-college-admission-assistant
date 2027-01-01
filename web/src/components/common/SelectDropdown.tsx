import React, { useState, useRef, useEffect } from 'react'
import { ChevronDown, Loader2, Search } from 'lucide-react'
import { cn } from '@/lib/utils'
import { useDebounce } from '@/lib/hooks'

const SELECT_DROPDOWN_TEXT = {
  DEFAULT_SEARCH_PLACEHOLDER: 'Search…',
  DEFAULT_PLACEHOLDER: 'Select',
  NO_OPTIONS: 'Nothing found'
}

export type SelectOption<T extends string = string> = {
  value: T
  label: string
}

export type SelectDropdownProps<T extends string = string> = {
  disabled?: boolean
  dropUp?: boolean
  fullWidth?: boolean
  hasMore?: boolean
  isLoadingMore?: boolean
  searchable?: boolean
  value: T
  className?: string
  containerClassName?: string
  error?: string
  id?: string
  label?: string
  labelPosition?: 'top' | 'left'
  placeholder?: string
  searchPlaceholder?: string
  options: SelectOption<T>[]
  onChange: (value: T) => void
  onLoadMore?: () => void
  onSearchChange?: (term: string) => void
}

export function SelectDropdown<T extends string = string>({
  value,
  options,
  onChange,
  disabled = false,
  fullWidth = false,
  className,
  containerClassName,
  error,
  id,
  label,
  labelPosition = 'left',
  placeholder,
  hasMore = false,
  isLoadingMore = false,
  onLoadMore,
  searchable = false,
  searchPlaceholder = SELECT_DROPDOWN_TEXT.DEFAULT_SEARCH_PLACEHOLDER,
  dropUp = false,
  onSearchChange
}: SelectDropdownProps<T>) {
  const [isOpen, setIsOpen] = useState(false)
  const [searchTerm, setSearchTerm] = useState('')
  const debouncedSearchTerm = useDebounce(searchTerm, 300)
  const containerRef = useRef<HTMLDivElement>(null)
  const isTopLabel = labelPosition === 'top'

  const selectedOption = options.find((opt) => opt.value === value)
  const displayLabel = selectedOption
    ? selectedOption.label.trim()
    : placeholder || SELECT_DROPDOWN_TEXT.DEFAULT_PLACEHOLDER

  useEffect(() => {
    if (onSearchChange) {
      onSearchChange(debouncedSearchTerm)
    }
  }, [debouncedSearchTerm, onSearchChange])

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setIsOpen(false)
        setSearchTerm('')
      }
    }

    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside)
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside)
    }
  }, [isOpen])

  const handleScroll = (e: React.UIEvent<HTMLDivElement>) => {
    if (!onLoadMore || !hasMore || isLoadingMore) {
      return
    }
    const { scrollTop, scrollHeight, clientHeight } = e.currentTarget
    if (scrollTop + clientHeight >= scrollHeight - 20) {
      onLoadMore()
    }
  }

  const handleSelect = (val: T) => {
    onChange(val)
    setIsOpen(false)
    setSearchTerm('')
  }

  const filteredOptions = onSearchChange
    ? options
    : debouncedSearchTerm.trim()
      ? options.filter((opt) =>
          opt.label.toLowerCase().includes(debouncedSearchTerm.toLowerCase().trim())
        )
      : options

  return (
    <div
      ref={containerRef}
      className={cn(
        'relative',
        isTopLabel ? 'flex flex-col gap-1.5 w-full' : 'flex items-center gap-1.5',
        fullWidth && 'w-full',
        containerClassName
      )}
    >
      {label && (
        <label
          htmlFor={id}
          className={cn(
            isTopLabel
              ? 'block text-[12.5px] font-semibold text-ink/80'
              : 'text-xs text-ink-muted font-semibold whitespace-nowrap'
          )}
        >
          {label}
        </label>
      )}
      <div className='relative inline-flex items-center w-full min-w-[130px]'>
        <button
          type='button'
          id={id}
          disabled={disabled}
          title={displayLabel}
          onClick={() => {
            if (!disabled) {
              setIsOpen((prev) => {
                if (prev) {
                  setSearchTerm('')
                }
                return !prev
              })
            }
          }}
          className={cn(
            'flex h-9 w-full items-center justify-between rounded-full border bg-white pl-4 pr-9 py-1.5 text-[13px] font-semibold text-ink transition-all outline-hidden cursor-pointer text-left',
            error
              ? 'border-fail focus:border-fail focus:ring-4 focus:ring-fail/15'
              : 'border-hairline hover:border-hairline-strong focus:border-brand focus:ring-4 focus:ring-brand/12',
            disabled && 'cursor-not-allowed opacity-60 bg-hover',
            className
          )}
        >
          <span className={cn('truncate', !selectedOption && 'text-ink-faint font-medium')}>
            {displayLabel}
          </span>
          <ChevronDown
            className={cn(
              'pointer-events-none absolute right-3.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-faint transition-transform duration-200',
              isOpen && 'rotate-180'
            )}
          />
        </button>

        {isOpen && (
          <div
            onScroll={handleScroll}
            className={cn(
              'absolute left-0 min-w-full w-max max-w-[320px] max-h-64 overflow-y-auto rounded-3xl border border-hairline bg-white shadow-pop z-50 p-1.5 animate-in fade-in-0 zoom-in-95',
              dropUp ? 'bottom-full mb-2' : 'top-full mt-2'
            )}
          >
            {searchable && (
              <div className='sticky -top-1.5 z-10 -mx-1.5 -mt-1.5 mb-1 bg-white px-2 py-2 border-b border-hairline'>
                <div className='relative flex items-center'>
                  <Search className='absolute left-2.5 h-3.5 w-3.5 text-ink-faint pointer-events-none' />
                  <input
                    type='text'
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                    placeholder={searchPlaceholder}
                    className='w-full pl-8 pr-2 py-1.5 text-xs rounded-full bg-subtle border border-hairline outline-hidden focus:border-brand focus:ring-2 focus:ring-brand/15 text-ink placeholder:text-ink-faint'
                    onClick={(e) => e.stopPropagation()}
                    autoFocus
                  />
                </div>
              </div>
            )}
            {placeholder && !searchTerm && (
              <button
                type='button'
                onClick={() => handleSelect('' as T)}
                className={cn(
                  'w-full rounded-2xl px-3 py-2 text-left text-xs font-medium text-ink-faint hover:bg-hover transition-colors',
                  value === '' && 'bg-brand-soft text-brand-ink'
                )}
              >
                {placeholder}
              </button>
            )}
            {filteredOptions.length === 0 ? (
              <div className='px-3 py-3 text-xs text-ink-faint text-center'>
                {SELECT_DROPDOWN_TEXT.NO_OPTIONS}
              </div>
            ) : (
              filteredOptions.map((opt, index) => {
                const isSelected = opt.value === value
                return (
                  <button
                    key={`${opt.value}-${index}`}
                    type='button'
                    title={opt.label}
                    onClick={() => handleSelect(opt.value)}
                    className={cn(
                      'w-full rounded-2xl px-3 py-2 text-left text-[13px] font-medium text-ink hover:bg-hover transition-colors flex items-center justify-between gap-2',
                      isSelected && 'bg-brand-soft text-brand-ink font-semibold'
                    )}
                  >
                    <span className='truncate'>{opt.label}</span>
                  </button>
                )
              })
            )}
            {isLoadingMore && (
              <div className='flex items-center justify-center py-2 text-ink-faint'>
                <Loader2 className='h-3.5 w-3.5 animate-spin text-brand' />
              </div>
            )}
          </div>
        )}
      </div>
      {error && <p className='text-[11px] font-medium text-fail mt-0.5'>{error}</p>}
    </div>
  )
}
