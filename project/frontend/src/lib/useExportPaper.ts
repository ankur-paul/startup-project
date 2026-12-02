import { createElement, useRef, useState } from 'react'
import { api, ApiError } from './api'
import { invalidateBank } from './queries'
import type { ExportFormat, PaperItem } from './types'
import { useToast } from '@/components/Toast'

/**
 * Export a Paper to its two files, Word or PDF (PLAN §5.4, T28): check for Answers that aren't
 * Verified, ask about them, export, download both files.
 *
 * `start(format)` runs the export check and exports at once when every Answer is Verified. Otherwise it
 * fills `unverified`, and the caller shows its dialog: `exportAnyway()` exports and turns those
 * Answers into Used Unreviewed, `dismiss()` closes it.
 *
 * `prepare` runs first (the Paper builder saves its last edits there); export stops if it returns
 * false, so a Paper never goes out without the Teacher's latest changes.
 */
export function useExportPaper(paperId: string, opts?: { prepare?: () => Promise<boolean> }) {
  const toast = useToast()
  const [checking, setChecking] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [unverified, setUnverified] = useState<PaperItem[] | null>(null)
  // The format picked in `start()`, kept for "Export anyway".
  const format = useRef<ExportFormat>('docx')

  const fail = (e: unknown, fallback: string) =>
    toast({ message: e instanceof ApiError ? e.message : fallback, tone: 'error' })

  const exportNow = async (acceptUnverified: boolean) => {
    setExporting(true)
    try {
      const res = await api.exportPaper(paperId, acceptUnverified, format.current)
      setUnverified(null)
      // Exporting anyway turns those Answers into Used Unreviewed (the backend does it); refetch to show it.
      invalidateBank()
      toast({
        duration: 15000,
        message: createElement(
          'span',
          null,
          'Exported. ',
          createElement('a', { href: res.questionPaperUrl, download: '', className: 'font-semibold underline' }, 'Question Paper'),
          ' · ',
          createElement('a', { href: res.answerKeyUrl, download: '', className: 'font-semibold underline' }, 'Answer Key'),
        ),
      })
      for (const url of [res.questionPaperUrl, res.answerKeyUrl]) {
        const a = document.createElement('a')
        a.href = url
        a.download = ''
        a.click()
      }
    } catch (e) {
      // An Answer changed between the check and the export: show the fresh list.
      if (e instanceof ApiError && e.code === 'unverified_items') {
        try {
          setUnverified((await api.exportCheck(paperId)).unverified)
          return
        } catch {
          /* fall through to the error toast */
        }
      }
      fail(e, 'Export failed. Try again.')
    } finally {
      setExporting(false)
    }
  }

  const start = async (fmt: ExportFormat = 'docx') => {
    format.current = fmt
    setChecking(true)
    try {
      if (opts?.prepare && !(await opts.prepare())) return
      const check = await api.exportCheck(paperId)
      if (check.unverified.length === 0) await exportNow(false)
      else setUnverified(check.unverified)
    } catch (e) {
      fail(e, 'Could not check the Paper. Try again.')
    } finally {
      setChecking(false)
    }
  }

  return {
    start,
    exportAnyway: () => exportNow(true),
    dismiss: () => setUnverified(null),
    /** Items to ask about, or null when no dialog is due. */
    unverified,
    /** Checking or exporting from `start()`: drive the Export button's spinner. */
    busy: checking,
    /** The export itself is running: drive "Export anyway". */
    exporting,
  }
}
