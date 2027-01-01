import { useRef, useState, type DragEvent, type FormEvent } from 'react'
import { FileText, Upload, X } from 'lucide-react'
import { Drawer } from '@/components/common/Drawer'
import { Field, TextArea } from '@/components/common/Field'
import { Segmented } from '@/components/common/Segmented'
import { SelectDropdown } from '@/components/common/SelectDropdown'
import { Button } from '@/components/ui/button'
import { api, errorText } from '@/lib/api'
import { categoryOptions, fileSize } from '@/lib/format'
import { collegeOptions, useAction, useColleges, useSelectedCollege } from '@/lib/hooks'
import type { Category, Gap, Visibility } from '@/lib/types'
import { cn } from '@/lib/utils'
import { VisibilityChoice } from './visibility'

export const ACCEPT = '.pdf,.docx,.txt,.md,.csv'

/** "hostel_fees-2026.pdf" -> "hostel fees 2026" */
const nameFromFile = (filename: string) =>
  filename
    .replace(/\.[^.]+$/, '')
    .replace(/[_-]+/g, ' ')
    .trim()

type Picked = { key: string; file: File; title: string; error?: string }

export const UploadDrawer = ({
  initial,
  gap,
  onClose
}: {
  initial: File[]
  /** The unanswered question this upload is for. */
  gap?: Gap
  onClose: () => void
}) => {
  const { data: colleges = [] } = useColleges()
  const selected = useSelectedCollege()
  const input = useRef<HTMLInputElement>(null)
  const toPicked = (files: File[]): Picked[] =>
    files.map((file) => ({ key: crypto.randomUUID(), file, title: nameFromFile(file.name) }))
  const [source, setSource] = useState<'file' | 'web'>('file')
  const [picked, setPicked] = useState<Picked[]>(() => toPicked(initial))
  const [web, setWeb] = useState({ title: '', urls: '' })
  const [dragging, setDragging] = useState(false)
  const [college, setCollege] = useState(() => {
    const known = gap?.college_id ?? selected
    return known ? String(known) : ''
  })
  const [form, setForm] = useState({
    category: '' as Category | '',
    visibility: 'PUBLIC' as Visibility,
    academic_year: '',
    valid_until: '',
    description: ''
  })
  const collegeId = college || (colleges.length === 1 ? String(colleges[0].id) : '')

  const common = (title: string) => {
    const body = new FormData()
    body.set('title', title)
    body.set('college_id', collegeId)
    body.set('category', form.category)
    body.set('visibility', form.visibility)
    return body
  }
  const save = useAction(
    async () => {
      if (source === 'web') {
        const body = common(web.title)
        web.urls
          .split(/\s+/)
          .filter(Boolean)
          .forEach((url) => body.append('urls', url))
        await api.post('/documents/from-web', body)
        return { saved: 1, left: [] as Picked[] }
      }
      // One at a time: each file reports its own result.
      const left: Picked[] = []
      for (const item of picked) {
        const body = common(item.title)
        for (const key of ['academic_year', 'valid_until', 'description'] as const) {
          if (form[key]) body.set(key, form[key])
        }
        body.set('file', item.file)
        if (gap) body.set('gap_id', String(gap.id))
        try {
          await api.post('/documents', body)
        } catch (e) {
          left.push({ ...item, error: errorText(e) })
        }
      }
      return { saved: picked.length - left.length, left }
    },
    {
      done: ({ saved }) =>
        saved
          ? `${saved === 1 ? 'Document' : `${saved} documents`} saved and being read`
          : undefined,
      then: ({ left }) => (left.length ? setPicked(left) : onClose())
    }
  )
  const ready =
    collegeId &&
    form.category &&
    (source === 'file'
      ? picked.length > 0 && picked.every((p) => p.title.trim().length > 1)
      : web.title.trim().length > 1 && web.urls.trim())

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (ready) save.mutate(undefined)
  }
  const drop = (event: DragEvent) => {
    event.preventDefault()
    setDragging(false)
    setPicked([...picked, ...toPicked([...event.dataTransfer.files])])
  }

  return (
    <Drawer
      title='Add documents'
      description='They can be searched as soon as they have been read.'
      onClose={onClose}
      footer={
        <>
          <Button variant='plain' onClick={onClose}>
            Cancel
          </Button>
          <Button type='submit' form='upload' disabled={!ready || save.isPending}>
            {save.isPending ? 'Saving…' : source === 'web' ? 'Read pages' : 'Upload'}
          </Button>
        </>
      }
    >
      <form id='upload' onSubmit={submit} className='space-y-5'>
        {gap ? (
          <p className='rounded-3xl bg-brand-soft px-4 py-3 text-[13px] text-brand-ink'>
            Students asked: <strong className='font-semibold'>{gap.question}</strong>
          </p>
        ) : (
          <Segmented
            ariaLabel='Source'
            value={source}
            onChange={setSource}
            options={[
              { value: 'file', label: 'Files' },
              { value: 'web', label: 'Website pages' }
            ]}
          />
        )}
        {source === 'file' ? (
          <>
            <button
              type='button'
              onClick={() => input.current?.click()}
              onDragOver={(e) => {
                e.preventDefault()
                setDragging(true)
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={drop}
              className={cn(
                'flex w-full cursor-pointer flex-col items-center rounded-[26px] border-2 border-dashed px-6 py-8 text-center transition-colors',
                dragging ? 'border-brand bg-brand-soft' : 'border-hairline-strong hover:bg-hover'
              )}
            >
              <Upload className='mb-2 h-6 w-6 text-brand' />
              <span className='text-[13.5px] font-semibold'>Drop files here or choose them</span>
              <span className='text-[12px] text-ink-muted'>
                PDF, Word, TXT, MD or CSV, up to 15 MB
              </span>
            </button>
            <input
              ref={input}
              type='file'
              multiple
              hidden
              accept={ACCEPT}
              aria-label='Choose files'
              onChange={(e) => {
                setPicked([...picked, ...toPicked([...(e.target.files ?? [])])])
                e.target.value = ''
              }}
            />
            {picked.map((item) => (
              <div key={item.key} className='rounded-3xl border border-hairline p-4'>
                <div className='mb-3 flex items-center gap-2 text-[12px] text-ink-muted'>
                  <FileText className='h-4 w-4 shrink-0' />
                  <span className='min-w-0 flex-1 truncate'>{item.file.name}</span>
                  {fileSize(item.file.size)}
                  <button
                    type='button'
                    aria-label={`Remove ${item.file.name}`}
                    onClick={() => setPicked(picked.filter((p) => p.key !== item.key))}
                    className='cursor-pointer rounded-full p-1 hover:bg-hover'
                  >
                    <X className='h-3.5 w-3.5' />
                  </button>
                </div>
                <Field
                  label='Document name'
                  value={item.title}
                  error={item.error}
                  maxLength={200}
                  onChange={(e) =>
                    setPicked(
                      picked.map((p) =>
                        p.key === item.key ? { ...p, title: e.target.value, error: undefined } : p
                      )
                    )
                  }
                />
              </div>
            ))}
          </>
        ) : (
          <>
            <Field
              label='Document name'
              value={web.title}
              maxLength={200}
              onChange={(e) => setWeb({ ...web, title: e.target.value })}
            />
            <TextArea
              label='Page addresses'
              hint='One per line. Linked pages on the same site are read too, up to 15.'
              placeholder='https://'
              value={web.urls}
              onChange={(e) => setWeb({ ...web, urls: e.target.value })}
            />
          </>
        )}
        <SelectDropdown
          label='College'
          labelPosition='top'
          fullWidth
          searchable={colleges.length > 8}
          value={collegeId}
          onChange={setCollege}
          options={collegeOptions(colleges)}
        />
        <SelectDropdown<Category | ''>
          label='Category'
          labelPosition='top'
          fullWidth
          value={form.category}
          onChange={(category) => setForm({ ...form, category })}
          options={categoryOptions}
        />
        <VisibilityChoice
          value={form.visibility}
          onChange={(visibility) => setForm({ ...form, visibility })}
        />
        {source === 'file' && (
          <>
            <div className='grid gap-4 sm:grid-cols-2'>
              <Field
                label='Academic year (optional)'
                placeholder='2026-27'
                maxLength={20}
                value={form.academic_year}
                onChange={(e) => setForm({ ...form, academic_year: e.target.value })}
              />
              <Field
                label='Valid until (optional)'
                type='date'
                value={form.valid_until}
                onChange={(e) => setForm({ ...form, valid_until: e.target.value })}
              />
            </div>
            <TextArea
              label='Note (optional)'
              maxLength={2000}
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
            />
          </>
        )}
      </form>
    </Drawer>
  )
}
