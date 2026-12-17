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

/** Higher needs the Teacher more. `none` only applies when there are no Answers at all. */
const ATTENTION_RANK: Record<Answer['status'], number> = {
  used_unreviewed: 3,
  unverified: 2,
  verified: 1,
}

/** The status among its Answers that most needs attention (QuestionRow, PLAN §4, ASSUMPTIONS A36). */
export function attentionStatus(q: Pick<Question, 'answers'>): DisplayStatus {
  let worst: DisplayStatus = 'none'
  for (const a of q.answers) if (worst === 'none' || ATTENTION_RANK[a.status] > ATTENTION_RANK[worst]) worst = a.status
  return worst
}

/** Built-in styles in `BUILT_IN_STYLES` order, then custom ones by name. */
export function sortByStyle<T extends Pick<Answer, 'style' | 'customStyleName'>>(answers: T[]): T[] {
  const rank = (a: T) => (a.style === 'custom' ? BUILT_IN_STYLES.length : BUILT_IN_STYLES.indexOf(a.style))
  return [...answers].sort(
    (a, b) =>
      rank(a) - rank(b) ||
      styleLabel(a.style, a.customStyleName).localeCompare(styleLabel(b.style, b.customStyleName), undefined, {
        sensitivity: 'base',
      }),
  )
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

/**
 * A chapter's tile, styled like an element in the periodic table: a two-letter symbol and one of six hues.
 * "Aldehydes & Ketones" → "Ak", "Equilibrium" → "Eq". The hue comes from the name, so a chapter keeps its colour.
 */
export function chapterSymbol(chapter: string) {
  const [a = '', b = ''] = chapter.match(/[A-Za-z]+/g) ?? []
  if (!a) return '?'
  return a[0]!.toUpperCase() + (b ? b[0]! : (a[1] ?? '')).toLowerCase()
}

export function chapterHue(chapter: string) {
  let h = 0
  for (const ch of chapter.toLowerCase()) h = (h * 31 + ch.charCodeAt(0)) >>> 0
  return (h % 6) + 1
}

/**
 * A coloured stripe down the left edge of a row, so what needs the teacher's attention stands out. Verified rows get
 * none: they are done. The badge beside the row still says the status in words. The parent must be `relative`.
 */
const EDGE = "before:absolute before:inset-y-3 before:left-0 before:w-[3px] before:rounded-full before:content-['']"
export const ATTENTION_EDGE: Record<DisplayStatus, string> = {
  used_unreviewed: `${EDGE} before:bg-used`,
  unverified: `${EDGE} before:bg-unverified`,
  none: `${EDGE} before:bg-line-strong`,
  verified: '',
}
