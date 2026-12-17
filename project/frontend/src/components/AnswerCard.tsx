import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { Check, ChevronRight, Copy, History, PenLine, ShieldOff, Trash2, Wand2, GitCompare } from 'lucide-react'
import type { Answer, AnswerStyle } from '@/lib/types'
import { api, ApiError } from '@/lib/api'
import { invalidateBank, keys, useQuestion } from '@/lib/queries'
import { BUILT_IN_STYLES, cn, formatDate, plural, STYLE_LABELS, styleLabel } from '@/lib/utils'
import { diffWords } from '@/lib/diff'
import { Button } from './ui/button'
import { Dialog } from './ui/dialog'
import { Menu, MenuItem, MenuSeparator, SubMenu } from './ui/menu'
import { Input } from './ui/misc'
import { ChemText } from './ChemText'
import { StatusBadge } from './StatusBadge'
import { SourceChip } from './SourceChip'
import { AnswerEditor } from './AnswerEditor'
import { useToast } from './Toast'

export interface AnswerCardProps {
  answer: Answer
  onChange: (a: Answer) => void
  onDeleted?: () => void
  /** Called after the Teacher acts (Approve, Save) — Review uses it to move to the next item. */
  onActed?: (kind: 'approved' | 'saved') => void
  /** The Teacher asked in chat to approve: draw attention to the button. Never approves. */
  highlightApprove?: boolean
  /** Chat only: ⋯ → "Write in another style". */
  onWriteStyle?: (style: AnswerStyle, customName?: string) => void
  /** Question ids whose Answers the draft was based on. */
  references?: string[]
  hideStyle?: boolean
  className?: string
}



/** The card's top edge in the Answer's status colour: green when checked, amber or red while it still needs the
 *  teacher. The badge in the header says the status in words. */
