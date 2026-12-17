import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router'
import { ArrowLeft, ChevronRight, PenLine, Plus, Sparkles, Trash2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { invalidateBank, keys, queryClient, usePapers, useQuestion } from '@/lib/queries'
import type { Answer, AnswerStyle, Question } from '@/lib/types'
import { BUILT_IN_STYLES, cn, plural, STYLE_LABELS, styleKey, styleLabel } from '@/lib/utils'
import { AnswerCard } from '@/components/AnswerCard'
import { AnswerEditor } from '@/components/AnswerEditor'
import { ChapterTile } from '@/components/ChapterTile'
import { ChemText } from '@/components/ChemText'
import { StatusIcon } from '@/components/StatusBadge'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Menu, MenuItem, MenuLabel, MenuSeparator, SubMenu } from '@/components/ui/menu'
import { Input, Skeleton } from '@/components/ui/misc'
import { EmptyState, ErrorState } from '@/components/States'
import { useToast } from '@/components/Toast'

type NewAnswer = { style: AnswerStyle; customStyleName?: string; mode: 'write' | 'draft' }

/** Question detail as a full page, used everywhere (PLAN §5.3). */
export function QuestionPage() {
  const { id } = useParams()
  const [params, setParams] = useSearchParams()
  const q = useQuestion(id)
  const navigate = useNavigate()
  const bankHref = useBankHref()
  const toast = useToast()
  const [creating, setCreating] = useState<NewAnswer | null>(null)
  const [drafting, setDrafting] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [customFor, setCustomFor] = useState<'write' | 'draft' | null>(null)

  const tab = params.get('style')
  const setTab = (k: string) => setParams({ style: k }, { replace: true })

  const answers = q.data?.answers ?? []
  const active = answers.find((a) => styleKey(a.style, a.customStyleName) === tab) ?? answers[0]

  const setAnswer = (a: Answer) =>
    queryClient.setQueryData<Question>(keys.question(id!), (old) =>
      old ? { ...old, answers: old.answers.map((x) => (x.id === a.id ? a : x)) } : old,
    )

  const startNew = async (n: NewAnswer) => {
    if (n.mode === 'write') {
      setCreating(n)
      return
    }
    setDrafting(true)
    try {
      const a = await api.draftAnswer(id!, n.style, n.customStyleName)
      await invalidateBank()
      setTab(styleKey(a.style, a.customStyleName))
      toast({ message: 'Draft written. It is Unverified until you approve it.' })
    } catch (e) {
      toast({ message: e instanceof ApiError ? e.message : 'Could not write a draft.', tone: 'error' })
    } finally {
      setDrafting(false)
    }
  }

  if (q.isPending) return <QuestionSkeleton />
  if (q.isError)
    return (
      <div className="mx-auto max-w-[860px] px-6 py-8 lg:px-10">
        <BackLink />
        <ErrorState error={q.error} onRetry={() => q.refetch()} className="mt-6" />
      </div>
    )
  const question = q.data
  const used = new Set(answers.map((a) => styleKey(a.style, a.customStyleName)))
  const missing = BUILT_IN_STYLES.filter((s) => !used.has(s))

  const addMenu = (mode: 'write' | 'draft') => (
    <>
      {missing.map((s) => (
        <MenuItem key={s} onSelect={() => startNew({ style: s, mode })}>
          {STYLE_LABELS[s]}
        </MenuItem>
      ))}
      <MenuSeparator />
      <MenuItem onSelect={() => setCustomFor(mode)}>Custom…</MenuItem>
    </>
  )

  return (
    <div className="mx-auto max-w-[860px] px-6 py-8 lg:px-10">
      <div className="mb-6 flex items-center justify-between">
        <BackLink />
        <Menu>
          <MenuItem icon={<Trash2 />} danger onSelect={() => setConfirmDelete(true)}>
            Delete Question
          </MenuItem>
        </Menu>
      </div>

      <ChemText className="text-[1.3rem] leading-snug">{question.body}</ChemText>
      <Tags question={question} />

      {creating ? (
        <div className="mt-8">
          <AnswerEditor
            header={<span className="text-sm font-medium">New answer · {styleLabel(creating.style, creating.customStyleName)}</span>}
            onCancel={() => setCreating(null)}
            onSave={async (body, approve) => {
              const a = await api.writeAnswer(id!, creating.style, body, approve, creating.customStyleName)
              await invalidateBank()
              setCreating(null)
              setTab(styleKey(a.style, a.customStyleName))
              toast({ message: approve ? 'Saved and approved' : 'Saved as Unverified' })
            }}
          />
        </div>
      ) : answers.length === 0 ? (
        <div className="mt-8 rounded-2xl border border-dashed border-line-strong">
          <EmptyState
            title="No answer yet."
            action={
              <div className="flex flex-wrap justify-center gap-2">
                <Button variant="primary" onClick={() => setCreating({ style: 'short', mode: 'write' })}>
                  <PenLine className="size-4" /> Write an answer
                </Button>
                <Button onClick={() => startNew({ style: 'step_by_step', mode: 'draft' })} loading={drafting}>
                  {!drafting && <Sparkles className="size-4" />} Draft with AI
                </Button>
              </div>
            }
          />
        </div>
      ) : (
        <div className="mt-8">
          <div role="tablist" aria-label="Answer Styles" className="mb-3 flex flex-wrap items-center gap-1.5">
            {answers.map((a) => {
              const k = styleKey(a.style, a.customStyleName)
              const selected = a.id === active?.id
              return (
                <button
                  key={a.id}
                  role="tab"
                  aria-selected={selected}
                  onClick={() => setTab(k)}
                  className={cn(
                    'inline-flex h-8 items-center gap-1.5 rounded-lg px-3 text-sm transition-colors',
                    selected ? 'bg-surface font-medium shadow-[0_0_0_1px_var(--border-strong)]' : 'text-muted hover:bg-surface-2 hover:text-ink',
                  )}
                >
                  {styleLabel(a.style, a.customStyleName)}
                  <StatusIcon status={a.status} />
                </button>
              )
            })}
            <Menu
              align="start"
              trigger={
                <button
                  type="button"
                  disabled={drafting}
                  className="inline-flex h-8 items-center gap-1 rounded-lg px-2.5 text-sm text-muted hover:bg-surface-2 hover:text-ink disabled:opacity-60"
                >
                  <Plus className="size-4" /> {drafting ? 'Drafting…' : 'Add style'}
                </button>
              }
            >
              <MenuLabel>Add another style</MenuLabel>
              <SubMenu label="Write it myself" icon={<PenLine />}>
                {addMenu('write')}
              </SubMenu>
              <SubMenu label="Draft with AI" icon={<Sparkles />}>
                {addMenu('draft')}
              </SubMenu>
            </Menu>
          </div>
          {active && (
            <AnswerCard
              key={active.id}
              answer={active}
              hideStyle
              onChange={setAnswer}
              onDeleted={() => {
                setParams({}, { replace: true })
                q.refetch()
              }}
            />
          )}
        </div>
      )}

      <div className="mt-10 space-y-1 border-t border-line pt-4">
        <Expander label="Similar questions" count={question.similarQuestionIds.length}>
          {question.similarQuestionIds.map((sid) => (
            <QuestionLink key={sid} id={sid} />
          ))}
        </Expander>
        <Expander label="Used in Papers" count={question.usedInPaperIds.length}>
          <PaperLinks ids={question.usedInPaperIds} />
        </Expander>
      </div>

      <Dialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title="Delete this Question?"
        description={
          question.usedInPaperIds.length
            ? `It and its ${plural(answers.length, 'Answer')} will be removed from your bank and from ${plural(question.usedInPaperIds.length, 'Paper')}.`
            : `It and its ${plural(answers.length, 'Answer')} will be removed from your bank.`
        }
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirmDelete(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              onClick={async () => {
                try {
                  await api.deleteQuestion(question.id)
                  invalidateBank()
                  toast({ message: 'Question deleted' })
                  navigate(bankHref)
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
      {customFor && (
        <CustomStyle
          taken={answers.filter((a) => a.style === 'custom').map((a) => a.customStyleName ?? '')}
          onClose={() => setCustomFor(null)}
          onSubmit={(name) => {
            const mode = customFor
            setCustomFor(null)
            startNew({ style: 'custom', customStyleName: name, mode })
          }}
        />
      )}
    </div>
  )
}

/** Back to the Bank as the Teacher left it: the Bank passes its search and filters as link state. */
function useBankHref() {
  const state = useLocation().state as { bankSearch?: string } | null
  return state?.bankSearch ? `/bank?${state.bankSearch}` : '/bank'
}

function BackLink() {
  const bankHref = useBankHref()
  return (
    <Link to={bankHref} className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-ink">
      <ArrowLeft className="size-4" /> Bank
    </Link>
  )
}

/** Tags are AI-set, unverified, low-key; "edit tags" changes them inline. */
function Tags({ question }: { question: Question }) {
  const [editing, setEditing] = useState(false)
  const [chapter, setChapter] = useState(question.chapter ?? '')
  const [topics, setTopics] = useState(question.topics.join(', '))
  const toast = useToast()
  useEffect(() => {
    setChapter(question.chapter ?? '')
    setTopics(question.topics.join(', '))
  }, [question])
  if (!editing)
    return (
      <div className="mt-2 flex flex-wrap items-center gap-x-2 text-sm text-muted">
        {question.chapter && (
          <span className="inline-flex items-center gap-1.5">
            <ChapterTile chapter={question.chapter} size="sm" />
            {question.chapter}
          </span>
        )}
        {question.topics.map((t) => (
          <span key={t} className="before:mr-2 before:content-['·']">
            {t}
          </span>
        ))}
        <button type="button" onClick={() => setEditing(true)} className="ml-1 text-xs text-accent hover:underline">
          edit tags
        </button>
      </div>
    )
  const save = async () => {
    try {
      const updated = await api.updateTags(question.id, {
        chapter: chapter.trim(),
        topics: topics.split(',').map((t) => t.trim()).filter(Boolean),
      })
      queryClient.setQueryData(keys.question(question.id), updated)
      invalidateBank()
      setEditing(false)
    } catch (e) {
      toast({ message: e instanceof ApiError ? e.message : 'Could not save tags.', tone: 'error' })
    }
  }
  return (
    <form
      className="mt-3 flex flex-wrap items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault()
        save()
      }}
      onKeyDown={(e) => e.key === 'Escape' && setEditing(false)}
    >
      <Input aria-label="Chapter" value={chapter} onChange={(e) => setChapter(e.target.value)} placeholder="Chapter" className="h-8 w-44" autoFocus />
      <Input aria-label="Topics, separated by commas" value={topics} onChange={(e) => setTopics(e.target.value)} placeholder="Topics, comma separated" className="h-8 w-64" />
      <Button size="sm" type="submit">
        Save
      </Button>
      <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
        Cancel
      </Button>
    </form>
  )
}

function Expander({ label, count, children }: { label: string; count: number; children: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <div>
      <button
        type="button"
        aria-expanded={open}
        disabled={!count}
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-1.5 py-1.5 text-sm text-muted hover:text-ink disabled:hover:text-muted"
      >
        <ChevronRight className={cn('size-4 transition-transform', open && 'rotate-90')} />
        {label} ({count})
      </button>
      {open && <ul className="mb-2 ml-6 space-y-1.5">{children}</ul>}
    </div>
  )
}

function QuestionLink({ id }: { id: string }) {
  const { data } = useQuestion(id)
  const { state } = useLocation() // keeps the Back link pointing at the same Bank search
  return (
    <li>
      <Link to={`/bank/questions/${id}`} state={state} className="text-sm text-accent hover:underline">
        {data ? <ChemText inline compact className="inline font-sans text-sm">{data.body}</ChemText> : '…'}
      </Link>
    </li>
  )
}

function PaperLinks({ ids }: { ids: string[] }) {
  const { data } = usePapers()
  return (
    <>
      {ids.map((pid) => (
        <li key={pid}>
          <Link to={`/papers/${pid}`} className="text-sm text-accent hover:underline">
            {data?.find((p) => p.id === pid)?.title ?? 'Paper'}
          </Link>
        </li>
      ))}
    </>
  )
}

function CustomStyle({ taken, onClose, onSubmit }: { taken: string[]; onClose: () => void; onSubmit: (n: string) => void }) {
  const [name, setName] = useState('')
  const clash = taken.some((t) => t.toLowerCase() === name.trim().toLowerCase())
  const ok = name.trim() && !clash
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Name your style"
      description="For example: Board exam format, or One-liner for revision."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" disabled={!ok} onClick={() => onSubmit(name.trim())}>
            Continue
          </Button>
        </>
      }
    >
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (ok) onSubmit(name.trim())
        }}
      >
        <Input autoFocus value={name} onChange={(e) => setName(e.target.value)} aria-label="Style name" placeholder="Style name" />
        {clash && <p className="mt-2 text-sm text-danger">This Question already has an Answer in that style.</p>}
      </form>
    </Dialog>
  )
}

function QuestionSkeleton() {
  return (
    <div className="mx-auto max-w-[860px] space-y-4 px-6 py-8 lg:px-10" aria-busy="true">
      <Skeleton className="h-4 w-16" />
      <Skeleton className="mt-6 h-7 w-[85%]" />
      <Skeleton className="h-4 w-40" />
      <Skeleton className="mt-8 h-8 w-64" />
      <Skeleton className="h-48 w-full rounded-2xl" />
    </div>
  )
}
