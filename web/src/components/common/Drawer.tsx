import type { ReactNode } from 'react'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'

/** Side panel with a fixed title and footer and a scrolling body. */
export const Drawer = ({
  title,
  description,
  onClose,
  children,
  footer
}: {
  title: ReactNode
  description?: ReactNode
  onClose: () => void
  children: ReactNode
  footer?: ReactNode
}) => (
  <Dialog open onOpenChange={(open) => !open && onClose()}>
    <DialogContent variant='drawer'>
      <header className='border-b border-hairline-soft px-7 py-5 pr-16'>
        <DialogTitle className='text-[18px] break-words'>{title}</DialogTitle>
        {description && (
          <DialogDescription className='mt-1 text-[13px]'>{description}</DialogDescription>
        )}
      </header>
      <div className='min-h-0 flex-1 overflow-y-auto px-7 py-6'>{children}</div>
      {footer && (
        <footer className='flex flex-wrap items-center justify-end gap-2 border-t border-hairline-soft bg-subtle px-7 py-4'>
          {footer}
        </footer>
      )}
    </DialogContent>
  </Dialog>
)
