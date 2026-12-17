import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { ArrowLeft, ArrowRight, CheckCheck, FileText, X } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { invalidateBank, keys, queryClient, useReview } from '@/lib/queries'
import type { Answer, AnswerToCheck, DisplayStatus, ImportResult, PossibleDuplicate, ReviewData } from '@/lib/types'
import { ATTENTION_EDGE, cn, styleLabel } from '@/lib/utils'
import { AnswerCard } from '@/components/AnswerCard'
import { ChemText } from '@/components/ChemText'
import { MatchPrompt } from '@/components/MatchPrompt'
import { StatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { PageHeader, Textarea } from '@/components/ui/misc'
import { EmptyState, ErrorState, RowSkeletons } from '@/components/States'
import { useToast } from '@/components/Toast'

type ReviewItem =
  | { kind: 'answer'; key: string; data: AnswerToCheck }
  | { kind: 'duplicate'; key: string; data: PossibleDuplicate }
  | { kind: 'import'; key: string; data: ImportResult }

function flatten(d: ReviewData): ReviewItem[] {
  return [
    ...d.answersToCheck.map((x) => ({ kind: 'answer' as const, key: `a:${x.answer.id}`, data: x })),
    ...d.possibleDuplicates.map((x) => ({ kind: 'duplicate' as const, key: `d:${x.id}`, data: x })),
    ...d.importResults.map((x) => ({ kind: 'import' as const, key: `i:${x.id}`, data: x })),
  ]
}

export function ReviewPage() {
  const review = useReview()
  const [params, setParams] = useSearchParams()
  const focusKey = params.get('item')
  const items = useMemo(() => (review.data ? flatten(review.data) : []), [review.data])

  const open = (key: string | null) => setParams(key ? { item: key } : {}, { replace: !!focusKey && !!key })

  if (focusKey && review.data)
    return <FocusMode items={items} focusKey={focusKey} onOpen={open} />

  return (
    <div className="mx-auto max-w-[820px] px-6 py-8 lg:px-10">
      <PageHeader title="Review" sub={items.length ? 'Check these before they reach students.' : undefined} />
      {review.isPending && <RowSkeletons />}
      {review.isError && <ErrorState error={review.error} onRetry={() => review.refetch()} />}
      {review.data && items.length === 0 && (
        <EmptyState icon={<CheckCheck />} title="Nothing to review. You're all caught up." />
      )}
      {review.data && (
        <div className="space-y-10">
          <Group
            title="Answers to check"
            count={review.data.answersToCheck.length}
            first={items.find((i) => i.kind === 'answer')?.key}
            onStart={open}
          >
            {review.data.answersToCheck.map((x) => (
              <Row key={x.answer.id} onClick={() => open(`a:${x.answer.id}`)} tone={x.answer.status}>
                <div className="w-full min-w-0 flex-1">
                  <ChemText compact className="line-clamp-2">
                    {x.question.body}
                  </ChemText>
                  <div className="mt-1 text-xs text-muted">
                    {styleLabel(x.answer.style, x.answer.customStyleName)}
                    {x.question.chapter && ` · ${x.question.chapter}`}
                  </div>
                </div>
                <StatusBadge status={x.answer.status} />
              </Row>
            ))}
          </Group>
          <Group
            title="Possible duplicates"
            count={review.data.possibleDuplicates.length}
            first={items.find((i) => i.kind === 'duplicate')?.key}
            onStart={open}
          >
            {review.data.possibleDuplicates.map((x) => (
              <Row key={x.id} onClick={() => open(`d:${x.id}`)}>
                <div className="min-w-0 flex-1">
                  <ChemText compact className="line-clamp-1">
                    {x.newQuestion.body}
                  </ChemText>
                  <div className="mt-1 flex gap-1 text-xs text-muted">
                    <span className="shrink-0">looks like</span>
                    <ChemText compact inline className="line-clamp-1 font-sans text-xs">
                      {x.candidate.body}
                    </ChemText>
                  </div>
                </div>
              </Row>
            ))}
          </Group>
          <Group
            title="Import results"
            count={review.data.importResults.length}
            first={items.find((i) => i.kind === 'import')?.key}
            onStart={open}
          >
            {review.data.importResults.map((x) => (
              <Row key={x.id} onClick={() => open(`i:${x.id}`)} tone={x.answerMd ? undefined : 'none'}>
                <div className="w-full min-w-0 flex-1">
                  <ChemText compact className="line-clamp-2">
                    {x.questionMd}
                  </ChemText>
                  <div className="mt-1 flex items-center gap-1 text-xs text-muted">
                    <FileText className="size-3" /> {x.filename}
                  </div>
                </div>
                {!x.answerMd && <StatusBadge status="none" />}
              </Row>
            ))}
          </Group>
        </div>
      )}
    </div>
  )
}

function Group({
  title,
  count,
  first,
  onStart,
  children,
}: {
  title: string
  count: number
  first?: string
  onStart: (k: string) => void
  children: React.ReactNode
}) {
  if (!count) return null
  return (
    <section>
      <div className="mb-2 flex items-baseline gap-3 border-b border-line pb-2">
        <h2 className="text-[15px] font-semibold">{title}</h2>
        <span className="text-sm text-muted tabular-nums">{count}</span>
        <div className="flex-1" />
        {first && (
          <Button variant="link" size="sm" onClick={() => onStart(first)}>
            Start reviewing <ArrowRight className="size-3.5" />
          </Button>
        )}
      </div>
      <div>{children}</div>
    </section>
  )
}

function Row({ children, onClick, tone }: { children: React.ReactNode; onClick: () => void; tone?: DisplayStatus }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        'relative -mx-3 flex w-[calc(100%+1.5rem)] flex-col items-start gap-2 rounded-xl px-3 py-3 text-left hover:bg-surface sm:flex-row sm:items-center sm:gap-4',
        tone && ATTENTION_EDGE[tone],
      )}
    >
      {children}
    </button>
  )
}

