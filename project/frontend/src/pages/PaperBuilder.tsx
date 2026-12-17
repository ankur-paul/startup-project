import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useQueries, useQuery } from '@tanstack/react-query'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  closestCenter,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core'
import {
  SortableContext,
  arrayMove,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { ArrowLeft, Check, ChevronDown, Eye, GripVertical, PanelRightOpen, Plus, Search, Sparkles, PenLine, Trash2, X } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { invalidateBank, keys, queryClient, useQuestions } from '@/lib/queries'
import { useExportPaper } from '@/lib/useExportPaper'
import { ExportMenu } from '@/components/ExportMenu'
import type { Answer, AnswerStyle, DisplayStatus, PaperItem, Question } from '@/lib/types'
import { BUILT_IN_STYLES, cn, findAnswer, plural, STYLE_LABELS, styleKey, styleLabel } from '@/lib/utils'
import { AnswerCard } from '@/components/AnswerCard'
import { AnswerEditor } from '@/components/AnswerEditor'
import { ChemText } from '@/components/ChemText'
import { StatusBadge } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Menu, MenuItem } from '@/components/ui/menu'
import { Input, Skeleton } from '@/components/ui/misc'
import { EmptyState, ErrorState } from '@/components/States'
import { useToast } from '@/components/Toast'

type Row = PaperItem & { key: string }
let rk = 0
const toRow = (i: PaperItem): Row => ({ ...i, key: `r${++rk}` })

export function PaperBuilderPage() {
  const { id = '' } = useParams()
  // A fresh builder per Paper, so nothing (rows, pending saves) carries over to the next one.
  return <PaperBuilder key={id} id={id} />
}

