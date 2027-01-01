import * as React from 'react'
import { cn } from '@/lib/utils'

export type TableProps = React.HTMLAttributes<HTMLTableElement> & {
  className?: string
  containerClassName?: string
}

export function Table({ className, containerClassName, ...props }: TableProps) {
  return (
    <div
      data-slot='table-container'
      className={cn(
        'relative w-full overflow-auto rounded-[26px] border border-hairline-soft bg-white shadow-card',
        containerClassName
      )}
    >
      <table
        data-slot='table'
        className={cn('w-full text-left border-separate border-spacing-0 text-[13px]', className)}
        {...props}
      />
    </div>
  )
}

export type TableHeaderProps = React.HTMLAttributes<HTMLTableSectionElement> & {
  className?: string
}

export function TableHeader({ className, ...props }: TableHeaderProps) {
  return (
    <thead
      data-slot='table-header'
      className={cn('sticky top-0 z-10 bg-rail [&_th]:border-b [&_th]:border-hairline', className)}
      {...props}
    />
  )
}

export type TableBodyProps = React.HTMLAttributes<HTMLTableSectionElement> & {
  className?: string
}

export function TableBody({ className, ...props }: TableBodyProps) {
  return (
    <tbody
      data-slot='table-body'
      className={cn(
        'text-[13px] [&_tr:not(:last-child)_td]:border-b [&_tr:not(:last-child)_td]:border-dashed [&_tr:not(:last-child)_td]:border-hairline',
        className
      )}
      {...props}
    />
  )
}

export type TableFooterProps = React.HTMLAttributes<HTMLTableSectionElement> & {
  className?: string
}

export function TableFooter({ className, ...props }: TableFooterProps) {
  return (
    <tfoot
      data-slot='table-footer'
      className={cn('border-t border-hairline bg-rail font-medium', className)}
      {...props}
    />
  )
}

export type TableRowProps = React.HTMLAttributes<HTMLTableRowElement> & {
  className?: string
}

export function TableRow({ className, ...props }: TableRowProps) {
  return (
    <tr
      data-slot='table-row'
      className={cn('hover:bg-hover transition-colors group', className)}
      {...props}
    />
  )
}

export type TableHeadProps = React.ThHTMLAttributes<HTMLTableCellElement> & {
  className?: string
}

export function TableHead({ className, ...props }: TableHeadProps) {
  return (
    <th
      data-slot='table-head'
      className={cn(
        't-caps h-10 px-5 text-left align-middle font-medium whitespace-nowrap',
        className
      )}
      {...props}
    />
  )
}

export type TableCellProps = React.TdHTMLAttributes<HTMLTableCellElement> & {
  className?: string
}

export function TableCell({ className, ...props }: TableCellProps) {
  return (
    <td
      data-slot='table-cell'
      className={cn('py-3 px-5 align-middle whitespace-nowrap text-ink', className)}
      {...props}
    />
  )
}

export type TableCaptionProps = React.HTMLAttributes<HTMLTableCaptionElement> & {
  className?: string
}

export function TableCaption({ className, ...props }: TableCaptionProps) {
  return (
    <caption
      data-slot='table-caption'
      className={cn('mt-4 text-xs text-ink-muted', className)}
      {...props}
    />
  )
}
