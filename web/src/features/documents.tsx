import { useRef, useState } from 'react'
import { useNavigate, useSearch } from '@tanstack/react-router'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Download, FileText, Globe, Lock, RefreshCw, Trash2, Upload, Wand2 } from 'lucide-react'
import { Confirm } from '@/components/common/Confirm'
import { DataTable } from '@/components/common/DataTable'
import { Drawer } from '@/components/common/Drawer'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorState } from '@/components/common/ErrorState'
import { Field, TextArea } from '@/components/common/Field'
import { Pagination } from '@/components/common/Pagination'
import { SearchInput } from '@/components/common/SearchInput'
import { Segmented } from '@/components/common/Segmented'
import { SelectDropdown } from '@/components/common/SelectDropdown'
import { StatusBadge } from '@/components/common/StatusBadge'
import { PageHeader } from '@/components/layout/PageHeader'
import { SectionBar } from '@/components/layout/SectionBar'
import { Button, buttonVariants } from '@/components/ui/button'
import { useCan } from '@/lib/access'
import { api, errorText, get } from '@/lib/api'
import { CATEGORY, categoryOptions, date, dateTime, fileSize, relative } from '@/lib/format'
import { useAction, useDebounce, useSelectedCollege } from '@/lib/hooks'
import type {
  CollegeDocument,
  DocumentPage,
  Extraction,
  IngestStatus,
  OfficialDocument,
  Passage
} from '@/lib/types'
import { ReviewExtraction } from './extraction'
import { ACCEPT, UploadDrawer } from './upload'
import { VisibilityChoice } from './visibility'

export const IngestBadge = ({ status }: { status: IngestStatus }) =>
  status === 'READY' ? (
    <StatusBadge tone='pass' label='In search' />
  ) : status === 'FAILED' ? (
    <StatusBadge tone='fail' label='Failed' />
  ) : (
    <StatusBadge tone='info' label='Reading' pulse />
  )

