import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { ArrowUp, ChevronDown, FileText, History, Plus, RotateCw, Undo2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { invalidateBank, keys, queryClient, useConversations } from '@/lib/queries'
import type { Answer, AnswerStyle, ChatEvent, Paper, PaperSummary, Question, StoredMessage } from '@/lib/types'
import { cn, formatDate, plural, STYLE_LABELS } from '@/lib/utils'
import { AnswerCard } from '@/components/AnswerCard'
import { ChemText } from '@/components/ChemText'
import { MatchPrompt } from '@/components/MatchPrompt'
import { Button } from '@/components/ui/button'
import { Popover } from '@/components/ui/menu'
import { Skeleton } from '@/components/ui/misc'
import { ErrorState } from '@/components/States'
import { useToast } from '@/components/Toast'
import { Logo } from '@/components/AppShell'

// ── chat model ───────────────────────────────────────────────────────────────

type Block =
  | { type: 'answer'; answer: Answer; references?: string[]; highlight?: number }
  | { type: 'match'; newQuestionId: string; newQuestionBody?: string; candidate: Question; decided?: 'same' | 'different' }
  | { type: 'paper'; paper: Paper; summary: PaperSummary }

interface TeacherItem {
  kind: 'teacher'
  id: string
  text: string
}
interface AssistantItem {
  kind: 'assistant'
  id: string
  text: string
  blocks: Block[]
  saved?: { questionId: string; undone?: boolean }
  status?: string
  streaming: boolean
  error?: string
  retryText?: string
}
type Item = TeacherItem | AssistantItem

const lid = () => `local-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`

/** Applies one SSE event to the chat. Shared by live streams and replayed history. */
function applyEvent(items: Item[], targetId: string, e: ChatEvent): Item[] {
  // An Answer that's already on screen is updated in place, wherever it is (PLAN §5.1).
  if (e.type === 'answer') {
    const existing = items.some(
      (it) => it.kind === 'assistant' && it.blocks.some((b) => b.type === 'answer' && b.answer.id === e.answer.id),
    )
    if (existing && items.find((i) => i.id === targetId)?.kind === 'assistant') {
      return items.map((it) =>
        it.kind !== 'assistant'
          ? it
          : {
              ...it,
              blocks: it.blocks.map((b) =>
                b.type === 'answer' && b.answer.id === e.answer.id ? { ...b, answer: e.answer, references: e.references ?? b.references } : b,
              ),
            },
      )
    }
  }
  if (e.type === 'approval_requested') {
    return items.map((it) =>
      it.kind !== 'assistant'
        ? it
        : {
            ...it,
            blocks: it.blocks.map((b) =>
              b.type === 'answer' && b.answer.id === e.answerId ? { ...b, highlight: Date.now() } : b,
            ),
          },
    )
  }
  return items.map((it) => {
    if (it.id !== targetId || it.kind !== 'assistant') return it
    switch (e.type) {
      case 'status':
        return { ...it, status: e.text }
      case 'text_delta':
        return { ...it, text: it.text + e.text }
      case 'question_saved':
        return { ...it, saved: { questionId: e.questionId } }
      case 'answer':
        return { ...it, blocks: [...it.blocks, { type: 'answer', answer: e.answer, references: e.references }] }
      case 'match_candidate':
        return {
          ...it,
          blocks: [
            ...it.blocks,
            { type: 'match', newQuestionId: e.newQuestionId, newQuestionBody: e.newQuestionBody, candidate: e.candidate },
          ],
        }
      case 'paper_created':
        return { ...it, blocks: [...it.blocks, { type: 'paper', paper: e.paper, summary: e.summary }] }
      case 'error':
        return { ...it, error: e.message, streaming: false, status: undefined }
      case 'done':
        return { ...it, streaming: false, status: undefined }
      default:
        return it
    }
  })
}

function fromStored(messages: StoredMessage[]): Item[] {
  let items: Item[] = []
  for (const m of messages) {
    if (m.role === 'teacher') {
      items.push({ kind: 'teacher', id: m.id, text: m.text })
      continue
    }
    items.push({ kind: 'assistant', id: m.id, text: m.text, blocks: [], streaming: false })
    for (const e of m.events ?? []) items = applyEvent(items, m.id, e)
  }
  return items
}

// ── page ─────────────────────────────────────────────────────────────────────

export function ChatPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [items, setItems] = useState<Item[]>([])
  const [busy, setBusy] = useState(false)
  const createdHere = useRef<string | null>(null)
  const loadedFor = useRef<string | null>(null)
  const scroller = useRef<HTMLDivElement>(null)
  const stick = useRef(true)

  const conv = useQuery({
    queryKey: keys.conversation(id ?? ''),
    queryFn: () => api.conversation(id!),
    enabled: !!id && id !== createdHere.current,
    staleTime: 0,
    gcTime: 0,
  })

  // Load a stored chat, or clear for a new one. A chat we just created keeps its live state.
  useEffect(() => {
    if (!id) {
      if (loadedFor.current !== null) {
        setItems([])
        loadedFor.current = null
        createdHere.current = null
      }
      return
    }
    if (id === createdHere.current) {
      loadedFor.current = id
      return
    }
    if (conv.data && loadedFor.current !== id) {
      setItems(fromStored(conv.data.messages))
      loadedFor.current = id
      stick.current = true
    }
  }, [id, conv.data])

  useLayoutEffect(() => {
    const el = scroller.current
    if (el && stick.current) el.scrollTop = el.scrollHeight
  }, [items])

  const runStream = useCallback(
    async (convId: string, start: (onEvent: (e: ChatEvent) => void) => Promise<void>, targetId: string, retryText?: string) => {
      setBusy(true)
      stick.current = true
      const onEvent = (e: ChatEvent) => setItems((xs) => applyEvent(xs, targetId, e))
      try {
        await start(onEvent)
        setItems((xs) => applyEvent(xs, targetId, { type: 'done' }))
      } catch (err) {
        // Keep everything received so far and offer Retry (PLAN §9).
        const message =
          err instanceof ApiError && err.status !== 0 ? err.message : 'The reply was cut off. What arrived so far is kept.'
        setItems((xs) =>
          xs.map((it) =>
            it.id === targetId && it.kind === 'assistant' ? { ...it, streaming: false, status: undefined, error: message, retryText } : it,
          ),
        )
      } finally {
        setBusy(false)
        queryClient.invalidateQueries({ queryKey: keys.conversations })
        invalidateBank()
        void convId
      }
    },
    [],
  )

  const send = useCallback(
    async (text: string, opts: { showTeacher?: boolean } = {}) => {
      const { showTeacher = true } = opts
      let convId = id
      if (!convId) {
        try {
          const c = await api.createConversation()
          convId = c.id
          createdHere.current = c.id
          loadedFor.current = c.id
          navigate(`/chat/${c.id}`)
        } catch (e) {
          setItems((xs) => [
            ...xs,
            { kind: 'teacher', id: lid(), text },
            {
              kind: 'assistant',
              id: lid(),
              text: '',
              blocks: [],
              streaming: false,
              error: e instanceof ApiError ? e.message : 'Could not start a chat.',
              retryText: text,
            },
          ])
          return
        }
      }
      const aId = lid()
      const tId = lid()
      setItems((xs) => [
        ...xs,
        ...(showTeacher ? [{ kind: 'teacher' as const, id: tId, text }] : []),
        { kind: 'assistant', id: aId, text: '', blocks: [], streaming: true, status: 'Thinking…' },
      ])
      await runStream(convId, (onEvent) => api.sendMessage(convId!, text, onEvent), aId, text)
    },
    [id, navigate, runStream],
  )

  const retry = (item: AssistantItem) => {
    setItems((xs) => xs.filter((x) => x.id !== item.id))
    if (item.retryText) send(item.retryText, { showTeacher: false })
  }

  const decideMatch = async (item: AssistantItem, block: Extract<Block, { type: 'match' }>, decision: 'same' | 'different') => {
    if (!id) return
    setItems((xs) =>
      xs.map((it) =>
        it.id === item.id && it.kind === 'assistant'
          ? {
              ...it,
              streaming: true,
              error: undefined,
              status: decision === 'same' ? 'Getting your answer…' : 'Searching the web…',
              // A confirmed Match merges the new wording into the stored Question, so nothing new was saved.
              saved: decision === 'same' ? undefined : it.saved,
              blocks: it.blocks.map((b) => (b === block ? { ...b, decided: decision } : b)),
            }
          : it,
      ),
    )
    await runStream(
      id,
      (onEvent) =>
        api.matchDecision(
          { newQuestionId: block.newQuestionId, candidateQuestionId: block.candidate.id, decision, conversationId: id },
          onEvent,
        ),
      item.id,
    )
  }

  const updateAnswer = (a: Answer) =>
    setItems((xs) =>
      xs.map((it) =>
        it.kind !== 'assistant'
          ? it
          : { ...it, blocks: it.blocks.map((b) => (b.type === 'answer' && b.answer.id === a.id ? { ...b, answer: a } : b)) },
      ),
    )
  const removeAnswer = (answerId: string) =>
    setItems((xs) =>
      xs.map((it) =>
        it.kind !== 'assistant' ? it : { ...it, blocks: it.blocks.filter((b) => !(b.type === 'answer' && b.answer.id === answerId)) },
      ),
    )
  const markUnsaved = (itemId: string) =>
    setItems((xs) =>
      xs.map((it) => (it.id === itemId && it.kind === 'assistant' && it.saved ? { ...it, saved: { ...it.saved, undone: true } } : it)),
    )

  const loading = !!id && id !== createdHere.current && conv.isPending

  return (
    <div className="flex h-full flex-col">
      <ChatHeader currentId={id} title={conv.data?.title} />
      <div
        ref={scroller}
        className="min-h-0 flex-1 overflow-y-auto"
        onScroll={(e) => {
          const el = e.currentTarget
          stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80
        }}
      >
        <div className="mx-auto w-full max-w-[760px] px-5 pt-6 pb-10">
          {loading && <ChatSkeleton />}
          {conv.isError && id !== createdHere.current && (
            <ErrorState error={conv.error} onRetry={() => conv.refetch()} className="mt-10" />
          )}
          {!loading && !conv.isError && items.length === 0 && <Welcome onPick={(t) => send(t)} />}
          <div className="space-y-7" aria-live="polite" aria-busy={busy}>
            {items.map((it) =>
              it.kind === 'teacher' ? (
                <div key={it.id} className="flex justify-end">
                  <div className="max-w-[85%] rounded-2xl rounded-br-md bg-surface-2 px-4 py-2.5">
                    <ChemText compact className="font-sans text-[15px]">
                      {it.text}
                    </ChemText>
                  </div>
                </div>
              ) : (
                <AssistantMessage
                  key={it.id}
                  item={it}
                  onRetry={() => retry(it)}
                  onDecide={(b, d) => decideMatch(it, b, d)}
                  onAnswerChange={updateAnswer}
                  onAnswerDeleted={removeAnswer}
                  onWriteStyle={(style, custom) =>
                    send(`Write it in the ${style === 'custom' ? `"${custom}"` : STYLE_LABELS[style].toLowerCase()} style`)
                  }
                  onUnsaved={() => markUnsaved(it.id)}
                />
              ),
            )}
          </div>
        </div>
      </div>
      <Composer onSend={(t) => send(t)} disabled={busy} />
    </div>
  )
}

