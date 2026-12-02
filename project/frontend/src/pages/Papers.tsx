import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { FileText, Plus } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { invalidateBank, usePapers } from '@/lib/queries'
import type { PaperListItem } from '@/lib/types'
import { formatDate, plural } from '@/lib/utils'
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
                <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-surface-2 text-muted">
                  <FileText className="size-[18px]" />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{p.title}</div>
                  <div className="mt-0.5 text-sm text-muted">
                    {plural(p.items.length, 'Question')} <span aria-hidden>·</span> <StatusSummary p={p} />
                  </div>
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

/** "12 ✓ · 3 !" — icon + count, with full words for screen readers. */
export function StatusSummary({ p }: { p: Pick<PaperListItem, 'counts' | 'items'> }) {
  const c = p.counts
  const notOk = c.unverified + c.missing
  if (!p.items.length) return <span>Empty</span>
  return (
    <span className="inline-flex gap-2 tabular-nums">
      <span className="text-verified" title={`${c.verified} Verified`}>
        {c.verified} ✓<span className="sr-only"> Verified</span>
      </span>
      {notOk > 0 && (
        <span className="text-unverified" title={`${notOk} not verified`}>
          {notOk} !<span className="sr-only"> not verified</span>
        </span>
      )}
      {c.usedUnreviewed > 0 && (
        <span className="text-used" title={`${c.usedUnreviewed} Used Unreviewed`}>
          {c.usedUnreviewed} ⚠<span className="sr-only"> Used Unreviewed</span>
        </span>
      )}
    </span>
  )
}