const DetailDrawer = ({ id, onClose }: { id: number; onClose: () => void }) => {
  const canEdit = useCan('DOCUMENTS', 'EDIT')
  const canEditColleges = useCan('COLLEGES', 'EDIT')
  const input = useRef<HTMLInputElement>(null)
  const [edits, setEdits] = useState<Partial<CollegeDocument>>({})
  const [deleting, setDeleting] = useState(false)
  const [found, setFound] = useState<Extraction | null>(null)
  const { data: doc } = useQuery({
    queryKey: ['document', id],
    queryFn: () => get<CollegeDocument>(`/documents/${id}`),
    refetchInterval: (q) => (q.state.data?.status === 'PROCESSING' ? 2000 : false)
  })
  const { data: passages = [] } = useQuery({
    queryKey: ['passages', id, doc?.updated_at, doc?.status],
    queryFn: () => get<Passage[]>(`/documents/${id}/passages`),
    enabled: doc?.status === 'READY'
  })
  const save = useAction(() => api.patch(`/documents/${id}`, edits), {
    done: 'Saved',
    then: () => setEdits({})
  })
  const retry = useAction(() => api.post(`/documents/${id}/retry`))
  const replace = useAction(
    (file: File) => {
      const body = new FormData()
      body.set('file', file)
      return api.put(`/documents/${id}/file`, body)
    },
    { done: 'New version saved and being read' }
  )
  const remove = useAction(() => api.delete(`/documents/${id}`), {
    done: 'Document deleted',
    then: onClose
  })
  const extract = useAction(
    async () => (await api.post<Extraction>(`/documents/${id}/extract`)).data,
    { then: setFound }
  )
  if (!doc) return null
  const now = { ...doc, ...edits }
  const edit = (change: Partial<CollegeDocument>) => setEdits({ ...edits, ...change })
  const text = (key: 'title' | 'academic_year' | 'valid_until' | 'description') => ({
    disabled: !canEdit,
    value: now[key] ?? '',
    onChange: (e: { target: { value: string } }) =>
      edit({ [key]: e.target.value || (key === 'title' ? '' : null) })
  })

  return (
    <Drawer
      title={doc.title}
      description={`${doc.college_name ?? ''} · version ${doc.version} · ${fileSize(doc.size_bytes)}`}
      onClose={onClose}
      footer={
        canEdit && (
          <>
            <Button variant='danger' className='mr-auto' onClick={() => setDeleting(true)}>
              <Trash2 /> Delete
            </Button>
            <Button
              disabled={save.isPending || !Object.keys(edits).length || now.title.trim().length < 2}
              onClick={() => save.mutate(undefined)}
            >
              Save changes
            </Button>
          </>
        )
      }
    >
      <div className='space-y-5'>
        <div className='flex flex-wrap items-center gap-2'>
          <IngestBadge status={doc.status} />
          <a
            href={`/api/documents/${id}/file${doc.filename.toLowerCase().endsWith('.pdf') ? '?inline=true' : ''}`}
            target='_blank'
            rel='noreferrer'
            className={buttonVariants({ variant: 'outline', size: 'sm' })}
          >
            <Download /> Open file
          </a>
          {canEdit && (
            <>
              <Button
                size='sm'
                variant='plain'
                disabled={replace.isPending}
                onClick={() => input.current?.click()}
              >
                <Upload /> New version
              </Button>
              <input
                ref={input}
                type='file'
                hidden
                accept={ACCEPT}
                aria-label='Choose the new version'
                onChange={(e) => {
                  const file = e.target.files?.[0]
                  if (file) replace.mutate(file)
                  e.target.value = ''
                }}
              />
              {canEditColleges && doc.status === 'READY' && (
                <Button
                  size='sm'
                  variant='plain'
                  disabled={extract.isPending}
                  onClick={() => extract.mutate(undefined)}
                  title='Find college details, programmes and facilities in this document'
                >
                  <Wand2 /> {extract.isPending ? 'Reading…' : 'Fill college details'}
                </Button>
              )}
            </>
          )}
        </div>
        {doc.status === 'FAILED' && (
          <div className='rounded-3xl border border-fail-border bg-fail-soft p-4 text-[13px] text-fail'>
            <p>{doc.error}</p>
            {canEdit && (
              <Button
                size='sm'
                variant='danger'
                className='mt-3'
                disabled={retry.isPending}
                onClick={() => retry.mutate(undefined)}
              >
                <RefreshCw /> Try again
              </Button>
            )}
          </div>
        )}
        <Field label='Document name' maxLength={200} {...text('title')} />
        <SelectDropdown
          label='Category'
          labelPosition='top'
          fullWidth
          disabled={!canEdit}
          value={now.category}
          onChange={(category) => edit({ category })}
          options={categoryOptions}
        />
        {canEdit ? (
          <VisibilityChoice
            value={now.visibility}
            onChange={(visibility) => edit({ visibility })}
          />
        ) : (
          <p className='text-[13px] text-ink-muted'>
            {doc.visibility === 'PUBLIC' ? 'Students and staff can find this.' : 'Staff only.'}
          </p>
        )}
        <div className='grid gap-4 sm:grid-cols-2'>
          <Field label='Academic year' maxLength={20} {...text('academic_year')} />
          <Field label='Valid until' type='date' {...text('valid_until')} />
        </div>
        <TextArea label='Note' maxLength={2000} {...text('description')} />
        <p className='text-[12px] text-ink-muted'>
          Uploaded {dateTime(doc.created_at)} by {doc.uploaded_by_name ?? 'someone'} as{' '}
          {doc.filename}
          {doc.last_used_at &&
            `. Used in ${doc.times_used} student ${doc.times_used === 1 ? 'answer' : 'answers'}, last ${relative(doc.last_used_at)}`}
        </p>
        {passages.length > 0 && (
          <section>
            <h3 className='t-title mb-2'>
              What search sees
              <span className='ml-2 font-normal text-ink-muted'>
                {doc.chunk_count} {doc.chunk_count === 1 ? 'passage' : 'passages'}
                {doc.chunk_count > passages.length && `, first ${passages.length} shown`}
              </span>
            </h3>
            <ol className='space-y-2'>
              {passages.map((p) => (
                <li
                  key={p.chunk_index}
                  className='rounded-3xl bg-rail px-4 py-3 text-[12.5px] whitespace-pre-wrap text-ink-muted'
                >
                  {p.text_content}
                </li>
              ))}
            </ol>
          </section>
        )}
      </div>
      {deleting && (
        <Confirm
          title='Delete this document?'
          message={`“${doc.title}” and its file are removed for good, and the assistant stops using it.`}
          action='Delete'
          busy={remove.isPending}
          onConfirm={() => remove.mutate(undefined)}
          onClose={() => setDeleting(false)}
        />
      )}
      {found && (
        <ReviewExtraction
          collegeId={doc.college_id}
          collegeName={doc.college_name ?? ''}
          found={found}
          onClose={() => setFound(null)}
        />
      )}
    </Drawer>
  )
}

