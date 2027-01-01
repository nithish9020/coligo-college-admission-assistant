import React from 'react'
import { cn } from '@/lib/utils'

export type LoadingSkeletonProps = {
  rows?: number
  columns?: number
  className?: string
}

const shimmer =
  'relative overflow-hidden rounded-full bg-hairline-soft after:absolute after:inset-0 after:-translate-x-full after:animate-[shimmer_1.4s_infinite] after:bg-gradient-to-r after:from-transparent after:via-white/80 after:to-transparent'

export const LoadingSkeleton: React.FC<LoadingSkeletonProps> = ({
  rows = 5,
  columns = 7,
  className
}) => {
  return (
    <div
      className={cn(
        'w-full overflow-hidden rounded-[26px] border border-hairline-soft bg-white',
        className
      )}
    >
      <style>{'@keyframes shimmer{100%{transform:translateX(100%)}}'}</style>
      <div className='flex h-11 items-center gap-5 border-b border-hairline px-5'>
        {Array.from({ length: columns }).map((_, idx) => (
          <div key={idx} className={cn(shimmer, 'h-2.5 max-w-[96px] flex-1')} />
        ))}
      </div>

      <div className='animate-pulse'>
        {Array.from({ length: rows }).map((_, rowIdx) => (
          <div
            key={rowIdx}
            className='flex h-[60px] items-center gap-5 border-b border-dashed border-hairline px-5 last:border-b-0'
          >
            <div className={cn(shimmer, 'h-8 w-8 shrink-0')} />
            {Array.from({ length: columns - 1 }).map((_, colIdx) => (
              <div
                key={colIdx}
                className={cn(
                  shimmer,
                  'h-3 flex-1',
                  colIdx === 0 && 'max-w-[160px]',
                  colIdx === 1 && 'max-w-[120px]',
                  colIdx === 2 && 'max-w-[90px]',
                  colIdx === 3 && 'max-w-[70px]',
                  colIdx >= 4 && 'max-w-[100px]'
                )}
              />
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}