function PaperBuilder({ id }: { id: string }) {
  const [params] = useSearchParams()
  // Fetch on every open: the builder seeds its list from this once, then owns it and saves it.
  const paper = useQuery({ queryKey: keys.paper(id), queryFn: () => api.paper(id), refetchOnMount: 'always' })
  const navigate = useNavigate()
  const toast = useToast()

  const [title, setTitle] = useState('')
  const [rows, setRows] = useState<Row[]>([])
  const [loaded, setLoaded] = useState(false)
  const [panelOpen, setPanelOpen] = useState(true)
  const [expanded, setExpanded] = useState<string | null>(null)
  const [flash, setFlash] = useState<Set<string>>(new Set())
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')
  const [previewOpen, setPreviewOpen] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const titleRef = useRef<HTMLInputElement>(null)

  // Seed local state once, from the server's copy (not a cached one that may be out of date).
  useEffect(() => {
    if (!loaded && paper.isSuccess && !paper.isFetching) {
      setTitle(paper.data.title)
      setRows(paper.data.items.map(toRow))
      setLoaded(true)
      if (params.get('new')) setTimeout(() => titleRef.current?.select(), 50)
    }
  }, [loaded, paper.isSuccess, paper.isFetching, paper.data, params])

  // The Questions come from GET /questions/:id, shared with the Question page's cache.
  const questionIds = useMemo(() => [...new Set(rows.map((r) => r.questionId))], [rows])
  const questionQueries = useQueries({
    queries: questionIds.map((qid) => ({ queryKey: keys.question(qid), queryFn: () => api.question(qid) })),
  })
  const questions: Record<string, Question> = {}
  const questionErrors: Record<string, unknown> = {}
  questionIds.forEach((qid, i) => {
    const r = questionQueries[i]
    if (r?.data) questions[qid] = r.data
    else if (r?.isError) questionErrors[qid] = r.error
  })
  const questionsLoading = questionQueries.some((r) => r.isPending)

  // Autosave. `edits` counts local changes and `saved` is the count the server has; saves run one
  // at a time, in order, each with the full list (reordering is one PUT, backend PLAN §9).
  const edits = useRef(0)
  const saved = useRef(0)
  const chain = useRef<Promise<void>>(Promise.resolve())
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const latest = useRef({ title, rows })
  latest.current = { title, rows }

  /** Save now if anything changed. Resolves true once the server has every change. */
  const flush = useCallback((): Promise<boolean> => {
    clearTimeout(timer.current)
    const v = edits.current
    if (v > saved.current) {
      const body = {
        title: latest.current.title.trim() || 'Untitled Paper',
        items: latest.current.rows.map(({ questionId, answerStyle, customStyleName }) => ({ questionId, answerStyle, customStyleName })),
      }
      chain.current = chain.current.then(async () => {
        if (saved.current >= v) return
        try {
          const fresh = await api.updatePaper(id, body)
          saved.current = v
          // Keep the cache in step, so reopening this Paper shows what was saved.
          queryClient.setQueryData(keys.paper(id), fresh)
          queryClient.invalidateQueries({ queryKey: keys.papers })
          setSaveState(edits.current > saved.current ? 'saving' : 'saved')
        } catch {
          setSaveState('error')
        }
      })
    }
    return chain.current.then(() => saved.current >= edits.current)
  }, [id])

  useEffect(() => {
    if (edits.current === saved.current) return
    setSaveState('saving')
    timer.current = setTimeout(flush, 450)
    return () => clearTimeout(timer.current)
  }, [rows, title, flush])

  // Leaving the page saves what's still waiting; closing the tab first asks.
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (edits.current > saved.current) e.preventDefault()
    }
    window.addEventListener('beforeunload', warn)
    return () => {
      window.removeEventListener('beforeunload', warn)
      void flush()
    }
  }, [flush])

  /** For Export and Preview: wait for the last save; stop if it failed. */
  const saveFirst = useCallback(async () => {
    setSaveState((s) => (edits.current > saved.current ? 'saving' : s))
    const ok = await flush()
    if (!ok) toast({ message: "Couldn't save your last changes. Check your connection and try again.", tone: 'error' })
    return ok
  }, [flush, toast])

  const exp = useExportPaper(id, { prepare: saveFirst })

  const change = (fn: (r: Row[]) => Row[]) => {
    edits.current++
    setRows(fn)
  }

  const answerFor = (r: Row) => findAnswer(questions[r.questionId], r.answerStyle, r.customStyleName)
  const statusFor = (r: Row): DisplayStatus => answerFor(r)?.status ?? 'none'

  const counts = { verified: 0, unverified: 0, used: 0, none: 0 }
  for (const r of rows) {
    const s = statusFor(r)
    if (s === 'verified') counts.verified++
    else if (s === 'used_unreviewed') counts.used++
    else if (s === 'none') counts.none++
    else counts.unverified++
  }

  // Answer changes go into the shared Question cache; invalidateBank() then refetches it.
  const updateQuestion = (qid: string, fn: (q: Question) => Question) =>
    queryClient.setQueryData<Question>(keys.question(qid), (q) => (q ? fn(q) : q))
  const setAnswer = (a: Answer) =>
    updateQuestion(a.questionId, (q) => {
      const exists = q.answers.some((x) => x.id === a.id)
      return { ...q, answers: exists ? q.answers.map((x) => (x.id === a.id ? a : x)) : [...q.answers, a] }
    })

  const addQuestion = (q: Question) => {
    const best = q.answers.find((a) => a.status === 'verified') ?? q.answers[0]
    if (!queryClient.getQueryData(keys.question(q.id))) queryClient.setQueryData(keys.question(q.id), q)
    change((rs) => [...rs, toRow({ questionId: q.id, answerStyle: best?.style ?? 'short', customStyleName: best?.customStyleName })])
    toast({ message: 'Added to the Paper' })
  }

  const highlight = (keysToFlash: string[]) => {
    setFlash(new Set(keysToFlash))
    const first = document.getElementById(`row-${keysToFlash[0]}`)
    first?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    setTimeout(() => setFlash(new Set()), 2600)
  }

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  )
  const onDragEnd = (e: DragEndEvent) => {
    const { active, over } = e
    if (!over || active.id === over.id) return
    change((rs) => arrayMove(rs, rs.findIndex((r) => r.key === active.id), rs.findIndex((r) => r.key === over.id)))
  }

  if (!loaded && paper.isError)
    return (
      <div className="px-8 py-8">
        <ErrorState error={paper.error} onRetry={() => paper.refetch()} />
      </div>
    )
  if (!loaded)
    return (
      <div className="space-y-3 px-8 py-8">
        <Skeleton className="h-8 w-80" />
        {Array.from({ length: 5 }).map((_, i) => (
          <Skeleton key={i} className="h-14 w-full max-w-3xl" />
        ))}
      </div>
    )
  const inPaper = new Set(rows.map((r) => r.questionId))
  const exportDialog = exp.unverified

  return (
    <div className="flex h-full flex-col">
      <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line px-5">
        <Link to="/papers" className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-ink" aria-label="Back to Papers">
          <ArrowLeft className="size-4" /> <span className="max-md:hidden">Papers</span>
        </Link>
        <input
          ref={titleRef}
          value={title}
          onChange={(e) => {
            edits.current++
            setTitle(e.target.value)
          }}
          onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
          aria-label="Paper title"
          className="min-w-0 flex-1 rounded-md bg-transparent px-2 py-1 text-[16px] font-semibold hover:bg-surface-2 focus:bg-surface focus:ring-2 focus:ring-accent/30 focus:outline-none"
        />
        <span className="text-xs text-muted" aria-live="polite">
          {saveState === 'saving' ? 'Saving…' : saveState === 'saved' ? 'Saved' : saveState === 'error' ? "Couldn't save" : ''}
        </span>
        {!panelOpen && (
          <Button variant="ghost" size="sm" onClick={() => setPanelOpen(true)}>
            <PanelRightOpen className="size-4" /> Add questions
          </Button>
        )}
        <Menu>
          <MenuItem icon={<Trash2 />} danger onSelect={() => setConfirmDelete(true)}>
            Delete Paper
          </MenuItem>
        </Menu>
      </header>

      <div className="flex min-h-0 flex-1">
        <div className="min-w-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-[860px] px-5 py-5">
            {rows.length === 0 ? (
              <EmptyState
                title="This Paper has no Questions yet. Search your bank on the right and click + to add them."
                action={
                  !panelOpen && (
                    <Button variant="primary" onClick={() => setPanelOpen(true)}>
                      Add questions
                    </Button>
                  )
                }
              />
            ) : (
              <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
                <SortableContext items={rows.map((r) => r.key)} strategy={verticalListSortingStrategy}>
                  <ol className="space-y-1.5">
                    {rows.map((r, i) => (
                      <SortableRow
                        key={r.key}
                        row={r}
                        index={i}
                        question={questions[r.questionId]}
                        questionError={questionErrors[r.questionId]}
                        answer={answerFor(r)}
                        status={statusFor(r)}
                        expanded={expanded === r.key}
                        flash={flash.has(r.key)}
                        onToggle={() => setExpanded((k) => (k === r.key ? null : r.key))}
                        onStyle={(style, customStyleName) =>
                          change((rs) => rs.map((x) => (x.key === r.key ? { ...x, answerStyle: style, customStyleName } : x)))
                        }
                        onRemove={() => {
                          const before = rows
                          change((rs) => rs.filter((x) => x.key !== r.key))
                          toast({
                            message: 'Removed from the Paper',
                            action: { label: 'Undo', onClick: () => change(() => before) },
                          })
                        }}
                        onAnswer={setAnswer}
                        onAnswerDeleted={(a) =>
                          updateQuestion(a.questionId, (q) => ({ ...q, answers: q.answers.filter((x) => x.id !== a.id) }))
                        }
                      />
                    ))}
                  </ol>
                </SortableContext>
              </DndContext>
            )}
          </div>
        </div>
        {panelOpen && <AddPanel inPaper={inPaper} onAdd={addQuestion} onClose={() => setPanelOpen(false)} />}
      </div>

      <footer className="flex shrink-0 flex-wrap items-center gap-3 border-t border-line bg-surface px-5 py-3">
        <p className="flex-1 text-sm">
          <span className="font-medium">{plural(rows.length, 'Question')}</span>
          {rows.length > 0 && questionsLoading && <span className="text-muted"> · Loading…</span>}
          {rows.length > 0 && !questionsLoading && (
            <span className="text-muted">
              {' '}
              · <span className="text-verified">{counts.verified} Verified</span>
              {counts.unverified > 0 && (
                <>
                  {' '}
                  · <span className="text-unverified">{counts.unverified} Unverified</span>
                </>
              )}
              {counts.used > 0 && (
                <>
                  {' '}
                  · <span className="text-used">{counts.used} Used Unreviewed</span>
                </>
              )}
              {counts.none > 0 && <> · {counts.none} need an answer</>}
            </span>
          )}
        </p>
        <Button onClick={() => setPreviewOpen(true)} disabled={!rows.length}>
          <Eye className="size-4" /> Preview
        </Button>
        <ExportMenu
          variant="primary"
          label="Export"
          onPick={exp.start}
          busy={exp.busy && !exp.unverified}
          disabled={!rows.length}
        />
      </footer>

      {exportDialog && (
        <Dialog
          open
          onOpenChange={(o) => !o && exp.dismiss()}
          title={`${plural(exportDialog.length, 'Answer')} in this Paper ${exportDialog.length === 1 ? "isn't" : "aren't"} verified yet.`}
          description="Students should only get Answers you've checked. If you export anyway, these are marked Used Unreviewed."
          footer={
            <>
              <Button onClick={exp.exportAnyway} loading={exp.exporting}>
                Export anyway
              </Button>
              <Button
                variant="primary"
                onClick={() => {
                  const ks = rows.filter((r) => exportDialog.some((u) => u.questionId === r.questionId)).map((r) => r.key)
                  exp.dismiss()
                  setTimeout(() => highlight(ks), 150)
                }}
              >
                Review them
              </Button>
            </>
          }
        >
          <ul className="divide-y divide-line">
            {exportDialog.map((u) => {
              const r = rows.find((x) => x.questionId === u.questionId)
              const q = questions[u.questionId]
              const n = r ? rows.indexOf(r) + 1 : 0
              return (
                <li key={u.questionId}>
                  <button
                    type="button"
                    className="flex w-full items-center gap-3 py-2.5 text-left text-sm hover:text-accent"
                    onClick={() => {
                      exp.dismiss()
                      if (r) {
                        setExpanded(r.key)
                        setTimeout(() => highlight([r.key]), 150)
                      }
                    }}
                  >
                    <span className="w-5 text-muted tabular-nums">{n}</span>
                    <span className="min-w-0 flex-1">
                      {q && (
                        <ChemText inline compact className="line-clamp-1 font-sans text-sm">
                          {q.body}
                        </ChemText>
                      )}
                    </span>
                    <StatusBadge status={r ? statusFor(r) : 'none'} size="sm" />
                  </button>
                </li>
              )
            })}
          </ul>
        </Dialog>
      )}

      {previewOpen && (
        <PreviewDialog
          paperId={id}
          title={title.trim() || 'Untitled Paper'}
          rows={rows}
          statusFor={statusFor}
          saveFirst={saveFirst}
          onClose={() => setPreviewOpen(false)}
        />
      )}

      <Dialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title="Delete this Paper?"
        description="The Questions and Answers stay in your bank."
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirmDelete(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              onClick={async () => {
                try {
                  await api.deletePaper(id)
                  invalidateBank()
                  navigate('/papers')
                  toast({ message: 'Paper deleted' })
                } catch (e) {
                  toast({ message: e instanceof ApiError ? e.message : 'Could not delete.', tone: 'error' })
                }
              }}
            >
              Delete
            </Button>
          </>
        }
      />
    </div>
  )
}