const CARD_TOP: Record<Answer['status'], string> = {
  verified: 'border-t-verified',
  unverified: 'border-t-unverified',
  used_unreviewed: 'border-t-used',
}
export function AnswerCard({
  answer,
  onChange,
  onDeleted,
  onActed,
  highlightApprove,
  onWriteStyle,
  references,
  hideStyle,
  className,
}: AnswerCardProps) {
  const toast = useToast()
  const [editing, setEditing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [dialog, setDialog] = useState<null | 'revoke' | 'delete' | 'history' | 'compare' | 'custom'>(null)
  const approveRef = useRef<HTMLButtonElement>(null)
  const verified = answer.status === 'verified'

  useEffect(() => {
    if (highlightApprove && !verified) {
      approveRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })
      approveRef.current?.focus({ preventScroll: true })
    }
  }, [highlightApprove, verified])

  const fail = (e: unknown) =>
    toast({ message: e instanceof ApiError ? e.message : 'That did not work. Try again.', tone: 'error' })

  // Approve: optimistic, no confirmation, toast with Undo (PLAN §6).
  const approve = async () => {
    const before = answer
    onChange({ ...answer, status: 'verified' })
    setBusy(true)
    try {
      const a = await api.approve(answer.id)
      onChange(a)
      invalidateBank()
      onActed?.('approved')
      toast({
        message: 'Answer approved',
        action: {
          label: 'Undo',
          onClick: async () => {
            try {
              const u = await api.unapprove(answer.id)
              onChange(u)
              invalidateBank()
              toast({ message: 'Approval undone. The Answer is Unverified again.' })
            } catch (e) {
              fail(e)
            }
          },
        },
      })
    } catch (e) {
      onChange(before)
      fail(e)
    } finally {
      setBusy(false)
    }
  }

  const revoke = async () => {
    setBusy(true)
    try {
      const a = await api.revoke(answer.id)
      onChange(a)
      invalidateBank()
      setDialog(null)
      toast({ message: 'Revoked. This Answer is Unverified everywhere it is used.' })
    } catch (e) {
      fail(e)
    } finally {
      setBusy(false)
    }
  }

  const remove = async () => {
    setBusy(true)
    try {
      await api.deleteAnswer(answer.id)
      invalidateBank()
      setDialog(null)
      onDeleted?.()
      toast({ message: 'Answer deleted' })
    } catch (e) {
      fail(e)
    } finally {
      setBusy(false)
    }
  }

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(answer.body)
      toast({ message: 'Copied' })
    } catch {
      toast({ message: 'Could not copy. Select the text instead.', tone: 'error' })
    }
  }

  if (editing)
    return (
      <AnswerEditor
        initialBody={answer.body}
        header={
          <div className="flex items-center gap-2 text-sm">
            <span className="font-medium">Editing · {styleLabel(answer.style, answer.customStyleName)}</span>
            <StatusBadge status={answer.status} size="sm" />
          </div>
        }
        onCancel={() => setEditing(false)}
        onSave={async (body, approveIt) => {
          const a = await api.saveAnswer(answer.id, body, approveIt)
          onChange(a)
          invalidateBank()
          setEditing(false)
          toast({ message: approveIt ? 'Saved and approved' : 'Saved as Unverified' })
          onActed?.(approveIt ? 'approved' : 'saved')
        }}
      />
    )

  return (
    <article
      className={cn('rounded-2xl border border-line border-t-[3px] bg-surface px-5 pt-4 pb-3', CARD_TOP[answer.status], className)}
      aria-label={`${styleLabel(answer.style, answer.customStyleName)} answer, ${answer.status.replace('_', ' ')}`}
    >
      <header className="mb-2.5 flex flex-wrap items-center gap-2">
        {!hideStyle && (
          <span className="mr-1 text-sm font-medium">{styleLabel(answer.style, answer.customStyleName)}</span>
        )}
        <StatusBadge status={answer.status} />
        <SourceChip answer={answer} onOpenOriginal={() => setDialog('compare')} />
        {answer.derivedFromAnswerId && (
          <Button variant="link" size="sm" className="text-xs" onClick={() => setDialog('compare')}>
            Compare
          </Button>
        )}
      </header>

      <ChemText>{answer.body}</ChemText>

      {references && references.length > 0 && <References ids={references} />}

      <footer className="mt-3 flex items-center gap-1.5">
        {!verified && (
          <Button
            ref={approveRef}
            variant="primary"
            size="sm"
            onClick={approve}
            disabled={busy}
            className={cn(highlightApprove && 'attention ring-2 ring-accent ring-offset-2 ring-offset-surface')}
          >
            <Check className="size-4" strokeWidth={2.5} /> Approve
          </Button>
        )}
        <Button variant={verified ? 'secondary' : 'ghost'} size="sm" onClick={() => setEditing(true)}>
          <PenLine className="size-3.5" /> Edit
        </Button>
        <Menu>
          {onWriteStyle && (
            <>
              <SubMenu label="Write in another style" icon={<Wand2 />}>
                {BUILT_IN_STYLES.filter((s) => s !== answer.style).map((s) => (
                  <MenuItem key={s} onSelect={() => onWriteStyle(s)}>
                    {STYLE_LABELS[s]}
                  </MenuItem>
                ))}
                <MenuSeparator />
                <MenuItem onSelect={() => setDialog('custom')}>Custom…</MenuItem>
              </SubMenu>
              <MenuSeparator />
            </>
          )}
          {verified && (
            <MenuItem icon={<ShieldOff />} onSelect={() => setDialog('revoke')}>
              Revoke
            </MenuItem>
          )}
          <MenuItem icon={<History />} onSelect={() => setDialog('history')}>
            Version history
          </MenuItem>
          {answer.derivedFromAnswerId && (
            <MenuItem icon={<GitCompare />} onSelect={() => setDialog('compare')}>
              Compare with original
            </MenuItem>
          )}
          <MenuItem icon={<Copy />} onSelect={copy}>
            Copy
          </MenuItem>
          {!verified && (
            <>
              <MenuSeparator />
              <MenuItem icon={<Trash2 />} danger onSelect={() => setDialog('delete')}>
                Delete
              </MenuItem>
            </>
          )}
        </Menu>
      </footer>

      {dialog === 'revoke' && <RevokeDialog answer={answer} busy={busy} onConfirm={revoke} onClose={() => setDialog(null)} />}
      <Dialog
        open={dialog === 'delete'}
        onOpenChange={(o) => !o && setDialog(null)}
        title="Delete this Answer?"
        description="It will be removed from your bank. The Question stays."
        footer={
          <>
            <Button variant="ghost" onClick={() => setDialog(null)}>
              Cancel
            </Button>
            <Button variant="danger" onClick={remove} loading={busy}>
              Delete
            </Button>
          </>
        }
      />
      {dialog === 'history' && <VersionHistory answer={answer} onClose={() => setDialog(null)} />}
      {dialog === 'compare' && answer.derivedFromAnswerId && (
        <ComparePanel answer={answer} onClose={() => setDialog(null)} />
      )}
      {dialog === 'custom' && onWriteStyle && (
        <CustomStyleDialog
          onClose={() => setDialog(null)}
          onSubmit={(name) => {
            setDialog(null)
            onWriteStyle('custom', name)
          }}
        />
      )}
    </article>
  )
}

