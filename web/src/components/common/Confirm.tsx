import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'

export const Confirm = ({
  title,
  message,
  action,
  busy,
  onConfirm,
  onClose
}: {
  title: string
  message: string
  action: string
  busy: boolean
  onConfirm: () => void
  onClose: () => void
}) => (
  <Dialog open onOpenChange={(open) => !open && onClose()}>
    <DialogContent showCloseButton={false} className='gap-2 sm:max-w-md'>
      <DialogTitle className='text-[18px]'>{title}</DialogTitle>
      <DialogDescription>{message}</DialogDescription>
      <div className='mt-4 flex justify-end gap-2'>
        <Button variant='plain' onClick={onClose}>
          Cancel
        </Button>
        <Button variant='destructive' disabled={busy} onClick={onConfirm}>
          {action}
        </Button>
      </div>
    </DialogContent>
  </Dialog>
)