function SortableRow({
  row,
  index,
  question,
  questionError,
  answer,
  status,
  expanded,
  flash,
  onToggle,
  onStyle,
  onRemove,
  onAnswer,
  onAnswerDeleted,
}: {
  row: Row
  index: number
  question?: Question
  questionError?: unknown
  answer?: Answer
  status: DisplayStatus
  expanded: boolean
  flash: boolean
  onToggle: () => void
  onStyle: (s: AnswerStyle, custom?: string) => void
  onRemove: () => void
  onAnswer: (a: Answer) => void
  onAnswerDeleted: (a: Answer) => void
}) {
  const navigate = useNavigate()
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } = useSortable({ id: row.key })
  const toast = useToast()
  const [writing, setWriting] = useState(false)
  const [drafting, setDrafting] = useState(false)

  const styles: { style: AnswerStyle; custom?: string }[] = [
    ...BUILT_IN_STYLES.map((s) => ({ style: s })),
    ...(question?.answers.filter((a) => a.style === 'custom').map((a) => ({ style: 'custom' as const, custom: a.customStyleName })) ?? []),
  ]
  const label = (s: AnswerStyle, c?: string) => styleLabel(s, c)

  const draft = async () => {
    if (!question) return
    setDrafting(true)
    try {
      const a = await api.draftAnswer(question.id, row.answerStyle, row.customStyleName)
      onAnswer(a)
      invalidateBank()
    } catch (e) {
      toast({ message: e instanceof ApiError ? e.message : 'Could not write a draft.', tone: 'error' })
    } finally {
      setDrafting(false)
    }
  }

  return (
    <li
      id={`row-${row.key}`}
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className={cn(
        'rounded-xl border border-transparent bg-bg',
        expanded && 'border-line bg-surface',
        isDragging && 'relative z-10 border-line bg-surface shadow-pop',
        flash && 'flash-row ring-2 ring-unverified/60',
      )}
    >
      <div className="flex items-start gap-2 px-2 py-2.5">
        <span className="w-6 pt-0.5 text-right text-sm text-muted tabular-nums">{index + 1}</span>
        <button
          ref={setActivatorNodeRef}
          type="button"
          {...attributes}
          {...listeners}
          aria-label={`Reorder question ${index + 1}. Press space, then arrow keys.`}
          className="mt-0.5 cursor-grab rounded p-0.5 text-muted hover:bg-surface-2 hover:text-ink active:cursor-grabbing"
        >
          <GripVertical className="size-4" />
        </button>
        <button type="button" onClick={onToggle} aria-expanded={expanded} className="min-w-0 flex-1 text-left">
          {question ? (
            <ChemText compact className={cn('text-[15px]', !expanded && 'line-clamp-2')}>
              {question.body}
            </ChemText>
          ) : questionError instanceof ApiError && questionError.status === 404 ? (
            <span className="text-sm text-muted">This Question is no longer in your bank.</span>
          ) : questionError ? (
            <span className="text-sm text-muted">Couldn't load this Question.</span>
          ) : (
            <Skeleton className="h-5 w-full max-w-md" />
          )}
        </button>
        <div className="flex shrink-0 items-center gap-2">
          <Menu
            align="end"
            label="Answer Style for this Paper"
            trigger={
              <button
                type="button"
                className="inline-flex h-7 items-center gap-1 rounded-md px-2 text-xs text-muted hover:bg-surface-2 hover:text-ink"
                aria-label={`Answer Style: ${label(row.answerStyle, row.customStyleName)}`}
              >
                {label(row.answerStyle, row.customStyleName)} <ChevronDown className="size-3" />
              </button>
            }
          >
            {styles.map((s) => {
              const a = findAnswer(question, s.style, s.custom)
              const selected = styleKey(s.style, s.custom) === styleKey(row.answerStyle, row.customStyleName)
              return (
                <MenuItem key={styleKey(s.style, s.custom)} onSelect={() => onStyle(s.style, s.custom)}>
                  <span className="w-4">{selected && <Check className="size-3.5 text-accent" />}</span>
                  <span className="flex-1">{s.style === 'custom' ? s.custom : STYLE_LABELS[s.style]}</span>
                  <StatusBadge status={a?.status ?? 'none'} size="sm" className="ml-3" />
                </MenuItem>
              )
            })}
          </Menu>
          <StatusBadge status={status} size="sm" />
          <Menu>
            <MenuItem icon={<Trash2 />} onSelect={onRemove}>
              Remove from Paper
            </MenuItem>
            {question && (
              <MenuItem onSelect={() => navigate(`/bank/questions/${question.id}`)}>Open in Bank</MenuItem>
            )}
          </Menu>
        </div>
      </div>
      {expanded && question && (
        <div className="px-4 pb-4 pl-[60px]">
          {answer ? (
            <AnswerCard answer={answer} onChange={onAnswer} hideStyle onDeleted={() => onAnswerDeleted(answer)} />
          ) : writing ? (
            <AnswerEditor
              header={<span className="text-sm font-medium">New answer · {label(row.answerStyle, row.customStyleName)}</span>}
              onCancel={() => setWriting(false)}
              onSave={async (body, approve) => {
                const a = await api.writeAnswer(question.id, row.answerStyle, body, approve, row.customStyleName)
                onAnswer(a)
                invalidateBank()
                setWriting(false)
              }}
            />
          ) : (
            <div className="flex flex-wrap items-center gap-3 rounded-xl border border-dashed border-line-strong px-4 py-3">
              <StatusBadge status="none" />
              <span className="flex-1 text-sm text-muted">No {label(row.answerStyle, row.customStyleName)} answer yet.</span>
              <Button size="sm" onClick={draft} loading={drafting}>
                {!drafting && <Sparkles className="size-3.5" />} Draft with AI
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setWriting(true)}>
                <PenLine className="size-3.5" /> Write it myself
              </Button>
            </div>
          )}
        </div>
      )}
    </li>
  )
}