function References({ ids }: { ids: string[] }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="mt-3 text-sm">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="inline-flex items-center gap-1 text-muted hover:text-ink"
      >
        <ChevronRight className={cn('size-3.5 transition-transform', open && 'rotate-90')} />
        Based on {ids.length === 1 ? 'one of your answers' : `${ids.length} of your answers`}
      </button>
      {open && (
        <ul className="mt-1.5 ml-5 space-y-1">
          {ids.map((id) => (
            <RefLink key={id} id={id} />
          ))}
        </ul>
      )}
    </div>
  )
}

function RefLink({ id }: { id: string }) {
  const { data } = useQuestion(id)
  return (
    <li>
      <Link to={`/bank/questions/${id}`} className="text-accent hover:underline">
        {data ? <ChemText inline compact className="inline font-sans text-sm">{data.body}</ChemText> : 'Loading…'}
      </Link>
    </li>
  )
}

function RevokeDialog({
  answer,
  busy,
  onConfirm,
  onClose,
}: {
  answer: Answer
  busy: boolean
  onConfirm: () => void
  onClose: () => void
}) {
  const { data: q } = useQuestion(answer.questionId)
  const papers = q?.usedInPaperIds.length ?? 0
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title="Revoke this Answer?"
      description={
        <>
          It becomes Unverified everywhere it's used
          {papers > 0 ? `, including ${plural(papers, 'Paper')}` : ''}.
        </>
      }
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="danger" onClick={onConfirm} loading={busy}>
            Revoke
          </Button>
        </>
      }
    />
  )
}

function VersionHistory({ answer, onClose }: { answer: Answer; onClose: () => void }) {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: keys.versions(answer.id),
    queryFn: () => api.versions(answer.id),
  })
  const [selected, setSelected] = useState<number | null>(null)
  const current = data?.find((v) => v.version === selected)
  // The API sends oldest first; show the newest at the top.
  const newestFirst = data ? [...data].sort((a, b) => b.version - a.version) : undefined
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      variant="sheet"
      title="Version history"
      description={`${styleLabel(answer.style, answer.customStyleName)} answer`}
    >
      {isLoading && <p className="text-sm text-muted">Loading…</p>}
      {error && (
        <p className="text-sm text-muted">
          Could not load the history.{' '}
          <button className="text-accent underline" onClick={() => refetch()}>
            Try again
          </button>
        </p>
      )}
      {current ? (
        <div>
          <Button variant="link" size="sm" onClick={() => setSelected(null)} className="mb-3">
            ← All versions
          </Button>
          <div className="mb-3 flex items-center gap-2 text-sm">
            <span className="font-medium">Version {current.version}</span>
            <StatusBadge status={current.status} size="sm" />
            <span className="text-muted">· {formatDate(current.createdAt)}</span>
          </div>
          <div className="rounded-xl border border-line bg-surface-2/40 px-4 py-3">
            <ChemText>{current.body}</ChemText>
          </div>
          <p className="mt-2 text-xs text-muted">Read-only. Use Edit on the Answer to change it.</p>
        </div>
      ) : (
        <ol className="divide-y divide-line">
          {newestFirst?.map((v) => (
            <li key={v.version}>
              <button
                type="button"
                onClick={() => setSelected(v.version)}
                className="flex w-full items-center gap-3 rounded-lg px-2 py-3 text-left hover:bg-surface-2"
              >
                <span className="w-16 text-sm font-medium">v{v.version}</span>
                <StatusBadge status={v.status} size="sm" />
                <span className="flex-1 text-sm text-muted">
                  {v.author === 'teacher' ? 'You' : v.author === 'import' ? 'Import' : 'AI'} · {formatDate(v.createdAt)}
                </span>
                {v.version === answer.version && <span className="text-xs text-muted">Current</span>}
              </button>
            </li>
          ))}
        </ol>
      )}
    </Dialog>
  )
}

