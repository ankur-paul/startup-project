import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { FileText, Plus } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { invalidateBank, usePapers } from '@/lib/queries'
import type { PaperListItem } from '@/lib/types'
import { cn, formatDate, plural } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { PageHeader } from '@/components/ui/misc'
import { EmptyState, ErrorState, RowSkeletons } from '@/components/States'
import { useToast } from '@/components/Toast'

export function PapersPage() {
  const papers = usePapers()
  const navigate = useNavigate()
  const toast = useToast()
  const [creating, setCreating] = useState(false)

  const create = async () => {
    setCreating(true)
    try {
      const p = await api.createPaper('Untitled Paper')
      invalidateBank()
      navigate(`/papers/${p.id}?new=1`)
    } catch (e) {
      toast({ message: e instanceof ApiError ? e.message : 'Could not create a Paper.', tone: 'error' })
      setCreating(false)
    }
  }

  return (
    <div className="mx-auto max-w-[860px] px-6 py-8 lg:px-10">
      <PageHeader
        title="Papers"
        actions={
          papers.data?.length ? (
            <Button variant="primary" onClick={create} loading={creating}>
              {!creating && <Plus className="size-4" />} New Paper
            </Button>
          ) : null
        }
      />
      {papers.isPending && <RowSkeletons count={4} />}
      {papers.isError && <ErrorState error={papers.error} onRetry={() => papers.refetch()} />}
      {papers.data?.length === 0 && (
        <EmptyState
          icon={<FileText />}
          title="No Papers yet. Build one here, or ask for one in Chat."
          action={
            <Button variant="primary" onClick={create} loading={creating}>
              {!creating && <Plus className="size-4" />} New Paper
            </Button>
          }
        />
      )}
      {!!papers.data?.length && (
        <ul className="divide-y divide-line">
          {papers.data.map((p) => (
            <li key={p.id}>
              <Link to={`/papers/${p.id}`} className="-mx-3 flex items-center gap-4 rounded-xl px-3 py-4 hover:bg-surface">
                <div
                  className={cn(
                    'flex size-9 shrink-0 items-center justify-center rounded-lg',
                    isReady(p) ? 'bg-verified-bg text-verified' : 'bg-accent-soft text-accent',
                  )}
                >
                  <FileText className="size-[18px]" />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{p.title}</div>
                  <div className="mt-0.5 text-sm text-muted">
                    {plural(p.questionCount, 'Question')} <span aria-hidden>·</span> <StatusSummary p={p} />
                  </div>
                  <PaperProgress p={p} />
                </div>
                <span className="shrink-0 text-sm text-muted">{formatDate(p.updatedAt)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** "12 ✓ · 3 !" — icon + count, with full words for screen readers. "!" is Unverified (including
 *  Used Unreviewed) plus items with no Answer in their style. */
export function StatusSummary({ p }: { p: PaperListItem }) {
  const notOk = p.unverifiedCount + p.missingCount
  if (!p.questionCount) return <span>Empty</span>
  return (
    <span className="inline-flex gap-2 tabular-nums">
      <span className="text-verified" title={`${p.verifiedCount} Verified`}>
        {p.verifiedCount} ✓<span className="sr-only"> Verified</span>
      </span>
      {notOk > 0 && (
        <span className="text-unverified" title={`${notOk} not verified`}>
          {notOk} !<span className="sr-only"> not verified</span>
        </span>
      )}
    </span>
  )
}

const isReady = (p: PaperListItem) => p.questionCount > 0 && p.verifiedCount === p.questionCount

/** How much of the Paper is checked, as one bar: green Verified, amber not yet, grey no Answer. The words beside it
 *  say the same, so the bar is hidden from screen readers. */
function PaperProgress({ p }: { p: PaperListItem }) {
  if (!p.questionCount) return null
  const pct = (n: number) => `${(n / p.questionCount) * 100}%`
  return (
    <div aria-hidden className="mt-2 flex h-1.5 w-full max-w-72 gap-px overflow-hidden rounded-full bg-surface-2">
      <div className="bg-verified" style={{ width: pct(p.verifiedCount) }} />
      <div className="bg-unverified" style={{ width: pct(p.unverifiedCount) }} />
      <div className="bg-line-strong" style={{ width: pct(p.missingCount) }} />
    </div>
  )
}
