import { useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Building,
  Building2,
  CornerDownRight,
  Landmark,
  Network,
  Pencil,
  Plus,
  School,
  Trash2
} from 'lucide-react'
import { Confirm } from '@/components/common/Confirm'
import { Drawer } from '@/components/common/Drawer'
import { EmptyState } from '@/components/common/EmptyState'
import { ErrorState } from '@/components/common/ErrorState'
import { Field, TextArea } from '@/components/common/Field'
import { IconButton } from '@/components/common/IconButton'
import { LoadingSkeleton } from '@/components/common/LoadingSkeleton'
import { Segmented } from '@/components/common/Segmented'
import { SelectDropdown } from '@/components/common/SelectDropdown'
import { StatusBadge } from '@/components/common/StatusBadge'
import { PageHeader } from '@/components/layout/PageHeader'
import { Button } from '@/components/ui/button'
import { useCan } from '@/lib/access'
import { api, errorText, get } from '@/lib/api'
import { ENTITY } from '@/lib/format'
import { collegeOptions, flattenTree, useAction, useColleges } from '@/lib/hooks'
import type { College, Course, Facility } from '@/lib/types'
import { useAuthStore } from '@/store/useAuthStore'

const ICON = {
  GROUP: Network,
  COLLEGE: Landmark,
  CAMPUS: Building2,
  DEPARTMENT: School,
  OFFICE: Building
}
const plural = (n: number, word: string, many = `${word}s`) => `${n} ${n === 1 ? word : many}`

const TEXT_FIELDS = [
  ['code', 'Code', 'TNEA code, if it has one'],
  ['short_name', 'Short name', 'Used to match student questions'],
  ['college_type', 'Type', ''],
  ['established_year', 'Established', ''],
  ['affiliated_university', 'University', ''],
  ['accreditation', 'Accreditation', ''],
  ['contact_person', 'Contact person', ''],
  ['contact_phone', 'Phone', ''],
  ['contact_email', 'Email', ''],
  ['website', 'Website', ''],
  ['address', 'Address', ''],
  ['city', 'City', ''],
  ['state', 'State', ''],
  ['pincode', 'PIN code', '']
] as const

const DetailsForm = ({
  college,
  parentId,
  readOnly,
  onSaved
}: {
  college: College | null
  parentId?: number
  readOnly: boolean
  onSaved: () => void
}) => {
  const isSuper = useAuthStore((s) => s.user?.role === 'SUPER_ADMIN')
  const { data: colleges = [] } = useColleges()
  const [form, setForm] = useState<Record<string, string>>(() => ({
    college_name: college?.college_name ?? '',
    entity_type: college?.entity_type ?? (parentId ? 'DEPARTMENT' : 'COLLEGE'),
    about: college?.about ?? '',
    parent_id: String(college?.parent_id ?? parentId ?? ''),
    managed_by_id: String(college?.managed_by_id ?? ''),
    is_active: String(college?.is_active ?? true),
    ...Object.fromEntries(TEXT_FIELDS.map(([k]) => [k, String(college?.[k] ?? '')]))
  }))
  const canMove = !readOnly && (college === null || college.can_move)
  const save = useAction(
    () => {
      const { is_active, parent_id, managed_by_id, ...text } = form
      const body = {
        ...text,
        ...(canMove && {
          parent_id: parent_id ? Number(parent_id) : null,
          managed_by_id: managed_by_id ? Number(managed_by_id) : null
        })
      }
      return college
        ? api.patch(`/colleges/${college.id}`, {
            ...body,
            ...(canMove && { is_active: is_active === 'true' })
          })
        : api.post('/colleges', body)
    },
    { done: college ? 'Saved' : 'Unit added', then: onSaved }
  )
  const bind = (key: string) => ({
    value: form[key],
    disabled: readOnly,
    onChange: (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value })
  })
  const links = collegeOptions(colleges.filter((c) => c.id !== college?.id))
  return (
    <form
      id='unit'
      className='space-y-5'
      onSubmit={(e: FormEvent) => {
        e.preventDefault()
        save.mutate(undefined)
      }}
    >
      <Field label='Name' required minLength={2} maxLength={255} {...bind('college_name')} />
      <SelectDropdown
        label='Kind of unit'
        labelPosition='top'
        fullWidth
        disabled={readOnly}
        value={form.entity_type}
        onChange={(entity_type) => setForm({ ...form, entity_type })}
        options={Object.entries(ENTITY).map(([value, label]) => ({ value, label }))}
      />
      {canMove && (
        <>
          <div>
            <SelectDropdown
              label='Sits under'
              labelPosition='top'
              fullWidth
              searchable={links.length > 8}
              placeholder={isSuper ? 'Nothing, it is at the top' : 'Choose a unit'}
              value={form.parent_id}
              onChange={(parent_id) => setForm({ ...form, parent_id })}
              options={links}
            />
            <p className='mt-1 text-[11.5px] text-ink-muted'>
              People of the unit above can see everything in this one.
            </p>
          </div>
          <SelectDropdown
            label='Also managed by (optional)'
            labelPosition='top'
            fullWidth
            searchable={links.length > 8}
            placeholder='Nobody else'
            value={form.managed_by_id}
            onChange={(managed_by_id) => setForm({ ...form, managed_by_id })}
            options={links}
          />
          {college && (
            <div className='flex items-center justify-between gap-3 rounded-3xl bg-rail p-4'>
              <span>
                <span className='block text-[13px] font-semibold'>Student questions</span>
                <span className='block text-[12px] text-ink-muted'>
                  When off, new questions are not routed here
                </span>
              </span>
              <Segmented
                ariaLabel='Student questions'
                value={form.is_active}
                onChange={(is_active) => setForm({ ...form, is_active })}
                className='h-8 shadow-none'
                options={[
                  { value: 'true', label: 'On' },
                  { value: 'false', label: 'Off' }
                ]}
              />
            </div>
          )}
        </>
      )}
      <TextArea label='About' maxLength={2000} {...bind('about')} />
      <div className='grid gap-4 sm:grid-cols-2'>
        {TEXT_FIELDS.map(([key, label, hint]) => (
          <Field
            key={key}
            label={label}
            hint={hint}
            type={key === 'established_year' ? 'number' : 'text'}
            {...bind(key)}
          />
        ))}
      </div>
    </form>
  )
}

