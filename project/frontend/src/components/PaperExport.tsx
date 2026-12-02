import { useState } from 'react'
import { Link } from 'react-router'
import { Download } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { invalidateBank, useQuestion } from '@/lib/queries'
import type { DisplayStatus, PaperItem } from '@/lib/types'
import { plural } from '@/lib/utils'
import { Button } from './ui/button'
import { Dialog } from './ui/dialog'
import { ChemText } from './ChemText'
import { StatusBadge } from './StatusBadge'
import { useToast } from './Toast'

/**
 * "Download" for a Paper outside the Paper builder (the chat's PaperSummaryCard). Same flow as the
 * builder's Export (PLAN §5.4): check first; if any Answer isn't Verified, the Teacher must
 * choose Export anyway (those become Used Unreviewed) or go and review them. Then both Word files
 * download and a toast links to them.
 */
export function PaperExportButton({ paperId }: { paperId: string }) {
  const toast = useToast()
  const [exporting, setExporting] = useState(false)
  const [unverified, setUnverified] = useState<PaperItem[] | null>(null)

  const exportNow = async (acceptUnverified: boolean) => {
    setExporting(true)
    try {
      const res = await api.exportPaper(paperId, acceptUnverified)
      setUnverified(null)
      invalidateBank() // Export anyway made those Answers Used Unreviewed.
      toast({
        duration: 15000,
        message: (
          <span>
            Exported.{' '}
            <a href={res.questionPaperUrl} download className="font-semibold underline">
              Question Paper
            </a>{' '}
            ·{' '}
            <a href={res.answerKeyUrl} download className="font-semibold underline">
              Answer Key
            </a>
          </span>
        ),
      })
      for (const url of [res.questionPaperUrl, res.answerKeyUrl]) {
        const a = document.createElement('a')
        a.href = url
        a.download = ''
        a.click()
      }
    } catch (e) {
      toast({ message: e instanceof ApiError ? e.message : 'Export failed. Try again.', tone: 'error' })
    } finally {
      setExporting(false)
    }
  }

  const start = async () => {
    setExporting(true)
    try {
      const check = await api.exportCheck(paperId)
      if (check.unverified.length === 0) await exportNow(false)
      else setUnverified(check.unverified)
    } catch (e) {
      toast({ message: e instanceof ApiError ? e.message : 'Could not check the Paper. Try again.', tone: 'error' })
    } finally {
      setExporting(false)
    }
  }

  return (
    <>
      <Button size="sm" onClick={start} loading={exporting && !unverified}>
        {!(exporting && !unverified) && <Download className="size-3.5" />} Download
      </Button>
      {unverified && (
        <Dialog
          open
          onOpenChange={(o) => !o && setUnverified(null)}
          title={`${plural(unverified.length, 'Answer')} in this Paper ${unverified.length === 1 ? "isn't" : "aren't"} verified yet.`}
          description="Students should only get Answers you've checked. If you export anyway, these are marked Used Unreviewed."
          footer={
            <>
              <Button onClick={() => exportNow(true)} loading={exporting}>
                Export anyway
              </Button>
              <Link
                to={`/papers/${paperId}`}
                onClick={() => setUnverified(null)}
                className="inline-flex h-9 items-center rounded-lg bg-accent px-4 text-sm font-medium text-accent-fg shadow-sm hover:bg-accent-hover"
              >
                Review them
              </Link>
            </>
          }
        >
          <ul className="divide-y divide-line">
            {unverified.map((u, i) => (
              <UnverifiedRow key={`${u.questionId}-${i}`} item={u} />
            ))}
          </ul>
        </Dialog>
      )}
    </>
  )
}

function UnverifiedRow({ item }: { item: PaperItem }) {
  const q = useQuestion(item.questionId)
  const status: DisplayStatus = item.answerId
    ? (q.data?.answers.find((a) => a.id === item.answerId)?.status ?? 'unverified')
    : 'none'
  return (
    <li className="flex items-center gap-3 py-2.5 text-sm">
      <span className="min-w-0 flex-1">
        {q.data ? (
          <ChemText inline compact className="line-clamp-1 font-sans text-sm">
            {q.data.body}
          </ChemText>
        ) : (
          <span className="text-muted">{q.isError ? 'Question' : 'Loading…'}</span>
        )}
      </span>
      <StatusBadge status={status} size="sm" />
    </li>
  )
}