// ── focus mode: one item at a time, auto-advance after acting ────────────────

function FocusMode({ items, focusKey, onOpen }: { items: ReviewItem[]; focusKey: string; onOpen: (k: string | null) => void }) {
  // Remember the order we started with so the position survives refetches.
  const [order, setOrder] = useState(() => items.map((i) => i.key))
  const [done, setDone] = useState<Set<string>>(new Set())
  useEffect(() => {
    setOrder((o) => [...o, ...items.map((i) => i.key).filter((k) => !o.includes(k))])
  }, [items])

  const byKey = new Map(items.map((i) => [i.key, i]))
  const remaining = order.filter((k) => !done.has(k) && byKey.has(k))
  const idx = remaining.indexOf(focusKey)
  const item = byKey.get(focusKey)

  const next = () => {
    const after = remaining.slice(idx + 1)[0] ?? remaining.filter((k) => k !== focusKey)[0]
    onOpen(after ?? null)
  }
  const prev = () => idx > 0 && onOpen(remaining[idx - 1])

  const acted = () => {
    setDone((d) => new Set(d).add(focusKey))
    const after = remaining.slice(idx + 1)[0] ?? remaining.filter((k) => k !== focusKey)[0]
    invalidateBank()
    onOpen(after ?? null)
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      if (t.closest('input, textarea, [role="menu"], [role="dialog"]')) return
      if (e.key === 'ArrowRight' || e.key === 'j') next()
      if (e.key === 'ArrowLeft' || e.key === 'k') prev()
      if (e.key === 'Escape') onOpen(null)
    }
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  })

  return (
    <div className="mx-auto max-w-[900px] px-6 py-6 lg:px-10">
      <div className="mb-6 flex items-center gap-2">
        <Button variant="ghost" size="sm" onClick={() => onOpen(null)}>
          <X className="size-4" /> Close
        </Button>
        <div className="flex-1 text-center text-sm text-muted tabular-nums">
          {item ? `${idx + 1} of ${remaining.length}` : ''}
          {item && <span className="ml-2">· {item.kind === 'answer' ? 'Answer to check' : item.kind === 'duplicate' ? 'Possible duplicate' : 'Import result'}</span>}
        </div>
        <Button variant="ghost" size="sm" onClick={prev} disabled={idx <= 0} aria-label="Previous">
          <ArrowLeft className="size-4" /> Previous
        </Button>
        <Button variant="ghost" size="sm" onClick={next} disabled={remaining.length <= 1} aria-label="Next">
          Next <ArrowRight className="size-4" />
        </Button>
      </div>
      {!item ? (
        <EmptyState
          icon={<CheckCheck />}
          title={remaining.length ? 'This item was already handled.' : "Nothing to review. You're all caught up."}
          action={
            <Button variant="primary" onClick={() => onOpen(remaining[0] ?? null)}>
              {remaining.length ? 'Go to the next one' : 'Back to Review'}
            </Button>
          }
        />
      ) : item.kind === 'answer' ? (
        <AnswerFocus key={item.key} item={item.data} onActed={acted} />
      ) : item.kind === 'duplicate' ? (
        <DuplicateFocus key={item.key} item={item.data} onActed={acted} />
      ) : (
        <ImportFocus key={item.key} item={item.data} onActed={acted} />
      )}
    </div>
  )
}

