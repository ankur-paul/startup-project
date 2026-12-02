import { Link } from 'react-router'
import type { ReactNode } from 'react'
import type { Question } from '@/lib/types'
import { bestStatus, cn, plural } from '@/lib/utils'
import { ChemText } from './ChemText'
import { StatusBadge } from './StatusBadge'

/** One line in a list: Question (2 lines), chapter, best status, Answer count (PLAN §4). */
export function QuestionRow({
  question,
  to,
  state,
  onClick,
  trailing,
  className,
}: {
  question: Question
  to?: string
  /** Router state for the link, e.g. where the Bank was, for the Question page's Back link. */
  state?: unknown
  onClick?: () => void
  trailing?: ReactNode
  className?: string
}) {
  const inner = (
    <>
      <div className="min-w-0 flex-1">
        <ChemText compact className="line-clamp-2 text-[15px]">
          {question.body}
        </ChemText>
        <div className="mt-1 flex items-center gap-2 text-xs text-muted">
          {question.chapter && <span>{question.chapter}</span>}
          {question.chapter && question.answers.length > 0 && <span aria-hidden>·</span>}
          {question.answers.length > 0 && <span>{plural(question.answers.length, 'answer')}</span>}
        </div>
      </div>
      <StatusBadge status={bestStatus(question)} />
    </>
  )
  const cls = cn(
    'group flex items-center gap-4 rounded-xl px-3 py-3.5 -mx-3 text-left transition-colors hover:bg-surface',
    className,
  )
  return (
    <div className="flex items-center gap-2">
      {to ? (
        <Link to={to} state={state} className={cn(cls, 'flex-1')}>
          {inner}
        </Link>
      ) : (
        <button type="button" onClick={onClick} className={cn(cls, 'flex-1')}>
          {inner}
        </button>
      )}
      {trailing}
    </div>
  )
}
