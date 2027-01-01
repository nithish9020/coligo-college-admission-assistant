import { Globe, Lock } from 'lucide-react'
import type { Visibility } from '@/lib/types'
import { cn } from '@/lib/utils'

export const VisibilityChoice = ({
  value,
  onChange
}: {
  value: Visibility
  onChange: (v: Visibility) => void
}) => (
  <fieldset>
    <legend className='mb-1.5 text-[12.5px] font-semibold text-ink/80'>Who can find it</legend>
    <div className='grid gap-2 sm:grid-cols-2'>
      {(
        [
          ['PUBLIC', Globe, 'Students and staff', 'The student assistant may quote it'],
          ['INTERNAL', Lock, 'Staff only', 'Never used to answer students']
        ] as const
      ).map(([key, Icon, label, hint]) => (
        <label
          key={key}
          className={cn(
            'flex cursor-pointer gap-3 rounded-3xl border p-3.5 transition-colors has-focus-visible:ring-4 has-focus-visible:ring-brand/12',
            value === key ? 'border-brand bg-brand-soft' : 'border-hairline hover:bg-hover'
          )}
        >
          <input
            type='radio'
            name='visibility'
            className='sr-only'
            checked={value === key}
            onChange={() => onChange(key)}
          />
          <Icon className='mt-0.5 h-4 w-4 shrink-0 text-brand' />
          <span>
            <span className='block text-[13px] font-semibold'>{label}</span>
            <span className='block text-[12px] text-ink-muted'>{hint}</span>
          </span>
        </label>
      ))}
    </div>
  </fieldset>
)