function ChatHeader({ currentId, title }: { currentId?: string; title?: string }) {
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const history = useConversations()
  return (
    <div className="flex h-14 shrink-0 items-center gap-2 border-b border-line px-5">
      <h1 className="min-w-0 flex-1 truncate text-[15px] font-medium">
        {currentId ? (title ?? history.data?.find((c) => c.id === currentId)?.title ?? 'Chat') : 'New chat'}
      </h1>
      {currentId && (
        <Button variant="ghost" size="sm" onClick={() => navigate('/chat')}>
          <Plus className="size-4" /> New chat
        </Button>
      )}
      <Popover
        open={open}
        onOpenChange={setOpen}
        align="end"
        className="w-[340px] p-1.5"
        trigger={
          <Button variant="ghost" size="sm" aria-label="Chat history">
            <History className="size-4" /> History <ChevronDown className="size-3.5 text-muted" />
          </Button>
        }
      >
        <div className="max-h-[60vh] overflow-y-auto">
          {history.isPending && <p className="p-3 text-sm text-muted">Loading…</p>}
          {history.isError && <p className="p-3 text-sm text-muted">Could not load your chats.</p>}
          {history.data?.length === 0 && <p className="p-3 text-sm text-muted">No past chats yet.</p>}
          {history.data?.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => {
                setOpen(false)
                navigate(`/chat/${c.id}`)
              }}
              className={cn(
                'flex w-full items-baseline gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-surface-2',
                c.id === currentId && 'bg-surface-2',
              )}
            >
              <span className="min-w-0 flex-1 truncate">{c.title}</span>
              <span className="shrink-0 text-xs text-muted">{formatDate(c.updatedAt)}</span>
            </button>
          ))}
        </div>
      </Popover>
    </div>
  )
}

