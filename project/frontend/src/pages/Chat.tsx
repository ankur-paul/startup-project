import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate, useParams } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { ArrowUp, ChevronDown, FileText, History, Plus, RefreshCw, RotateCw, Undo2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { invalidateBank, keys, queryClient, useConversations, useMe } from '@/lib/queries'
import type { Answer, AnswerStyle, Paper, PaperSummary } from '@/lib/types'
import { cn, formatDate, plainText, plural, STYLE_LABELS } from '@/lib/utils'
import {
  assistantItem,
  fromStored,
  lid,
  matchQuestionText,
  removeAnswer,
  replaceAnswer,
  updateItem,
  type AssistantItem,
  type Item,
  type MatchBlock,
} from '@/lib/chat'
import {
  dropChat,
  getChat,
  getLastChat,
  NEW_CHAT,
  refreshAnswers,
  runStream,
  setChat,
  setChatOwner,
  setLastChat,
  updateChat,
  updateItems,
  useChat,
} from '@/lib/chatStore'
import { AnswerCard } from '@/components/AnswerCard'
import { ChapterTile } from '@/components/ChapterTile'
import { ChemText } from '@/components/ChemText'
import { MatchPrompt } from '@/components/MatchPrompt'
import { PaperExportButton } from '@/components/PaperExport'
import { Button } from '@/components/ui/button'
import { Popover } from '@/components/ui/menu'
import { Skeleton } from '@/components/ui/misc'
import { ErrorState } from '@/components/States'
import { useToast } from '@/components/Toast'
import { Logo } from '@/components/AppShell'

// The chat itself (items, the running stream, `busy`) lives in lib/chatStore, so it survives
// leaving the page. `/chat` opens the chat the Teacher was last in; "New chat" starts a new one.

export function ChatPage() {
  const { id } = useParams()
  const teacherId = useMe().data?.id ?? ''
  setChatOwner(teacherId)
  const location = useLocation()
  // `/chat` (the sidebar link, and where `/` goes) returns to the last chat. Only "New chat" forgets it.
  const last = id ? null : getLastChat(teacherId)
  if (last) return <Navigate to={`/chat/${last}`} replace state={{ resumed: true }} />
  const resumed = !!(location.state as { resumed?: boolean } | null)?.resumed
  return <Chat id={id} teacherId={teacherId} resumed={resumed} />
}

const NO_ITEMS: Item[] = []

function Chat({ id, teacherId, resumed }: { id?: string; teacherId: string; resumed: boolean }) {
  const navigate = useNavigate()
  const toast = useToast()
  const key = id ?? NEW_CHAT
  const chat = useChat(key)
  const items = chat?.items ?? NO_ITEMS
  const busy = !!chat?.busy
  const kept = !!chat
  const [reloading, setReloading] = useState(false)
  const scroller = useRef<HTMLDivElement>(null)
  const content = useRef<HTMLDivElement>(null)
  const stick = useRef(true)
  const currentId = useRef(id)
  const mounted = useRef(false)
  useEffect(() => {
    currentId.current = id
  })
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  // A chat that isn't in the store yet comes from the server.
  const conv = useQuery({
    queryKey: keys.conversation(id ?? ''),
    queryFn: () => api.conversation(id!),
    enabled: !!id && !kept,
    staleTime: 0,
    gcTime: 0,
  })

  useEffect(() => {
    if (id && conv.data && !getChat(id)) {
      setChat(id, { items: fromStored(conv.data.messages), busy: false })
      void refreshAnswers(id)
    }
  }, [id, conv.data])

  // Back in a kept chat: its AnswerCards may have changed on other pages since.
  useEffect(() => {
    stick.current = true
    if (id && getChat(id)) void refreshAnswers(id)
  }, [id])

  // Remember this chat; forget it (and fall back to a new chat) if it's gone.
  const notFound = conv.error instanceof ApiError && conv.error.status === 404
  useEffect(() => {
    if (!id) return
    if (kept) setLastChat(teacherId, id)
    else if (notFound) {
      if (getLastChat(teacherId) === id) setLastChat(teacherId, null)
      if (resumed) navigate('/chat', { replace: true })
    }
  }, [id, teacherId, kept, notFound, resumed, navigate])

  // Keep the newest message in view unless the Teacher scrolled up. Content also grows after a
  // render (KaTeX, images loading), so watch its size too.
  useLayoutEffect(() => {
    const el = scroller.current
    if (el && stick.current) el.scrollTop = el.scrollHeight
  }, [items])
  useEffect(() => {
    const el = scroller.current
    const inner = content.current
    if (!el || !inner || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(() => {
      if (stick.current) el.scrollTop = el.scrollHeight
    })
    ro.observe(inner)
    return () => ro.disconnect()
  }, [])

  const send = async (text: string, opts: { showTeacher?: boolean } = {}) => {
    const { showTeacher = true } = opts
    // One reply at a time per chat: a second click or Enter while one runs does nothing.
    if (getChat(key)?.busy) return
    const aId = lid()
    stick.current = true
    updateChat(key, (s) => ({
      busy: true,
      items: [
        ...s.items,
        ...(showTeacher ? [{ kind: 'teacher' as const, id: lid(), text }] : []),
        assistantItem(aId, { streaming: true, status: 'Thinking…' }),
      ],
    }))
    let convId = id
    if (!convId) {
      try {
        convId = (await api.createConversation()).id
      } catch (e) {
        updateChat(key, (s) => ({
          busy: false,
          items: updateItem(s.items, aId, (it) => ({
            ...it,
            streaming: false,
            status: undefined,
            error: e instanceof ApiError ? e.message : 'Could not start a chat.',
            retryText: text,
          })),
        }))
        return
      }
      // The new chat carries on under its id. Replace, so Back doesn't land on `/chat` and bounce.
      setChat(convId, getChat(NEW_CHAT)!)
      setLastChat(teacherId, convId)
      queryClient.invalidateQueries({ queryKey: keys.conversations })
      if (mounted.current && currentId.current === undefined) navigate(`/chat/${convId}`, { replace: true })
      setTimeout(() => dropChat(NEW_CHAT))
    }
    const cid = convId
    await runStream(cid, (onEvent) => api.sendMessage(cid, text, onEvent), aId, text)
  }

  const retry = (item: AssistantItem) => {
    if (!item.retryText || getChat(key)?.busy) return
    updateItems(key, (xs) => xs.filter((x) => x.id !== item.id))
    void send(item.retryText, { showTeacher: false })
  }

  // After a stream broke: the backend finished the turn, so the stored chat has the rest.
  const reload = async () => {
    if (!id || getChat(id)?.busy) return
    setReloading(true)
    try {
      const fresh = await queryClient.fetchQuery({ queryKey: keys.conversation(id), queryFn: () => api.conversation(id), staleTime: 0 })
      setChat(id, { items: fromStored(fresh.messages), busy: false })
      void refreshAnswers(id)
    } catch (e) {
      toast({ message: e instanceof ApiError ? e.message : 'Could not reload the chat.', tone: 'error' })
    } finally {
      setReloading(false)
    }
  }

  const decideMatch = async (item: AssistantItem, block: MatchBlock, decision: 'same' | 'different') => {
    if (!id || getChat(id)?.busy) return
    const savedBefore = item.saved
    const setDecided = (decided: MatchBlock['decided']) => (it: AssistantItem) => ({
      ...it,
      blocks: it.blocks.map((b) => (b.type === 'match' && b.newQuestionId === block.newQuestionId ? { ...b, decided } : b)),
    })
    updateItems(id, (xs) =>
      updateItem(xs, item.id, (it) => ({
        ...setDecided(decision)(it),
        streaming: true,
        error: undefined,
        reload: false,
        status: decision === 'same' ? 'Getting your answer…' : 'Writing a new draft…',
        // A confirmed Match merges the new wording into the stored Question, so nothing new was saved.
        saved: decision === 'same' ? it.saved.filter((s) => s.questionId !== block.newQuestionId) : it.saved,
      })),
    )
    const res = await runStream(
      id,
      (onEvent) =>
        api.matchDecision(
          { newQuestionId: block.newQuestionId, candidateQuestionId: block.candidate.id, decision, conversationId: id },
          onEvent,
        ),
      item.id,
    )
    // Refused, so nothing was decided: offer the choice again. 409: the chat moved on and the
    // choice can't be made here any more (the error says so).
    if (res.rejected) {
      const expired = res.rejected.status === 409
      updateItems(id, (xs) =>
        updateItem(xs, item.id, (it) => ({ ...setDecided(expired ? 'expired' : undefined)(it), saved: savedBefore })),
      )
    }
  }

  const loading = !!id && !kept && conv.isPending
  const failed = !!id && !kept && conv.isError
  const firstTeacher = items.find((it) => it.kind === 'teacher')?.text

  return (
    <div className="flex h-full flex-col">
      <ChatHeader
        currentId={id}
        title={conv.data?.title || (firstTeacher ? plainText(firstTeacher) : undefined)}
        onNew={() => {
          setLastChat(teacherId, null)
          if (!getChat(NEW_CHAT)?.busy) dropChat(NEW_CHAT)
          navigate('/chat')
        }}
      />
      <div
        ref={scroller}
        className="min-h-0 flex-1 overflow-y-auto"
        onScroll={(e) => {
          const el = e.currentTarget
          stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80
        }}
      >
        <div ref={content} className="mx-auto w-full max-w-[760px] px-5 pt-6 pb-10">
          {loading && <ChatSkeleton />}
          {failed && <ErrorState error={conv.error} onRetry={() => conv.refetch()} className="mt-10" />}
          {!loading && !failed && items.length === 0 && <Welcome onPick={(t) => send(t)} />}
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
                  items={items}
                  chatBusy={busy}
                  reloading={reloading}
                  onRetry={() => retry(it)}
                  onReload={reload}
                  onDecide={(b, d) => decideMatch(it, b, d)}
                  onAnswerChange={(a) => updateItems(key, (xs) => replaceAnswer(xs, a))}
                  onAnswerDeleted={(answerId) => updateItems(key, (xs) => removeAnswer(xs, answerId))}
                  onWriteStyle={(style, custom) =>
                    send(`Write it in the ${style === 'custom' ? `"${custom}"` : STYLE_LABELS[style].toLowerCase()} style`)
                  }
                  onUnsaved={(questionId) =>
                    updateItems(key, (xs) =>
                      updateItem(xs, it.id, (x) => ({
                        ...x,
                        saved: x.saved.map((s) => (s.questionId === questionId ? { ...s, undone: true } : s)),
                      })),
                    )
                  }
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

function ChatHeader({ currentId, title, onNew }: { currentId?: string; title?: string | null; onNew: () => void }) {
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const history = useConversations()
  const listed = history.data?.find((c) => c.id === currentId)?.title
  return (
    <div className="flex h-14 shrink-0 items-center gap-2 border-b border-line px-5">
      <h1 className="min-w-0 flex-1 truncate text-[15px] font-medium">{currentId ? listed || title || 'Chat' : 'New chat'}</h1>
      {currentId && (
        <Button variant="ghost" size="sm" onClick={onNew}>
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
          {history.data?.map((c) => {
            // The backend sends createdAt and a null title until the first message (PLAN §8).
            const when = c.updatedAt || c.createdAt
            return (
              <button
                key={c.id}
                type="button"
                onClick={() => {
                  setOpen(false)
                  navigate(`/chat/${c.id}`)
                }}
                aria-current={c.id === currentId ? 'page' : undefined}
                className={cn(
                  'flex w-full items-baseline gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-surface-2',
                  c.id === currentId && 'bg-surface-2',
                )}
              >
                <span className={cn('min-w-0 flex-1 truncate', !c.title && 'text-muted')}>{c.title || 'New chat'}</span>
                {when && <span className="shrink-0 text-xs text-muted">{formatDate(when)}</span>}
              </button>
            )
          })}
        </div>
      </Popover>
    </div>
  )
}

function AssistantMessage({
  item,
  items,
  chatBusy,
  reloading,
  onRetry,
  onReload,
  onDecide,
  onAnswerChange,
  onAnswerDeleted,
  onWriteStyle,
  onUnsaved,
}: {
  item: AssistantItem
  items: Item[]
  chatBusy: boolean
  reloading: boolean
  onRetry: () => void
  onReload: () => void
  onDecide: (b: MatchBlock, d: 'same' | 'different') => void
  onAnswerChange: (a: Answer) => void
  onAnswerDeleted: (id: string) => void
  onWriteStyle: (s: AnswerStyle, custom?: string) => void
  onUnsaved: (questionId: string) => void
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
        {item.blocks.map((b) =>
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
            b.decided === 'expired' ? null : b.decided ? (
              <p key={`m-${b.newQuestionId}`} className="text-sm text-muted">
                {b.decided === 'same'
                  ? 'You said this is the same as a question in your bank.'
                  : 'You said this is a different question. Drafting a new answer.'}
              </p>
            ) : (
              <MatchPrompt
                key={`m-${b.newQuestionId}`}
                newQuestion={{ body: matchQuestionText(items, item.id, b) }}
                candidate={b.candidate}
                onDecide={(d) => onDecide(b, d)}
                disabled={item.streaming || chatBusy}
              />
            )
          ) : (
            <PaperSummaryCard key={`p-${b.paper.id}`} paper={b.paper} summary={b.summary} />
          ),
        )}
        {item.saved.map((s) => (
          <SavedLine key={s.questionId} questionId={s.questionId} undone={s.undone} onUndone={() => onUnsaved(s.questionId)} />
        ))}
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
              <Button size="sm" onClick={onRetry} disabled={chatBusy}>
                <RotateCw className="size-3.5" /> Retry
              </Button>
            )}
            {item.reload && (
              <Button size="sm" onClick={onReload} loading={reloading} disabled={chatBusy}>
                {!reloading && <RefreshCw className="size-3.5" />} Reload chat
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
          {!!summary.missing && <> · {summary.missing} need an answer</>}
        </div>
      </div>
      <div className="flex items-center gap-2">
        <PaperExportButton paperId={paper.id} />
        <Link
          to={`/papers/${paper.id}`}
          className="inline-flex h-8 shrink-0 items-center whitespace-nowrap rounded-lg bg-accent px-3 text-[13px] font-medium text-accent-fg hover:bg-accent-hover"
        >
          Open Paper
        </Link>
      </div>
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
    // Back to the composer when a reply ends, unless the Teacher (or an approval request) moved focus.
    const active = document.activeElement
    if (!disabled && (!active || active === document.body)) ref.current?.focus()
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
            // Enter sends, Shift+Enter is a new line, and the Enter that confirms an IME word does
            // neither (Safari reports that one as keyCode 229 with isComposing already false).
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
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
  { text: 'Explain the SN2 mechanism of bromoethane with aqueous KOH, step by step', chapter: 'Haloalkanes' },
  { text: 'Make a 6 question test on aldehydes and ketones', chapter: 'Aldehydes & Ketones' },
  { text: 'Write the products of the aldol condensation of ethanal', chapter: 'Aldehydes & Ketones' },
]

function Welcome({ onPick }: { onPick: (t: string) => void }) {
  return (
    <div className="pt-[10vh] pb-8 text-center">
      <svg viewBox="0 0 32 32" className="mx-auto mb-5 size-14" aria-hidden>
        <rect width="32" height="32" rx="9" className="fill-nav" />
        <path d="M16 6l8.66 5v10L16 26l-8.66-5V11z" fill="none" className="stroke-nav-fg" strokeWidth="2" strokeLinejoin="round" />
        <circle cx="16" cy="16" r="3" className="fill-accent-soft" />
      </svg>
      <h2 className="font-serif text-[28px] tracking-tight">What are we teaching today?</h2>
      <p className="mx-auto mt-2 max-w-md text-[15px] text-muted">
        Ask a chemistry question to get a draft, or ask for a Paper. Every Question is saved to your bank.
      </p>
      <div className="mx-auto mt-8 flex max-w-lg flex-col gap-2">
        {SUGGESTIONS.map((s) => (
          <button
            key={s.text}
            type="button"
            onClick={() => onPick(s.text)}
            className="flex items-center gap-3 rounded-xl border border-line bg-surface px-3 py-2.5 text-left text-sm text-ink transition-colors hover:border-accent hover:bg-accent-soft"
          >
            <ChapterTile chapter={s.chapter} size="sm" className="size-8 text-[13px]" />
            {s.text}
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