const COURSE_FIELDS = [
  ['course_name', 'Programme name'],
  ['course_code', 'Code'],
  ['department', 'Department'],
  ['duration', 'Duration'],
  ['intake_capacity', 'Seats'],
  ['fees', 'Fees'],
  ['eligibility', 'Eligibility'],
  ['course_details', 'Details'],
  ['career_opportunities', 'Careers']
] as const
const FACILITY_FIELDS = [
  ['name', 'Facility name'],
  ['description', 'Description']
] as const

type Item = { id: number } & Record<string, unknown>

/** Programmes and facilities work the same way: a list, and one form. */
const ItemList = ({
  collegeId,
  kind,
  canEdit
}: {
  collegeId: number
  kind: 'courses' | 'facilities'
  canEdit: boolean
}) => {
  const courses = kind === 'courses'
  const word = courses ? 'programme' : 'facility'
  const fields: ReadonlyArray<readonly [string, string]> = courses ? COURSE_FIELDS : FACILITY_FIELDS
  const url = `/colleges/${collegeId}/${kind}`
  const { data = [], isLoading } = useQuery({
    queryKey: [kind, collegeId],
    queryFn: () => get<Array<Course | Facility>>(url)
  })
  const [form, setForm] = useState<Record<string, string> | null>(null)
  const save = useAction(
    (values: Record<string, string>) => {
      const { id, ...rest } = values
      const body = Object.fromEntries(Object.entries(rest).map(([k, v]) => [k, v.trim() || null]))
      return id ? api.patch(`${url}/${id}`, body) : api.post(url, body)
    },
    { done: 'Saved', then: () => setForm(null) }
  )
  const remove = useAction((id: number) => api.delete(`${url}/${id}`), { done: 'Removed' })
  const edit = (item?: Item) =>
    setForm({
      ...(courses && { program_level: 'UG', status: 'published' }),
      ...Object.fromEntries(fields.map(([k]) => [k, ''])),
      ...(item &&
        Object.fromEntries(
          ['id', ...(courses ? ['program_level', 'status'] : []), ...fields.map(([k]) => k)].map(
            (k) => [k, String(item[k] ?? '')]
          )
        ))
    })

  if (form) {
    return (
      <form
        className='space-y-4'
        onSubmit={(e) => {
          e.preventDefault()
          save.mutate(form)
        }}
      >
        {courses && (
          <div className='flex flex-wrap gap-3'>
            <Segmented
              ariaLabel='Level'
              value={form.program_level}
              onChange={(program_level) => setForm({ ...form, program_level })}
              options={['UG', 'PG', 'Diploma', 'PhD'].map((v) => ({ value: v, label: v }))}
            />
            <Segmented
              ariaLabel='Status'
              value={form.status}
              onChange={(status) => setForm({ ...form, status })}
              options={[
                { value: 'published', label: 'Published' },
                { value: 'draft', label: 'Draft' }
              ]}
            />
          </div>
        )}
        {fields.map(([key, label], i) => (
          <Field
            key={key}
            label={label}
            required={i === 0}
            minLength={i === 0 ? 2 : undefined}
            type={key === 'intake_capacity' ? 'number' : 'text'}
            min={key === 'intake_capacity' ? 0 : undefined}
            value={form[key]}
            onChange={(e) => setForm({ ...form, [key]: e.target.value })}
          />
        ))}
        <div className='flex justify-end gap-2'>
          <Button variant='plain' onClick={() => setForm(null)}>
            Cancel
          </Button>
          <Button type='submit' disabled={save.isPending}>
            Save {word}
          </Button>
        </div>
      </form>
    )
  }
  return (
    <div className='space-y-3'>
      {isLoading && <LoadingSkeleton rows={2} columns={2} />}
      {!isLoading && data.length === 0 && (
        <p className='rounded-3xl bg-rail p-6 text-center text-[13px] text-ink-muted'>
          No {courses ? 'programmes' : 'facilities'} yet.
        </p>
      )}
      {data.map((item) => {
        const course = courses ? (item as Course) : null
        const name = course?.course_name ?? (item as Facility).name
        const detail = course
          ? [
              course.program_level,
              course.duration,
              course.intake_capacity !== null && `${course.intake_capacity} seats`,
              course.fees
            ]
              .filter(Boolean)
              .join(' · ')
          : (item as Facility).description
        return (
          <div
            key={item.id}
            className='flex items-center gap-3 rounded-3xl border border-hairline px-4 py-3'
          >
            <div className='min-w-0 flex-1'>
              <p className='text-[13.5px] font-medium'>{name}</p>
              <p className='text-[12px] text-ink-muted'>{detail}</p>
            </div>
            {course?.status === 'draft' && <StatusBadge tone='neutral' label='Draft' />}
            {canEdit && (
              <>
                <IconButton title={`Edit ${name}`} icon={<Pencil />} onClick={() => edit(item)} />
                <IconButton
                  title={`Remove ${name}`}
                  icon={<Trash2 />}
                  onClick={() => remove.mutate(item.id)}
                />
              </>
            )}
          </div>
        )
      })}
      {canEdit && (
        <Button variant='outline' onClick={() => edit()}>
          <Plus /> Add a {word}
        </Button>
      )}
    </div>
  )
}

