import * as React from 'react'
import { Dialog as DialogPrimitive } from '@base-ui/react/dialog'
import { cn } from '@/lib/utils'

import { Button } from '@/components/ui/button'
import { XIcon } from 'lucide-react'

function Dialog({ ...props }: DialogPrimitive.Root.Props) {
  return <DialogPrimitive.Root data-slot='dialog' {...props} />
}

function DialogTrigger({ ...props }: DialogPrimitive.Trigger.Props) {
  return <DialogPrimitive.Trigger data-slot='dialog-trigger' {...props} />
}

function DialogPortal({ ...props }: DialogPrimitive.Portal.Props) {
  return <DialogPrimitive.Portal data-slot='dialog-portal' {...props} />
}

function DialogClose({ ...props }: DialogPrimitive.Close.Props) {
  return <DialogPrimitive.Close data-slot='dialog-close' {...props} />
}

function DialogOverlay({ className, ...props }: DialogPrimitive.Backdrop.Props) {
  return (
    <DialogPrimitive.Backdrop
      data-slot='dialog-overlay'
      className={
        typeof className === 'function'
          ? (state) =>
              cn(
                'fixed inset-0 isolate z-50 bg-night/30 backdrop-blur-[3px] duration-150 data-open:animate-in data-open:fade-in-0 data-closed:animate-out data-closed:fade-out-0',
                className(state)
              )
          : cn(
              'fixed inset-0 isolate z-50 bg-night/30 backdrop-blur-[3px] duration-150 data-open:animate-in data-open:fade-in-0 data-closed:animate-out data-closed:fade-out-0',
              className
            )
      }
      {...props}
    />
  )
}

const DIALOG_VARIANT_CLASSES = {
  center:
    'top-1/2 left-1/2 w-full max-w-[calc(100%-2rem)] -translate-x-1/2 -translate-y-1/2 rounded-[30px] p-6 sm:max-w-sm data-open:slide-in-from-bottom-4 data-closed:slide-out-to-bottom-2',
  drawer:
    'top-3 right-3 bottom-3 w-[560px] max-w-[calc(100%-1.5rem)] overflow-hidden rounded-[30px] p-0 data-open:slide-in-from-right-10 data-closed:slide-out-to-right-10'
} as const

function DialogContent({
  className,
  children,
  showCloseButton = true,
  variant = 'center',
  ...props
}: DialogPrimitive.Popup.Props & {
  showCloseButton?: boolean
  variant?: keyof typeof DIALOG_VARIANT_CLASSES
}) {
  return (
    <DialogPortal>
      <DialogOverlay />
      <DialogPrimitive.Popup
        data-slot='dialog-content'
        className={
          typeof className === 'function'
            ? (state) =>
                cn(
                  'fixed z-50 flex flex-col border border-hairline bg-popover text-sm text-popover-foreground shadow-modal duration-200 outline-none data-open:animate-in data-open:fade-in-0 data-closed:animate-out data-closed:fade-out-0',
                  DIALOG_VARIANT_CLASSES[variant],
                  className(state)
                )
            : cn(
                'fixed z-50 flex flex-col border border-hairline bg-popover text-sm text-popover-foreground shadow-modal duration-200 outline-none data-open:animate-in data-open:fade-in-0 data-closed:animate-out data-closed:fade-out-0',
                DIALOG_VARIANT_CLASSES[variant],
                className
              )
        }
        {...props}
      >
        {children}
        {showCloseButton && (
          <DialogPrimitive.Close
            data-slot='dialog-close'
            render={
              <Button
                variant='secondary'
                className='absolute top-5 right-5 size-8 p-0 text-ink-muted'
                size='icon'
              />
            }
          >
            <XIcon className='size-4' />
            <span className='sr-only'>Close</span>
          </DialogPrimitive.Close>
        )}
      </DialogPrimitive.Popup>
    </DialogPortal>
  )
}

function DialogHeader({ className, ...props }: React.ComponentProps<'div'>) {
  return (
    <div data-slot='dialog-header' className={cn('flex flex-col gap-2', className)} {...props} />
  )
}

function DialogFooter({
  className,
  showCloseButton = false,
  children,
  ...props
}: React.ComponentProps<'div'> & {
  showCloseButton?: boolean
}) {
  return (
    <div
      data-slot='dialog-footer'
      className={cn(
        '-mx-6 -mb-6 mt-2 flex flex-col-reverse gap-2 rounded-b-3xl border-t border-hairline bg-subtle px-6 py-4 sm:flex-row sm:justify-end',
        className
      )}
      {...props}
    >
      {children}
      {showCloseButton && (
        <DialogPrimitive.Close render={<Button variant='outline' />}>Close</DialogPrimitive.Close>
      )}
    </div>
  )
}

function DialogTitle({ className, ...props }: DialogPrimitive.Title.Props) {
  return (
    <DialogPrimitive.Title
      data-slot='dialog-title'
      className={
        typeof className === 'function'
          ? (state) =>
              cn(
                'font-display text-[22px] leading-tight font-semibold tracking-tight text-ink',
                className(state)
              )
          : cn(
              'font-display text-[22px] leading-tight font-semibold tracking-tight text-ink',
              className
            )
      }
      {...props}
    />
  )
}

function DialogDescription({ className, ...props }: DialogPrimitive.Description.Props) {
  return (
    <DialogPrimitive.Description
      data-slot='dialog-description'
      className={
        typeof className === 'function'
          ? (state) =>
              cn(
                'text-sm text-muted-foreground *:[a]:underline *:[a]:underline-offset-3 *:[a]:hover:text-foreground',
                className(state)
              )
          : cn(
              'text-sm text-muted-foreground *:[a]:underline *:[a]:underline-offset-3 *:[a]:hover:text-foreground',
              className
            )
      }
      {...props}
    />
  )
}

export {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogOverlay,
  DialogPortal,
  DialogTitle,
  DialogTrigger
}