const OfficialDocuments = () => {
  const { data = [], isLoading } = useQuery({
    queryKey: ['official'],
    queryFn: () => get<OfficialDocument[]>('/documents/official')
  })
  return (
    <DataTable
      data={data}
      isLoading={isLoading}
      keyExtractor={(d) => String(d.id)}
      empty={<EmptyState title='No official documents loaded' message='' />}
      columns={[
        {
          header: 'Document',
          cell: (d) =>
            d.document_ref
              .split('/')
              .at(-1)
              ?.replace(/#record$/, '')
        },
        { header: 'Passages', align: 'right', cell: (d) => d.chunk_count },
        { header: 'Added', cell: (d) => date(d.created_at) }
      ]}
    />
  )
}

const DocumentsPage = () => {
  const college_id = useSelectedCollege()
  const canEdit = useCan('DOCUMENTS', 'EDIT')
  const [tab, setTab] = useState<'college' | 'official'>('college')
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const [size, setSize] = useState(20)
  const navigate = useNavigate()
  const { id: openId } = useSearch({ strict: false }) as { id?: number }
  const open = (next?: number) =>
    void navigate({ to: '/documents', search: (next ? { id: next } : {}) as never })
  const [adding, setAdding] = useState<File[] | null>(null)
  const filters = { search: useDebounce(search), category, status, college_id }
  const filterKey = JSON.stringify(filters)
  const [lastKey, setLastKey] = useState(filterKey)
  if (lastKey !== filterKey) {
    setLastKey(filterKey)
    setPage(1)
  }
  const { data, error, isLoading, refetch } = useQuery({
    queryKey: ['documents', filters, page, size],
    queryFn: () => get<DocumentPage>('/documents', { ...filters, page, size }),
    placeholderData: keepPreviousData,
    // Keep looking only while something is being read.
    refetchInterval: (q) => (q.state.data?.status_counts.PROCESSING ? 2500 : false)
  })
  const counts = data?.status_counts ?? {}
  const all = Object.values(counts).reduce((a, b) => a + b, 0)
  const filtered = Boolean(search || category || status)

  return (
    <div
      className='animate-rise min-h-full'
      onDragOver={(e) => canEdit && e.preventDefault()}
      onDrop={(e) => {
        if (!canEdit || adding) return
        e.preventDefault()
        if (e.dataTransfer.files.length) setAdding([...e.dataTransfer.files])
      }}
    >
      <PageHeader
        title='Documents'
        actions={
          canEdit && (
            <Button onClick={() => setAdding([])}>
              <Upload /> Add documents
            </Button>
          )
        }
      />
      <SectionBar>
        <Segmented
          ariaLabel='Library'
          value={tab}
          onChange={setTab}
          options={[
            { value: 'college', label: 'College documents' },
            { value: 'official', label: 'Official TNEA' }
          ]}
        />
        {tab === 'college' && (
          <>
            <SearchInput
              value={search}
              onChange={setSearch}
              placeholder='Search by name'
              containerClassName='max-w-60'
            />
            <SelectDropdown
              value={category}
              onChange={setCategory}
              placeholder='All categories'
              options={categoryOptions}
            />
            <Segmented
              ariaLabel='Status'
              value={status}
              onChange={setStatus}
              options={[
                { value: '', label: 'All', count: all },
                { value: 'READY', label: 'In search', count: counts.READY ?? 0 },
                { value: 'PROCESSING', label: 'Reading', count: counts.PROCESSING ?? 0 },
                { value: 'FAILED', label: 'Failed', count: counts.FAILED ?? 0 }
              ]}
            />
          </>
        )}
      </SectionBar>

      {tab === 'official' ? (
        <OfficialDocuments />
      ) : error && !data ? (
        <ErrorState message={errorText(error)} onRetry={() => void refetch()} />
      ) : (
        <>
          <DataTable
            data={data?.items ?? []}
            isLoading={isLoading}
            keyExtractor={(d) => String(d.id)}
            onRowClick={(d) => open(d.id)}
            empty={
              filtered ? (
                <EmptyState title='No documents match' />
              ) : (
                <EmptyState
                  title='No documents yet'
                  message='Add brochures, fee sheets, circulars or policies. The assistant answers from them.'
                  action={
                    canEdit && (
                      <Button onClick={() => setAdding([])}>
                        <Upload /> Add documents
                      </Button>
                    )
                  }
                />
              )
            }
            columns={[
              {
                header: 'Name',
                className: 'max-w-[340px]',
                cell: (d) => (
                  <button
                    type='button'
                    className='flex max-w-full cursor-pointer items-center gap-3 text-left'
                  >
                    <span className='flex h-9 w-9 shrink-0 items-center justify-center rounded-2xl bg-brand-soft text-brand'>
                      <FileText className='h-4 w-4' />
                    </span>
                    <span className='min-w-0'>
                      <span className='block truncate text-[13.5px] font-medium'>{d.title}</span>
                      <span className='block truncate text-[12px] text-ink-muted'>
                        {d.filename}
                      </span>
                    </span>
                  </button>
                )
              },
              {
                header: 'College',
                className: 'max-w-[220px] truncate',
                cell: (d) => d.college_name
              },
              {
                header: 'Category',
                cell: (d) => (
                  <>
                    {CATEGORY[d.category]}
                    {d.academic_year && (
                      <span className='block text-[12px] text-ink-muted'>{d.academic_year}</span>
                    )}
                  </>
                )
              },
              {
                header: 'Who can find it',
                cell: (d) => (
                  <span className='flex items-center gap-1.5 text-ink-muted'>
                    {d.visibility === 'PUBLIC' ? (
                      <Globe className='h-3.5 w-3.5' />
                    ) : (
                      <Lock className='h-3.5 w-3.5' />
                    )}
                    {d.visibility === 'PUBLIC' ? 'Everyone' : 'Staff only'}
                  </span>
                )
              },
              { header: 'Status', cell: (d) => <IngestBadge status={d.status} /> },
              {
                header: 'Used',
                align: 'right',
                cell: (d) => (d.visibility === 'PUBLIC' ? `${d.times_used}×` : '—')
              },
              { header: 'Updated', cell: (d) => date(d.updated_at) }
            ]}
          />
          <Pagination
            currentPage={page}
            pageSize={size}
            totalItems={data?.total ?? 0}
            totalPages={Math.max(1, Math.ceil((data?.total ?? 0) / size))}
            onPageChange={setPage}
            onPageSizeChange={(n) => {
              setSize(n)
              setPage(1)
            }}
          />
        </>
      )}
      {adding && <UploadDrawer initial={adding} onClose={() => setAdding(null)} />}
      {openId && <DetailDrawer key={openId} id={openId} onClose={() => open()} />}
    </div>
  )
}

export default DocumentsPage
