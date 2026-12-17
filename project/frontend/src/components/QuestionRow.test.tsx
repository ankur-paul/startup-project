import { describe, expect, it } from 'vitest'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { Answer, AnswerStyle, Question, ReviewData, VerificationStatus } from '@/lib/types'
import { keys } from '@/lib/queries'
import { QuestionRow } from './QuestionRow'

const answer = (style: AnswerStyle, status: VerificationStatus, customStyleName?: string) =>
  ({ id: `a-${style}-${customStyleName ?? ''}`, style, status, customStyleName }) as Answer

const question = (id: string, answers: Answer[], chapter = 'Haloalkanes') =>
  ({ id, body: `Question ${id}`, chapter, topics: [], answers, similarQuestionIds: [], usedInPaperIds: [] }) as unknown as Question

function render(q: Question, review?: ReviewData) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } })
  if (review) qc.setQueryData(keys.review, review)
  return renderToStaticMarkup(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <QuestionRow question={q} to={`/bank/questions/${q.id}`} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const text = (html: string) => html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim()

describe('QuestionRow', () => {
  it('shows the status that needs attention, and each style with its icon', () => {
    const html = render(question('q1', [answer('short', 'unverified'), answer('step_by_step', 'verified')]))
    expect(text(html)).toBe('Question q1 Haloalkanes · Short Unverified · Step-by-step Verified Unverified')
    expect(html).not.toContain('answers')
  })

  it('shows at most three styles, then +N', () => {
    const html = render(
      question('q2', [
        answer('short', 'verified'),
        answer('detailed', 'verified'),
        answer('step_by_step', 'verified'),
        answer('with_mechanism', 'verified'),
        answer('custom', 'verified', 'Viva'),
      ]),
    )
    expect(text(html)).toBe('Question q2 Haloalkanes · Short Verified · Detailed Verified · Step-by-step Verified · +2 Verified')
  })

  it('shows only the chapter and Needs an answer with no Answers', () => {
    expect(text(render(question('q3', [])))).toBe('Question q3 Haloalkanes Needs an answer')
  })

  it('links a Question in a pending Possible Duplicate to Review, outside the row link', () => {
    const q = question('q4', [answer('short', 'verified')])
    const other = question('q5', [])
    const review: ReviewData = {
      answersToCheck: [],
      possibleDuplicates: [{ id: 'dup1', newQuestion: other, candidate: q }],
      importResults: [],
    }
    const html = render(q, review)
    expect(html).toContain('href="/review?item=d:dup1"')
    // Two separate links, never one inside the other.
    expect(html.match(/<a /g)).toHaveLength(2)
    expect(html).toMatch(/<\/a>.*<a [^>]*href="\/review\?item=d:dup1"/s)
    expect(text(render(question('q6', [answer('short', 'verified')]), review))).not.toContain('Possible duplicate')
  })

  it('shows no duplicate link while Review has not loaded', () => {
    expect(render(question('q7', [answer('short', 'verified')]))).not.toContain('Possible duplicate')
  })
})