type Opened = { college: College | null; parentId?: number }

const UnitDrawer = ({ opened, onClose }: { opened: Opened; onClose: () => void }) => {
  const { college, parentId } = opened
  const canEdit = useCan('COLLEGES', 'EDIT')
  const isSuper = useAuthStore((s) => s.user?.role === 'SUPER_ADMIN')
  const [tab, setTab] = useState<'details' | 'courses' | 'facilities'>('details')
  const [deleting, setDeleting] = useState(false)
  const readOnly = college !== null && !(canEdit && college.can_edit)
  const remove = useAction(() => api.delete(`/colleges/${college?.id}`), {
    done: 'Unit removed',
    then: onClose
  })
  return (
    <Drawer
      title={college?.college_name ?? 'Add a unit'}
      description={college ? ENTITY[college.entity_type] : undefined}
      onClose={onClose}
      footer={
        tab === 'details' &&
        !readOnly && (
          <>
            {college && isSuper && (
              <Button variant='danger' className='mr-auto' onClick={() => setDeleting(true)}>
                <Trash2 /> Remove
              </Button>
            )}
            <Button variant='plain' onClick={onClose}>
              Cancel
            </Button>
            <Button type='submit' form='unit'>
              {college ? 'Save changes' : 'Add unit'}
            </Button>
          </>
        )
      }
    >
      {college && (
        <Segmented
          ariaLabel='Section'
          value={tab}
          onChange={setTab}
          className='mb-5'
          options={[
            { value: 'details', label: 'Details' },
            { value: 'courses', label: 'Programmes', count: college.course_count },
            { value: 'facilities', label: 'Facilities', count: college.facility_count }
          ]}
        />
      )}
      {tab === 'details' || !college ? (
        <DetailsForm college={college} parentId={parentId} readOnly={readOnly} onSaved={onClose} />
      ) : (
        <ItemList key={tab} collegeId={college.id} kind={tab} canEdit={canEdit} />
      )}
      {deleting && college && (
        <Confirm
          title={`Remove ${college.college_name}?`}
          message='It disappears from the portal. It must have no people, documents or units below it.'
          action='Remove'
          busy={remove.isPending}
          onConfirm={() => remove.mutate(undefined)}
          onClose={() => setDeleting(false)}
        />
      )}
    </Drawer>
  )
}