function AddPanel({ inPaper, onAdd, onClose }: { inPaper: Set<string>; onAdd: (q: Question) => void; onClose: () => void }) {
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  useEffect(() => {
    const t = setTimeout(() => setQ(text.trim()), 250)
    return () => clearTimeout(t)
  }, [text])
  const results = useQuestions({ q: q || undefined, limit: 50 })
  return (
    <aside className="flex w-[340px] shrink-0 flex-col border-l border-line bg-surface max-lg:w-[300px]" aria-label="Add questions">
      <div className="flex items-center justify-between px-4 pt-4 pb-2">
        <h2 className="text-sm font-semibold">Add questions</h2>
        <button type="button" onClick={onClose} className="rounded-md p-1 text-muted hover:bg-surface-2 hover:text-ink" aria-label="Close panel">
          <X className="size-4" />
        </button>
      </div>
      <div className="relative px-4 pb-3">
        <Search className="pointer-events-none absolute top-1/2 left-7 size-4 -translate-y-[60%] text-muted" />
        <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Search your bank" className="pl-9" aria-label="Search your bank" />
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
        {results.isPending && <p className="px-2 text-sm text-muted">Searching…</p>}
        {results.isError && <ErrorState error={results.error} onRetry={() => results.refetch()} className="mx-2" />}
        {results.data?.length === 0 && <p className="px-2 py-4 text-sm text-muted">No Questions match.</p>}
        <ul>
          {results.data?.map((r) => {
            const added = inPaper.has(r.id)
            const best = r.answers.find((a) => a.status === 'verified') ?? r.answers[0]
            return (
              <li key={r.id} className="flex items-start gap-2 rounded-lg px-2 py-2 hover:bg-surface-2/60">
                <div className="min-w-0 flex-1">
                  <ChemText compact className="line-clamp-2 text-sm">
                    {r.body}
                  </ChemText>
                  <div className="mt-1">
                    <StatusBadge status={best?.status ?? 'none'} size="sm" />
                  </div>
                </div>
                <button
                  type="button"
                  disabled={added}
                  onClick={() => onAdd(r)}
                  aria-label={added ? 'Already in this Paper' : 'Add to Paper'}
                  className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-lg border border-line-strong text-ink hover:border-accent hover:text-accent disabled:border-transparent disabled:text-verified"
                >
                  {added ? <Check className="size-4" /> : <Plus className="size-4" />}
                </button>
              </li>
            )
          })}
        </ul>
      </div>
    </aside>
  )
}

