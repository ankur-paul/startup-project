import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { AlertCircle, CheckCircle2, FileText, Loader2, UploadCloud } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { invalidateBank } from '@/lib/queries'
import type { ImportStatus } from '@/lib/types'
import { cn, plural } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Checkbox } from '@/components/ui/misc'

interface Entry {
  key: string
  file: File
  own: boolean
  job?: ImportStatus
  error?: string
}

/** Import (PLAN §5.5): drop .docx files, one "my own checked work" tick per file, Import. */
export function ImportDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const [entries, setEntries] = useState<Entry[]>([])
  const [started, setStarted] = useState(false)
  const [drag, setDrag] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
  const navigate = useNavigate()

  useEffect(() => {
    if (!open) {
      setEntries([])
      setStarted(false)
    }
  }, [open])

  const add = (files: FileList | File[]) => {
    const list = [...files]
    setEntries((es) => [
      ...es,
      ...list
        .filter((f) => !es.some((e) => e.file.name === f.name && e.file.size === f.size))
        .map((file) => ({ key: `${file.name}-${file.size}-${Math.random()}`, file, own: true })),
    ])
  }

  const update = (key: string, patch: Partial<Entry>) => setEntries((es) => es.map((e) => (e.key === key ? { ...e, ...patch } : e)))

  // Poll each file until the worker has read it.
  useEffect(() => {
    const running = entries.filter((e) => !e.error && e.job && (e.job.state === 'queued' || e.job.state === 'running'))
    if (!running.length) return
    const t = setTimeout(async () => {
      for (const e of running) {
        try {
          const job = await api.importStatus(e.job!.id)
          update(e.key, { job })
          if (job.state === 'done') invalidateBank()
        } catch (err) {
          update(e.key, { error: err instanceof ApiError ? err.message : 'Lost track of this import.' })
        }
      }
    }, 1000)
    return () => clearTimeout(t)
  }, [entries])

  // One request per file, so a file that's refused (too large, say) doesn't stop the others.
  const start = async () => {
    setStarted(true)
    await Promise.all(
      entries.map(async (e) => {
        try {
          const { imports } = await api.startImports([{ file: e.file, ownCheckedWork: e.own }])
          update(e.key, { job: imports[0] })
        } catch (err) {
          update(e.key, { error: err instanceof ApiError ? err.message : 'Could not upload this file.' })
        }
      }),
    )
  }

  const finished = started && entries.every((e) => e.error || e.job?.state === 'done' || e.job?.state === 'failed')
  const totals = entries.reduce(
    (t, e) => {
      const s = e.job?.summary
      return s
        ? {
            added: t.added + s.questionsAdded,
            dupes: t.dupes + s.possibleDuplicates,
            review: t.review + s.needsReview,
            unreadable: t.unreadable + s.unreadable,
          }
        : t
    },
    { added: 0, dupes: 0, review: 0, unreadable: 0 },
  )
  const toReview = totals.dupes + totals.review

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Import files"
      description="Bring your past Word files into your Answer Bank."
      className="w-[min(94vw,580px)]"
      footer={
        !started ? (
          <>
            <Button variant="ghost" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button variant="primary" onClick={start} disabled={!entries.length}>
              Import{entries.length > 1 ? ` ${entries.length} files` : ''}
            </Button>
          </>
        ) : finished ? (
          <>
            <Button variant={toReview ? 'ghost' : 'primary'} onClick={() => onOpenChange(false)}>
              Done
            </Button>
            {toReview > 0 && (
              <Button
                variant="primary"
                onClick={() => {
                  onOpenChange(false)
                  navigate('/review')
                }}
              >
                Go to Review
              </Button>
            )}
          </>
        ) : (
          <span className="mr-auto text-sm text-muted">Reading your files… you can close this; it keeps going.</span>
        )
      }
    >
      {!started && (
        <>
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            onDragOver={(e) => {
              e.preventDefault()
              setDrag(true)
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault()
              setDrag(false)
              add(e.dataTransfer.files)
            }}
            className={cn(
              'flex w-full flex-col items-center gap-2 rounded-2xl border-2 border-dashed border-line-strong px-6 py-8 text-center transition-colors hover:border-accent hover:bg-accent-soft/40',
              drag && 'border-accent bg-accent-soft/60',
            )}
          >
            <UploadCloud className="size-7 text-muted" />
            <span className="text-sm font-medium">Drop Word files here, or click to choose</span>
            <span className="text-xs text-muted">.docx only · up to 20 MB each · several at once</span>
          </button>
          <input
            ref={fileRef}
            type="file"
            accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            multiple
            hidden
            onChange={(e) => {
              if (e.target.files) add(e.target.files)
              e.target.value = ''
            }}
          />
          {entries.length > 0 && (
            <p className="mt-4 text-xs text-muted">
              Ticked: its Answers come in <strong className="text-verified">Verified</strong>. Untick a file you haven't
              checked, and its Answers come in Unverified.
            </p>
          )}
        </>
      )}
      {entries.length > 0 && (
        <ul className={cn('divide-y divide-line', !started && 'mt-2')}>
          {entries.map((e) => (
            <li key={e.key} className="py-3">
              <div className="flex items-center gap-3">
                <FileText className="size-5 shrink-0 text-muted" />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-medium">{e.file.name}</div>
                  {started ? (
                    <JobLine entry={e} />
                  ) : (
                    <div className="mt-1.5">
                      <Checkbox
                        id={`own-${e.key}`}
                        checked={e.own}
                        onCheckedChange={(v) => update(e.key, { own: v })}
                        label="This is my own checked work"
                      />
                    </div>
                  )}
                </div>
                {(!started || e.error || e.job?.state === 'failed') && (
                  <Button
                    variant="link"
                    size="sm"
                    className="text-xs text-muted"
                    onClick={() => setEntries((es) => es.filter((x) => x.key !== e.key))}
                  >
                    Remove
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      {finished && (totals.added > 0 || toReview > 0) && (
        <p className="mt-3 rounded-xl bg-surface-2 px-4 py-3 text-sm">
          {plural(totals.added, 'Question')} added
          {totals.dupes > 0 && ` · ${plural(totals.dupes, 'possible duplicate')}`}
          {totals.review > 0 && ` · ${plural(totals.review, 'item')} ${totals.review === 1 ? 'needs' : 'need'} your review`}
          {totals.unreadable > 0 && ` · ${plural(totals.unreadable, 'file')} couldn't be read`}
        </p>
      )}
    </Dialog>
  )
}

function JobLine({ entry: e }: { entry: Entry }) {
  if (e.error || e.job?.state === 'failed')
    return (
      <div className="mt-1 flex items-center gap-1.5 text-xs text-danger">
        <AlertCircle className="size-3.5" /> {e.error ?? e.job?.error ?? "We couldn't read this file."}
      </div>
    )
  if (!e.job)
    return (
      <div className="mt-1 flex items-center gap-1.5 text-xs text-muted">
        <Loader2 className="size-3.5 animate-spin" /> Uploading…
      </div>
    )
  if (e.job.state === 'queued')
    return (
      <div className="mt-1 flex items-center gap-1.5 text-xs text-muted">
        <Loader2 className="size-3.5 animate-spin" /> Waiting to be read…
      </div>
    )
  if (e.job.state === 'running')
    return (
      <div className="mt-1.5 flex items-center gap-2">
        <div
          className="h-1.5 flex-1 overflow-hidden rounded-full bg-surface-2"
          role="progressbar"
          aria-label={`Reading ${e.file.name}`}
        >
          <div className="import-indeterminate h-full w-1/3 rounded-full bg-accent" />
        </div>
        <span className="text-xs text-muted">Reading…</span>
      </div>
    )
  const s = e.job.summary
  return (
    <div className="mt-1 flex items-center gap-1.5 text-xs text-muted">
      <CheckCircle2 className="size-3.5 text-verified" />
      {s
        ? [
            `${plural(s.questionsAdded, 'Question')} added`,
            s.possibleDuplicates > 0 && plural(s.possibleDuplicates, 'possible duplicate'),
            s.needsReview > 0 && `${plural(s.needsReview, 'item')} to review`,
          ]
            .filter(Boolean)
            .join(' · ')
        : 'Done'}
    </div>
  )
}