const CollegesPage = () => {
  const role = useAuthStore((s) => s.user?.role)
  const canEdit = useCan('COLLEGES', 'EDIT')
  const { data: colleges, error, refetch } = useColleges()
  const [opened, setOpened] = useState<Opened | null>(null)
  const isSuper = role === 'SUPER_ADMIN'
  return (
    <div className='animate-rise'>
      <PageHeader
        title='Colleges'
        meta={colleges && plural(colleges.length, 'unit')}
        actions={
          isSuper && (
            <Button onClick={() => setOpened({ college: null })}>
              <Plus /> Add a college
            </Button>
          )
        }
      />
      {error && !colleges && (
        <ErrorState message={errorText(error)} onRetry={() => void refetch()} />
      )}
      {!colleges && !error && <LoadingSkeleton rows={4} columns={3} />}
      {colleges?.length === 0 && (
        <EmptyState
          title='No colleges yet'
          message='Add a trust or a college first, then its campuses and departments.'
          action={
            isSuper && (
              <Button onClick={() => setOpened({ college: null })}>
                <Plus /> Add a college
              </Button>
            )
          }
        />
      )}
      <ul className='space-y-2.5'>
        {flattenTree(colleges ?? []).map(({ college, depth }) => {
          const Icon = ICON[college.entity_type]
          return (
            <li
              key={college.id}
              className='flex items-center gap-2'
              style={{ paddingLeft: depth * 34 }}
            >
              {depth > 0 && <CornerDownRight className='h-4 w-4 shrink-0 text-ink-faint' />}
              <div className='surface flex min-w-0 flex-1 items-center rounded-[24px] pr-4 transition-shadow hover:shadow-pop'>
                <button
                  type='button'
                  onClick={() => setOpened({ college })}
                  className='flex min-w-0 flex-1 cursor-pointer items-center gap-4 rounded-[24px] py-3.5 pl-4 text-left'
                >
                  <span className='flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-brand-soft text-brand'>
                    <Icon className='h-5 w-5' />
                  </span>
                  <span className='min-w-0 flex-1'>
                    <span className='block truncate text-[14px] font-semibold'>
                      {college.college_name}
                    </span>
                    <span className='block truncate text-[12.5px] text-ink-muted'>
                      {[
                        ENTITY[college.entity_type],
                        college.code && `code ${college.code}`,
                        college.city,
                        college.managed_by_name && `also managed by ${college.managed_by_name}`
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                    </span>
                  </span>
                  <span className='hidden shrink-0 text-right text-[12.5px] text-ink-muted lg:block'>
                    {plural(college.document_count, 'document')},{' '}
                    {plural(college.user_count, 'person', 'people')}
                    {college.open_escalations > 0 && (
                      <span className='block'>
                        {plural(college.open_escalations, 'open question')}
                      </span>
                    )}
                  </span>
                  {!college.is_active && <StatusBadge tone='neutral' label='Off' />}
                </button>
                {canEdit && college.can_edit && (
                  <IconButton
                    title={`Add a unit under ${college.college_name}`}
                    icon={<Plus />}
                    className='ml-3'
                    onClick={() => setOpened({ college: null, parentId: college.id })}
                  />
                )}
              </div>
            </li>
          )
        })}
      </ul>
      {opened && (
        <UnitDrawer
          key={`${opened.college?.id}-${opened.parentId}`}
          opened={opened}
          onClose={() => setOpened(null)}
        />
      )}
    </div>
  )
}

export default CollegesPage
