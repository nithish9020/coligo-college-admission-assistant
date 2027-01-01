import { useState } from 'react'
import { Check } from 'lucide-react'
import { Drawer } from '@/components/common/Drawer'
import { TextArea } from '@/components/common/Field'
import { SelectDropdown } from '@/components/common/SelectDropdown'
import { Button } from '@/components/ui/button'
import { api } from '@/lib/api'
import { categoryOptions } from '@/lib/format'
import { collegeOptions, useAction, useColleges } from '@/lib/hooks'
import type { Category, Visibility } from '@/lib/types'
import { VisibilityChoice } from './visibility'

/** One question and its answer, saved so the assistant can use it. */
export const AnswerDrawer = ({
  question,
  answer = '',
  collegeId,
  gapId,
  onClose
}: {
  question: string
  answer?: string
  collegeId: number | null
  gapId?: number
  onClose: () => void
}) => {
  const { data: colleges = [] } = useColleges()
  const [form, setForm] = useState({
    question,
    answer,
    college: collegeId ? String(collegeId) : '',
    category: '' as Category | '',
    visibility: 'PUBLIC' as Visibility
  })
  const college = form.college || (colleges.length === 1 ? String(colleges[0].id) : '')
  const save = useAction(
    () =>
      api.post('/answers', {
        question: form.question,
        answer: form.answer,
        college_id: Number(college),
        category: form.category,
        visibility: form.visibility,
        gap_id: gapId
      }),
    { done: 'Saved. The assistant can use it in a moment.', then: onClose }
  )
  const ready =
    form.question.trim().length > 2 && form.answer.trim().length > 1 && college && form.category
  return (
    <Drawer
      title='Teach the assistant'
      description='The next student who asks this gets your answer. It is kept under Documents.'
      onClose={onClose}
      footer={
        <>
          <Button variant='plain' onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={!ready || save.isPending} onClick={() => save.mutate(undefined)}>
            <Check /> Save answer
          </Button>
        </>
      }
    >
      <div className='space-y-5'>
        <TextArea
          label='Question'
          rows={2}
          maxLength={500}
          value={form.question}
          onChange={(e) => setForm({ ...form, question: e.target.value })}
        />
        <TextArea
          label='Answer'
          rows={6}
          maxLength={5000}
          hint='Take out names, phone numbers and anything about one student.'
          value={form.answer}
          onChange={(e) => setForm({ ...form, answer: e.target.value })}
        />
        <SelectDropdown
          label='College'
          labelPosition='top'
          fullWidth
          searchable={colleges.length > 8}
          value={college}
          onChange={(value) => setForm({ ...form, college: value })}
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
      </div>
    </Drawer>
  )
}
