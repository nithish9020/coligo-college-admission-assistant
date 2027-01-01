import { RichText } from '@/components/common/RichText'
import { dateTime } from '@/lib/format'
import type { ChatTurn } from '@/lib/types'
import { cn } from '@/lib/utils'

const STAFF = '[Counselor Reply]: '

/** A student chat as staff read it: student left, assistant and staff right. */
export const ChatLog = ({ turns }: { turns: ChatTurn[] }) => (
  <ol className='space-y-3'>
    {turns.map((turn) => {
      const student = turn.role === 'user'
      const staff = turn.content.startsWith(STAFF)
      return (
        <li key={turn.id} className={cn('w-fit max-w-[88%]', !student && 'ml-auto')}>
          <div
            className={cn(
              'rounded-[22px] px-4 py-2.5',
              student
                ? 'rounded-bl-md bg-hover'
                : staff
                  ? 'rounded-br-md bg-pass-soft'
                  : 'rounded-br-md bg-brand-soft'
            )}
          >
            <RichText text={staff ? turn.content.slice(STAFF.length) : turn.content} />
          </div>
          <p className={cn('mt-1 px-2 text-[11.5px] text-ink-muted', !student && 'text-right')}>
            {student ? 'Student' : staff ? 'Staff' : 'Assistant'}, {dateTime(turn.created_at)}
          </p>
        </li>
      )
    })}
  </ol>
)
