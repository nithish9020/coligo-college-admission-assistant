import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { api } from '@/lib/api'
import { useAction } from '@/lib/hooks'
import type { Extraction } from '@/lib/types'

const LEVELS = ['UG', 'PG', 'Diploma', 'PhD']

/** Details read from a document. Only what the person ticks is saved. */
export const ReviewExtraction = ({
  collegeId,
  collegeName,
  found,
  onClose
}: {
  collegeId: number
  collegeName: string
  found: Extraction
  onClose: () => void
}) => {
  const profile = Object.entries(found.college_profile).filter(([, v]) => v !== null && v !== '')
  const groups = [
    {
      title: 'College details',
      items: profile.map(([k, v]) => ({
        id: `p:${k}`,
        label: k.replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase()),
        detail: String(v)
      }))
    },
    {
      title: 'Programmes',
      items: found.courses.map((c, i) => ({
        id: `c:${i}`,
        label: c.course_name,
        detail: [c.program_level, c.duration, c.intake_capacity && `${c.intake_capacity} seats`]
          .filter(Boolean)
          .join(' · ')
      }))
    },
    {
      title: 'Facilities',
      items: found.facilities.map((f, i) => ({
        id: `f:${i}`,
        label: f.name,
        detail: f.description ?? ''
      }))
    }
  ].filter((g) => g.items.length)
  const [ticked, setTicked] = useState(
    () => new Set(groups.flatMap((g) => g.items.map((i) => i.id)))
  )
  const save = useAction(
    () =>
      api.post(`/colleges/${collegeId}/apply-extraction`, {
        college_profile: Object.fromEntries(profile.filter(([k]) => ticked.has(`p:${k}`))),
        courses: found.courses
          .filter((_, i) => ticked.has(`c:${i}`))
          .map((c) => ({
            ...c,
            program_level: LEVELS.includes(c.program_level ?? '') ? c.program_level : 'UG',
            status: 'draft'
          })),
        facilities: found.facilities.filter((_, i) => ticked.has(`f:${i}`))
      }),
    { done: 'College details saved', then: onClose }
  )
  const toggle = (id: string) => {
    const next = new Set(ticked)
    if (!next.delete(id)) next.add(id)
    setTicked(next)
  }
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className='max-h-[85vh] gap-3 sm:max-w-xl'>
        <DialogTitle className='pr-10 text-[18px]'>Found in this document</DialogTitle>
        <DialogDescription>
          Read by AI, so check each line. Ticked items are saved to {collegeName}; programmes start
          as drafts.
        </DialogDescription>
        <div className='min-h-0 flex-1 space-y-4 overflow-y-auto'>
          {groups.length === 0 && <p className='py-6 text-center'>Nothing was found.</p>}
          {groups.map((g) => (
            <fieldset key={g.title}>
              <legend className='t-title mb-1.5'>{g.title}</legend>
              {g.items.map((item) => (
                <label
                  key={item.id}
                  className='flex cursor-pointer gap-3 rounded-2xl px-3 py-2 hover:bg-hover'
                >
                  <input
                    type='checkbox'
                    checked={ticked.has(item.id)}
                    onChange={() => toggle(item.id)}
                    className='mt-1 accent-(--c-brand)'
                  />
                  <span className='min-w-0 text-[13px]'>
                    <span className='font-medium'>{item.label}</span>
                    <span className='block break-words text-ink-muted'>{item.detail}</span>
                  </span>
                </label>
              ))}
            </fieldset>
          ))}
        </div>
        <div className='flex justify-end gap-2 pt-2'>
          <Button variant='plain' onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={!ticked.size || save.isPending} onClick={() => save.mutate(undefined)}>
            Save {ticked.size} {ticked.size === 1 ? 'item' : 'items'}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}