function AssistantMessage({
  item,
  onRetry,
  onDecide,
  onAnswerChange,
  onAnswerDeleted,
  onWriteStyle,
  onUnsaved,
}: {
  item: AssistantItem
  onRetry: () => void
  onDecide: (b: Extract<Block, { type: 'match' }>, d: 'same' | 'different') => void
  onAnswerChange: (a: Answer) => void
  onAnswerDeleted: (id: string) => void
  onWriteStyle: (s: AnswerStyle, custom?: string) => void
  onUnsaved: () => void
}) {
  return (
    <div className="flex gap-3">
      <div className="mt-0.5 shrink-0" aria-hidden>
        <Logo className="[&>span]:hidden" />
      </div>
      <div className="min-w-0 flex-1 space-y-3">
        {item.text && (
          <ChemText compact className="pt-0.5 font-sans text-[15px] leading-relaxed">
            {item.text}
          </ChemText>
        )}
        {item.blocks.map((b, i) =>
          b.type === 'answer' ? (
            <AnswerCard
              key={b.answer.id}
              answer={b.answer}
              references={b.references}
              highlightApprove={!!b.highlight}
              onChange={onAnswerChange}
              onDeleted={() => onAnswerDeleted(b.answer.id)}
              onWriteStyle={onWriteStyle}
            />
          ) : b.type === 'match' ? (
            b.decided ? (
              <p key={i} className="text-sm text-muted">
                {b.decided === 'same'
                  ? 'You said this is the same as a question in your bank.'
                  : 'You said this is a different question. Drafting a new answer.'}
              </p>
            ) : (
              <MatchPrompt
                key={i}
                newQuestion={{ body: b.newQuestionBody ?? '' }}
                candidate={b.candidate}
                onDecide={(d) => onDecide(b, d)}
                busy={item.streaming ? 'same' : null}
              />
            )
          ) : (
            <PaperSummaryCard key={b.paper.id} paper={b.paper} summary={b.summary} />
          ),
        )}
        {item.saved && <SavedLine questionId={item.saved.questionId} undone={item.saved.undone} onUndone={onUnsaved} />}
        {item.streaming && (
          <p className="flex items-center gap-2 text-sm text-muted" role="status">
            <span className="flex gap-0.5" aria-hidden>
              <span className="typing-dot size-1.5 rounded-full bg-current" />
              <span className="typing-dot size-1.5 rounded-full bg-current [animation-delay:.2s]" />
              <span className="typing-dot size-1.5 rounded-full bg-current [animation-delay:.4s]" />
            </span>
            {item.status ?? 'Thinking…'}
          </p>
        )}
        {item.error && (
          <div role="alert" className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-surface px-4 py-2.5 text-sm">
            <span className="flex-1 text-muted">{item.error}</span>
            {item.retryText && (
              <Button size="sm" onClick={onRetry}>
                <RotateCw className="size-3.5" /> Retry
              </Button>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

/** "Saved to your bank · Undo" — quiet; Undo deletes the Question (PLAN §5.1). */
function SavedLine({ questionId, undone, onUndone }: { questionId: string; undone?: boolean; onUndone: () => void }) {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  if (undone) return <p className="text-xs text-muted">Removed from your bank.</p>
  return (
    <p className="flex items-center gap-1.5 text-xs text-muted">
      <Link to={`/bank/questions/${questionId}`} className="hover:text-ink hover:underline">
        Saved to your bank
      </Link>
      <span aria-hidden>·</span>
      <button
        type="button"
        disabled={busy}
        className="inline-flex items-center gap-1 font-medium text-accent hover:underline disabled:opacity-50"
        onClick={async () => {
          setBusy(true)
          try {
            await api.deleteQuestion(questionId)
            invalidateBank()
            onUndone()
          } catch (e) {
            toast({ message: e instanceof ApiError ? e.message : 'Could not undo.', tone: 'error' })
          } finally {
            setBusy(false)
          }
        }}
      >
        <Undo2 className="size-3" /> Undo
      </button>
    </p>
  )
}

function PaperSummaryCard({ paper, summary }: { paper: Paper; summary: PaperSummary }) {
  return (
    <div className="flex flex-wrap items-center gap-4 rounded-2xl border border-line bg-surface px-5 py-4">
      <div className="flex size-10 items-center justify-center rounded-xl bg-accent-soft text-accent">
        <FileText className="size-5" />
      </div>
      <div className="min-w-0 flex-1">
        <div className="font-medium">{paper.title}</div>
        <div className="text-sm text-muted">
          {plural(summary.questions, 'Question')} · <span className="text-verified">{summary.verified} Verified</span>
          {summary.unverified > 0 && (
            <>
              {' '}
              · <span className="text-unverified">{summary.unverified} Unverified</span>
            </>
          )}
        </div>
      </div>
      <Link
        to={`/papers/${paper.id}`}
        className="inline-flex h-8 items-center rounded-lg bg-accent px-3 text-[13px] font-medium text-accent-fg hover:bg-accent-hover"
      >
        Open Paper
      </Link>
    </div>
  )
}

function Composer({ onSend, disabled }: { onSend: (t: string) => void; disabled: boolean }) {
  const [text, setText] = useState('')
  const ref = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`
  }, [text])
  useEffect(() => {
    if (!disabled) ref.current?.focus()
  }, [disabled])
  const submit = () => {
    const t = text.trim()
    if (!t || disabled) return
    onSend(t)
    setText('')
  }
  return (
    <div className="shrink-0 px-5 pb-5">
      <form
        className="mx-auto flex max-w-[760px] items-end gap-2 rounded-2xl border border-line-strong bg-surface p-2 pl-4 shadow-sm focus-within:border-accent focus-within:ring-4 focus-within:ring-accent/10"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <label htmlFor="composer" className="sr-only">
          Ask a question or give an instruction
        </label>
        <textarea
          id="composer"
          ref={ref}
          rows={1}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              submit()
            }
          }}
          placeholder="Ask a question or give an instruction…"
          className="max-h-[200px] min-h-[36px] flex-1 resize-none bg-transparent py-1.5 text-[15px] placeholder:text-muted focus:outline-none focus-visible:outline-none"
        />
        <button
          type="submit"
          disabled={disabled || !text.trim()}
          aria-label="Send"
          className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-ink text-bg transition-opacity disabled:opacity-25"
        >
          <ArrowUp className="size-[18px]" strokeWidth={2.5} />
        </button>
      </form>
      <p className="mx-auto mt-1.5 max-w-[760px] px-2 text-center text-[11px] text-muted">
        Every draft is Unverified until you approve it.
      </p>
    </div>
  )
}

const SUGGESTIONS = [
  'Explain the SN2 mechanism of bromoethane with aqueous KOH, step by step',
  'Make a 6 question test on aldehydes and ketones',
  'Write the products of the aldol condensation of ethanal',
]

function Welcome({ onPick }: { onPick: (t: string) => void }) {
  return (
    <div className="pt-[12vh] pb-8 text-center">
      <h2 className="font-serif text-[28px] tracking-tight">What are we teaching today?</h2>
      <p className="mx-auto mt-2 max-w-md text-[15px] text-muted">
        Ask a chemistry question to get a draft, or ask for a Paper. Every Question is saved to your bank.
      </p>
      <div className="mx-auto mt-8 flex max-w-lg flex-col gap-2">
        {SUGGESTIONS.map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => onPick(s)}
            className="rounded-xl border border-line px-4 py-2.5 text-left text-sm text-muted transition-colors hover:border-line-strong hover:bg-surface hover:text-ink"
          >
            {s}
          </button>
        ))}
      </div>
    </div>
  )
}

function ChatSkeleton() {
  return (
    <div className="space-y-7" aria-busy="true" aria-label="Loading chat">
      <div className="flex justify-end">
        <Skeleton className="h-10 w-[55%] rounded-2xl" />
      </div>
      <div className="flex gap-3">
        <Skeleton className="size-6 rounded-lg" />
        <div className="flex-1 space-y-2">
          <Skeleton className="h-4 w-[40%]" />
          <Skeleton className="h-40 w-full rounded-2xl" />
        </div>
      </div>
    </div>
  )
}
