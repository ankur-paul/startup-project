import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'
import type { Answer, AnswerStyle, DisplayStatus, Question } from './types'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export const STYLE_LABELS: Record<AnswerStyle, string> = {
  short: 'Short',
  detailed: 'Detailed',
  step_by_step: 'Step-by-step',
  with_mechanism: 'With mechanism',
  custom: 'Custom',
}

export const BUILT_IN_STYLES: AnswerStyle[] = ['short', 'detailed', 'step_by_step', 'with_mechanism']

export function styleLabel(style: AnswerStyle, customName?: string | null) {
  return style === 'custom' ? customName || 'Custom' : STYLE_LABELS[style]
}

export function styleKey(style: AnswerStyle, customName?: string | null) {
  return style === 'custom' ? `custom:${customName ?? ''}` : style
}

const STATUS_RANK: Record<DisplayStatus, number> = {
  verified: 3,
  unverified: 2,
  used_unreviewed: 1,
  none: 0,
}

/** "The best status among its Answers" (QuestionRow, PLAN §4). */
export function bestStatus(q: Pick<Question, 'answers'>): DisplayStatus {
  let best: DisplayStatus = 'none'
  for (const a of q.answers) if (STATUS_RANK[a.status] > STATUS_RANK[best]) best = a.status
  return best
}

export function findAnswer(q: Question | undefined, style: AnswerStyle, customName?: string | null): Answer | undefined {
  return q?.answers.find((a) => a.style === style && (style !== 'custom' || a.customStyleName === customName))
}

export function formatDate(iso: string) {
  const d = new Date(iso)
  const now = new Date()
  const sameDay = d.toDateString() === now.toDateString()
  if (sameDay) return d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  if (d.toDateString() === yesterday.toDateString()) return 'Yesterday'
  return d.toLocaleDateString(undefined, {
    day: 'numeric',
    month: 'short',
    year: d.getFullYear() === now.getFullYear() ? undefined : 'numeric',
  })
}

/** Strip Markdown/LaTeX noise for one-line previews and titles. */
export function plainText(md: string) {
  return md
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
    .replace(/\\ce\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}/g, '$1')
    .replace(/[*_#>`$]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
}

export function plural(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`
}
