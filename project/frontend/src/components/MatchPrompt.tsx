import type { Question } from '@/lib/types'
import { styleLabel } from '@/lib/utils'
import { Button } from './ui/button'
import { ChemText } from './ChemText'
import { StatusBadge } from './StatusBadge'

/**
 * "This looks like a question you've already answered." The Teacher decides;
 * Same reuses the stored Verified Answer, Different lets the AI draft a new one.
 */
export function MatchPrompt({
  newQuestion,
  candidate,
  onDecide,
  busy,
  disabled,
  heading = "This looks like a question you've already answered",
  showNewAnswers,
}: {
  newQuestion: Pick<Question, 'body'> & Partial<Pick<Question, 'answers'>>
  candidate: Question
  onDecide: (d: 'same' | 'different') => void
  busy?: 'same' | 'different' | null
  /** Not ready for a choice yet (the reply is still streaming). */
  disabled?: boolean
  heading?: string
  showNewAnswers?: boolean
}) {
  return (
    <section className="rounded-2xl border border-line bg-surface p-5" aria-label="Possible match">
      <h3 className="mb-4 text-[15px] font-semibold">{heading}</h3>
      <div className="grid gap-3 md:grid-cols-2">
        <Side label="New question" body={newQuestion.body} answers={showNewAnswers ? newQuestion.answers : undefined} />
        <Side label="In your bank" body={candidate.body} answers={candidate.answers} accent />
      </div>
      <p className="mt-4 text-sm text-muted">
        Same question? Your Verified Answer will be used. Different? It stays a separate Question.
      </p>
      <div className="mt-3 flex gap-2">
        <Button variant="primary" onClick={() => onDecide('same')} loading={busy === 'same'} disabled={!!busy || disabled}>
          Same question
        </Button>
        <Button onClick={() => onDecide('different')} loading={busy === 'different'} disabled={!!busy || disabled}>
          Different
        </Button>
      </div>
    </section>
  )
}

function Side({
  label,
  body,
  answers,
  accent,
}: {
  label: string
  body: string
  answers?: Question['answers']
  accent?: boolean
}) {
  return (
    <div className={`rounded-xl border px-4 py-3 ${accent ? 'border-line-strong bg-surface-2/50' : 'border-line'}`}>
      <div className="mb-1.5 text-xs font-medium text-muted">{label}</div>
      <ChemText compact>{body}</ChemText>
      {answers && answers.length > 0 && (
        <div className="mt-3 space-y-2 border-t border-line pt-3">
          {answers.map((a) => (
            <details key={a.id} className="group">
              <summary className="flex cursor-pointer list-none items-center gap-2 text-sm [&::-webkit-details-marker]:hidden">
                <span className="inline-block text-muted transition-transform group-open:rotate-90">▸</span>
                <span className="font-medium">{styleLabel(a.style, a.customStyleName)}</span>
                <StatusBadge status={a.status} size="sm" />
              </summary>
              <div className="mt-2 pl-5">
                <ChemText compact>{a.body}</ChemText>
              </div>
            </details>
          ))}
        </div>
      )}
    </div>
  )
}
