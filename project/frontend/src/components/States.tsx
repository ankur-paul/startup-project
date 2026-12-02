import type { ReactNode } from 'react'
import { RotateCw } from 'lucide-react'
import { Button } from './ui/button'
import { Skeleton } from './ui/misc'
import { ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'

/** One sentence, one action, no big illustrations (PLAN §4). */
export function EmptyState({
  icon,
  title,
  action,
  className,
}: {
  icon?: ReactNode
  title: ReactNode
  action?: ReactNode
  className?: string
}) {
  return (
    <div className={cn('flex flex-col items-center px-6 py-16 text-center', className)}>
      {icon && <div className="mb-3 text-muted [&>svg]:size-6">{icon}</div>}
      <p className="max-w-sm text-[15px] text-muted">{title}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

/** Plain words near where it happened, with Try again. Never raw errors (PLAN §9). */
export function ErrorState({ error, onRetry, className }: { error: unknown; onRetry?: () => void; className?: string }) {
  const msg = error instanceof ApiError ? error.message : 'Something went wrong while loading this.'
  return (
    <div
      role="alert"
      className={cn('flex flex-wrap items-center gap-3 rounded-xl border border-line bg-surface px-4 py-3 text-sm', className)}
    >
      <span className="flex-1 text-muted">{msg}</span>
      {onRetry && (
        <Button size="sm" onClick={onRetry}>
          <RotateCw className="size-3.5" /> Try again
        </Button>
      )}
    </div>
  )
}

export function RowSkeletons({ count = 5 }: { count?: number }) {
  return (
    <div className="divide-y divide-line" aria-busy="true" aria-label="Loading">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="flex items-center gap-4 py-4">
          <div className="flex-1 space-y-2">
            <Skeleton className="h-4 w-[80%]" />
            <Skeleton className="h-3 w-24" />
          </div>
          <Skeleton className="h-6 w-20 rounded-full" />
        </div>
      ))}
    </div>
  )
}