function ComparePanel({ answer, onClose }: { answer: Answer; onClose: () => void }) {
  // The original's text is the last of its versions (oldest first), from the same endpoint and
  // cache as Version history. There is no GET /answers/:id.
  const originalId = answer.derivedFromAnswerId!
  const { data: versions, isLoading, error, refetch } = useQuery({
    queryKey: keys.versions(originalId),
    queryFn: () => api.versions(originalId),
  })
  const original = versions?.length ? versions[versions.length - 1] : undefined
  const parts = original ? diffWords(original.body, answer.body) : []
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      variant="sheet"
      title="What changed from your answer"
      description="The AI adapted one of your Verified Answers. Check every change before you approve."
    >
      {isLoading && <p className="text-sm text-muted">Loading…</p>}
      {error && (
        <p role="alert" className="text-sm text-muted">
          {error instanceof ApiError && error.status === 404 ? (
            'The original Answer is no longer in your bank, so there is nothing to compare with.'
          ) : (
            <>
              Could not load the original Answer.{' '}
              <button className="text-accent underline" onClick={() => refetch()}>
                Try again
              </button>
            </>
          )}
        </p>
      )}
      {original && (
        <div className="space-y-5">
          <section>
            <h3 className="mb-1.5 text-xs font-medium text-muted uppercase">Original</h3>
            <div className="flex items-center gap-2 text-sm text-muted">
              <StatusBadge status={original.status} size="sm" />
              <span>
                Version {original.version} · {formatDate(original.createdAt)}
              </span>
            </div>
          </section>
          <section>
            <h3 className="mb-1.5 text-xs font-medium text-muted uppercase">Changes</h3>
            <div className="rounded-xl border border-line px-4 py-3 font-mono text-[13px] leading-relaxed whitespace-pre-wrap">
              {parts.map((p, i) =>
                p.kind === 'same' ? (
                  <span key={i}>{p.text}</span>
                ) : p.kind === 'add' ? (
                  <ins key={i} className="rounded-sm bg-verified-bg text-verified no-underline">
                    {p.text}
                  </ins>
                ) : (
                  <del key={i} className="rounded-sm bg-used-bg text-used">
                    {p.text}
                  </del>
                ),
              )}
            </div>
            <p className="mt-2 text-xs text-muted">
              <ins className="bg-verified-bg px-1 text-verified no-underline">Added</ins>{' '}
              <del className="bg-used-bg px-1 text-used">Removed</del>
            </p>
          </section>
          <section>
            <h3 className="mb-1.5 text-xs font-medium text-muted uppercase">New draft</h3>
            <div className="rounded-xl border border-line px-4 py-3">
              <ChemText>{answer.body}</ChemText>
            </div>
          </section>
        </div>
      )}
    </Dialog>
  )
}

function CustomStyleDialog({ onClose, onSubmit }: { onClose: () => void; onSubmit: (name: string) => void }) {
  const [name, setName] = useState('')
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
          <Button variant="primary" disabled={!name.trim()} onClick={() => onSubmit(name.trim())}>
            Write it
          </Button>
        </>
      }
    >
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (name.trim()) onSubmit(name.trim())
        }}
      >
        <Input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="Style name" aria-label="Style name" />
      </form>
    </Dialog>
  )
}
