import type { ReactNode } from 'react'
import { Link } from 'react-router'
import type { Question } from '@/lib/types'
import { useReview } from '@/lib/queries'
import { ATTENTION_EDGE, attentionStatus, cn, sortByStyle, styleKey, styleLabel } from '@/lib/utils'
import { ChemText } from './ChemText'
import { StatusBadge, StatusIcon } from './StatusBadge'

const MAX_STYLES = 3

/**
 * One line in a list: Question (2 lines); chapter, each Answer Style with its status icon, and a link to a pending
 * Possible Duplicate; the status that most needs attention (PLAN §4, ASSUMPTIONS A36).
 *
 * The whole row is clickable, but the duplicate link can't sit inside the row's own link, so the row link is
 * stretched over the row with `::after` and the duplicate link is lifted above it.
 */
export function QuestionRow({
  question,
  to,
  state,
  onClick,
  trailing,
  hideChapter,
  className,
}: {
  question: Question
  /** In a list already grouped by chapter, so the chapter would only repeat the heading. */
  hideChapter?: boolean
  to?: string
  /** Router state for the link, e.g. where the Bank was, for the Question page's Back link. */
  state?: unknown
  onClick?: () => void
  trailing?: ReactNode
  className?: string
}) {
  const duplicateId = usePendingDuplicate(question.id)
  const status = attentionStatus(question)
  const answers = sortByStyle(question.answers)
  const shown = answers.slice(0, MAX_STYLES)
  const more = answers.length - shown.length

  const meta: ReactNode[] = []
  if (question.chapter && !hideChapter) meta.push(<span key="chapter">{question.chapter}</span>)
  for (const a of shown)
    meta.push(
      <span key={styleKey(a.style, a.customStyleName)} className="inline-flex items-center gap-1">
        {styleLabel(a.style, a.customStyleName)}
        <StatusIcon status={a.status} />
      </span>,
    )
  if (more > 0) meta.push(<span key="more">+{more}</span>)
  if (duplicateId)
    meta.push(
      <Link
        key="duplicate"
        to={`/review?item=d:${duplicateId}`}
        className="relative z-10 rounded-sm underline-offset-2 hover:text-unverified hover:underline"
      >
        Possible duplicate
      </Link>,
    )

  const stretch = cn(
    'text-left after:absolute after:inset-0 after:rounded-xl after:content-[""]',
    'focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:outline-offset-2 focus-visible:after:outline-accent',
  )
  const body = (
    <ChemText compact className="line-clamp-2 text-[15px]">
      {question.body}
    </ChemText>
  )

  return (
    <div className="flex items-center gap-2">
      <div
        className={cn(
          'relative -mx-3 flex flex-1 flex-col items-start gap-2 rounded-xl px-3 py-3.5 transition-colors hover:bg-surface',
          // On a phone the badge goes under the Question, so the Question gets the full width.
          'sm:flex-row sm:items-center sm:gap-4',
          ATTENTION_EDGE[status],
          className,
        )}
      >
        <div className="w-full min-w-0 flex-1">
          {to ? (
            <Link to={to} state={state} className={cn(stretch, 'block')}>
              {body}
            </Link>
          ) : (
            <button type="button" onClick={onClick} className={cn(stretch, 'block w-full')}>
              {body}
            </button>
          )}
          {meta.length > 0 && (
            // Each item stays on one line and carries the dot before it, so a narrow screen wraps between items
            // and never leaves a dot alone at the end of a line.
            <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted">
              {meta.map((m, i) => (
                <span key={i} className="inline-flex items-center gap-2 whitespace-nowrap">
                  {i > 0 && <span aria-hidden>·</span>}
                  {m}
                </span>
              ))}
            </div>
          )}
        </div>
        <StatusBadge status={status} />
      </div>
      {trailing}
    </div>
  )
}

/** The id of a pending Possible Duplicate this Question is part of. Nothing while Review loads or if it fails. */
function usePendingDuplicate(questionId: string) {
  const review = useReview()
  return review.data?.possibleDuplicates.find((d) => d.newQuestion.id === questionId || d.candidate.id === questionId)
    ?.id
}
