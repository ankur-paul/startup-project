import { AlertCircle, AlertTriangle, Check, Circle } from 'lucide-react'
import type { DisplayStatus } from '@/lib/types'
import { cn } from '@/lib/utils'

// Colour + icon + word, never colour alone (PLAN §2.3, §10).
// Verified is the quiet badge: no fill and no left padding, so the ones that need work stand out (A37).
export const STATUS_META: Record<DisplayStatus, { label: string; Icon: typeof Check; cls: string; text: string }> = {
  verified: { label: 'Verified', Icon: Check, cls: 'text-verified pl-0', text: 'text-verified' },
  unverified: { label: 'Unverified', Icon: AlertCircle, cls: 'bg-unverified-bg text-unverified', text: 'text-unverified' },
  used_unreviewed: { label: 'Used Unreviewed', Icon: AlertTriangle, cls: 'bg-used-bg text-used', text: 'text-used' },
  none: { label: 'Needs an answer', Icon: Circle, cls: 'bg-none-bg text-none', text: 'text-none' },
}

export function StatusBadge({ status, className, size = 'md' }: { status: DisplayStatus; className?: string; size?: 'sm' | 'md' }) {
  const m = STATUS_META[status]
  return (
    <span
      className={cn(
        'inline-flex shrink-0 items-center gap-1 rounded-full font-medium whitespace-nowrap',
        size === 'md' ? 'h-6 px-2 text-xs' : 'h-5 px-1.5 text-[11px]',
        m.cls,
        className,
      )}
    >
      <m.Icon className={size === 'md' ? 'size-3.5' : 'size-3'} strokeWidth={2.5} aria-hidden />
      {m.label}
    </span>
  )
}

/** Icon only, with an accessible label — for tight spots like style tabs. */
export function StatusIcon({ status, className }: { status: DisplayStatus; className?: string }) {
  const m = STATUS_META[status]
  return (
    <span className={cn('inline-flex', m.text, className)} title={m.label}>
      <m.Icon className="size-3.5" strokeWidth={2.5} aria-hidden />
      <span className="sr-only">{m.label}</span>
    </span>
  )
}