function PreviewDialog({
  paperId,
  title,
  rows,
  statusFor,
  saveFirst,
  onClose,
}: {
  paperId: string
  title: string
  rows: Row[]
  statusFor: (r: Row) => DisplayStatus
  saveFirst: () => Promise<boolean>
  onClose: () => void
}) {
  const [tab, setTab] = useState<'qp' | 'ak'>('qp')
  const [state, setState] = useState<{ html?: { questionPaperHtml: string; answerKeyHtml: string }; error?: unknown }>({})
  const load = useCallback(async () => {
    setState({})
    // The preview is built from the saved Paper, so save the last edits first.
    if (!(await saveFirst())) {
      setState({ error: new ApiError(0, 'not_saved', "Couldn't save your last changes, so the preview would be out of date.") })
      return
    }
    try {
      setState({ html: await api.preview(paperId) })
    } catch (error) {
      setState({ error })
    }
  }, [paperId, saveFirst])
  useEffect(() => {
    void load()
  }, [load])
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Preview"
      description="How the two Word files will look."
      className="w-[min(96vw,1000px)]"
    >
      <div role="tablist" className="mb-4 inline-flex rounded-lg bg-surface-2 p-0.5">
        {(
          [
            ['qp', 'Question Paper'],
            ['ak', 'Answer Key'],
          ] as const
        ).map(([k, l]) => (
          <button
            key={k}
            role="tab"
            aria-selected={tab === k}
            onClick={() => setTab(k)}
            className={cn('h-8 rounded-md px-3 text-sm', tab === k ? 'bg-surface font-medium shadow-sm' : 'text-muted')}
          >
            {l}
          </button>
        ))}
      </div>
      <div className="flex gap-5 max-md:flex-col">
        <div className="min-w-0 flex-1 rounded-lg border border-line bg-[#f3f3f0] p-4 dark:bg-[#0c0c0b]">
          {state.error ? (
            <ErrorState error={state.error} onRetry={load} />
          ) : !state.html ? (
            <div className="mx-auto max-w-[640px] space-y-3 bg-white p-10">
              <Skeleton className="mx-auto h-5 w-64 bg-[#eee]" />
              <Skeleton className="h-4 w-full bg-[#eee]" />
              <Skeleton className="h-4 w-[90%] bg-[#eee]" />
            </div>
          ) : (
            <article className="paper-doc mx-auto max-w-[640px] px-10 py-10 shadow-sm">
              <header className="doc-head">
                <h1>{title}</h1>
                <p>{tab === 'qp' ? 'Question Paper' : 'Answer Key'}</p>
              </header>
              <div
                // HTML from the backend's export pipeline: Pandoc with raw HTML turned off.
                dangerouslySetInnerHTML={{ __html: tab === 'qp' ? state.html.questionPaperHtml : state.html.answerKeyHtml }}
              />
            </article>
          )}
        </div>
        <aside className="w-[190px] shrink-0 max-md:w-full" aria-label="Answer status">
          <h3 className="mb-2 text-xs font-medium text-muted">Answer status</h3>
          <ol className="space-y-1.5">
            {rows.map((r, i) => (
              <li key={r.key} className="flex items-center gap-2 text-sm">
                <span className="w-6 text-right text-muted tabular-nums">Q{i + 1}</span>
                <StatusBadge status={statusFor(r)} size="sm" />
              </li>
            ))}
          </ol>
        </aside>
      </div>
    </Dialog>
  )
}