function AnswerFocus({ item, onActed }: { item: AnswerToCheck; onActed: () => void }) {
  const [answer, setAnswer] = useState<Answer>(item.answer)
  return (
    <div>
      <div className="mb-5">
        <Link to={`/bank/questions/${item.question.id}`} className="text-xs text-muted hover:underline">
          {item.question.chapter ?? 'Question'}
        </Link>
        <ChemText className="mt-1 text-[1.2rem] leading-snug">{item.question.body}</ChemText>
      </div>
      {answer.status === 'used_unreviewed' && (
        <p className="mb-3 rounded-xl bg-used-bg px-4 py-2.5 text-sm text-used">
          This Answer already went out in an exported Paper without being checked.
        </p>
      )}
      <AnswerCard
        answer={answer}
        onChange={setAnswer}
        onActed={(k) => k === 'approved' && setTimeout(onActed, 350)}
        onDeleted={onActed}
      />
    </div>
  )
}

function DuplicateFocus({ item, onActed }: { item: PossibleDuplicate; onActed: () => void }) {
  const [busy, setBusy] = useState<'same' | 'different' | null>(null)
  const toast = useToast()
  return (
    <MatchPrompt
      heading="Are these the same question?"
      newQuestion={item.newQuestion}
      candidate={item.candidate}
      showNewAnswers
      busy={busy}
      onDecide={async (decision) => {
        setBusy(decision)
        try {
          await api.matchDecision({ newQuestionId: item.newQuestion.id, candidateQuestionId: item.candidate.id, decision })
          toast({ message: decision === 'same' ? 'Merged into the Question in your bank' : 'Kept as separate Questions' })
          onActed()
        } catch (e) {
          toast({ message: e instanceof ApiError ? e.message : 'That did not work. Try again.', tone: 'error' })
        } finally {
          setBusy(null)
        }
      }}
    />
  )
}

function ImportFocus({ item, onActed }: { item: ImportResult; onActed: () => void }) {
  const [q, setQ] = useState(item.questionMd)
  const [a, setA] = useState(item.answerMd ?? '')
  const [busy, setBusy] = useState<'accept' | 'discard' | null>(null)
  const toast = useToast()
  const run = async (kind: 'accept' | 'discard') => {
    setBusy(kind)
    try {
      if (kind === 'accept') await api.acceptImportResult(item.id, { questionMd: q, answerMd: a.trim() ? a : null })
      else await api.discardImportResult(item.id)
      queryClient.invalidateQueries({ queryKey: keys.review })
      toast({
        message:
          kind === 'accept'
            ? `Added to your bank${a.trim() ? ` as ${item.ownCheckedWork ? 'Verified' : 'Unverified'}` : ''}`
            : 'Discarded',
      })
      onActed()
    } catch (e) {
      toast({ message: e instanceof ApiError ? e.message : 'That did not work. Try again.', tone: 'error' })
    } finally {
      setBusy(null)
    }
  }
  return (
    <div className="rounded-2xl border border-line bg-surface p-5">
      <div className="mb-4 flex items-center gap-2 text-sm text-muted">
        <FileText className="size-4" /> From <span className="font-medium text-ink">{item.filename}</span>
      </div>
      <p className="mb-4 text-sm text-muted">
        We couldn't recognise this file's layout, so the AI pulled these out. Check the wording is exactly yours.
        {item.answerMd && ` Accepted, the Answer comes in ${item.ownCheckedWork ? 'Verified' : 'Unverified'}, as chosen at Import.`}
      </p>
      <div className="grid gap-5 lg:grid-cols-2">
        <Field label="Question" value={q} onChange={setQ} rows={3} />
        <Field label={`Answer${item.answerMd ? ` · ${styleLabel(item.styleGuess)}` : ''}`} value={a} onChange={setA} rows={6} placeholder="No answer was found. Leave empty to add the Question alone." />
      </div>
      <div className="mt-5 flex gap-2">
        <Button variant="primary" onClick={() => run('accept')} loading={busy === 'accept'} disabled={!!busy || !q.trim()}>
          Accept
        </Button>
        <Button variant="ghost" onClick={() => run('discard')} loading={busy === 'discard'} disabled={!!busy}>
          Discard
        </Button>
      </div>
    </div>
  )
}

function Field({
  label,
  value,
  onChange,
  rows,
  placeholder,
}: {
  label: string
  value: string
  onChange: (v: string) => void
  rows: number
  placeholder?: string
}) {
  const id = `f-${label.replace(/\W/g, '')}`
  return (
    <div className="space-y-2">
      <label htmlFor={id} className="text-xs font-medium text-muted">
        {label}
      </label>
      <Textarea id={id} value={value} onChange={(e) => onChange(e.target.value)} rows={rows} placeholder={placeholder} className="font-mono text-[13px]" />
      {value.trim() && (
        <div className={cn('rounded-lg bg-surface-2/60 px-3 py-2')}>
          <ChemText compact>{value}</ChemText>
        </div>
      )}
    </div>
  )
}

