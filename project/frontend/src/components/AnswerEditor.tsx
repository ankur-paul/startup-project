import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { ImagePlus } from 'lucide-react'
import { Button } from './ui/button'
import { Textarea } from './ui/misc'
import { ChemText } from './ChemText'
import { useToast } from './Toast'
import { api, ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'

const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform)

/**
 * Markdown editor with a live ChemText preview. Exactly two save buttons (ADR 0001):
 * Save & Approve (default, Ctrl/⌘+Enter) and Save as Unverified. Editing alone never approves.
 */
export function AnswerEditor({
  initialBody = '',
  onSave,
  onCancel,
  header,
  autoFocus = true,
  saveLabel = 'Save & Approve',
}: {
  initialBody?: string
  onSave: (body: string, approve: boolean) => Promise<unknown>
  onCancel: () => void
  header?: ReactNode
  autoFocus?: boolean
  saveLabel?: string
}) {
  const [body, setBody] = useState(initialBody)
  const [saving, setSaving] = useState<'approve' | 'unverified' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [uploading, setUploading] = useState(false)
  const ref = useRef<HTMLTextAreaElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const toast = useToast()
  const id = useId()

  useEffect(() => {
    if (autoFocus) {
      const el = ref.current
      el?.focus()
      el?.setSelectionRange(el.value.length, el.value.length)
    }
  }, [autoFocus])

  const save = async (approve: boolean) => {
    if (!body.trim()) {
      setError('Write the Answer first.')
      return
    }
    setSaving(approve ? 'approve' : 'unverified')
    setError(null)
    try {
      await onSave(body, approve)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not save. Try again.')
    } finally {
      setSaving(null)
    }
  }

  const insertImage = async (file: File) => {
    setUploading(true)
    try {
      const { url } = await api.uploadImage(file)
      const el = ref.current
      const pos = el?.selectionStart ?? body.length
      const snippet = `\n![${file.name.replace(/\.[^.]+$/, '')}](${url})\n`
      setBody((b) => b.slice(0, pos) + snippet + b.slice(pos))
    } catch (e) {
      toast({ message: e instanceof ApiError ? e.message : 'Could not attach the image.', tone: 'error' })
    } finally {
      setUploading(false)
    }
  }

  return (
    <div
      className="rounded-2xl border border-accent/50 bg-surface p-4 ring-4 ring-accent/10"
      onKeyDown={(e) => {
        if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
          e.preventDefault()
          save(true)
        } else if (e.key === 'Escape') {
          e.stopPropagation()
          onCancel()
        }
      }}
    >
      {header && <div className="mb-3">{header}</div>}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="flex flex-col">
          <label htmlFor={id} className="mb-1.5 flex items-center justify-between text-xs font-medium text-muted">
            <span>Your answer</span>
            <span className="font-normal">
              Chemistry: <code className="text-[11px]">\ce{'{H2SO4}'}</code> · Maths: <code className="text-[11px]">$x^2$</code>
            </span>
          </label>
          <Textarea
            id={id}
            ref={ref}
            value={body}
            onChange={(e) => setBody(e.target.value)}
            rows={10}
            className="min-h-[200px] flex-1 font-mono text-[13px] leading-relaxed"
            placeholder="Write the Answer in your own words…"
            onPaste={(e) => {
              const f = [...e.clipboardData.files].find((x) => x.type.startsWith('image/'))
              if (f) {
                e.preventDefault()
                insertImage(f)
              }
            }}
          />
        </div>
        <div className="flex flex-col">
          <div className="mb-1.5 text-xs font-medium text-muted">Preview</div>
          <div
            className={cn(
              'min-h-[200px] flex-1 overflow-auto rounded-lg border border-dashed border-line-strong px-4 py-3',
              !body.trim() && 'flex items-center justify-center',
            )}
          >
            {body.trim() ? <ChemText>{body}</ChemText> : <span className="text-sm text-muted">Nothing to preview yet</span>}
          </div>
        </div>
      </div>
      {error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <input
          ref={fileRef}
          type="file"
          accept="image/*"
          hidden
          onChange={(e) => {
            const f = e.target.files?.[0]
            if (f) insertImage(f)
            e.target.value = ''
          }}
        />
        <Button variant="ghost" size="sm" onClick={() => fileRef.current?.click()} loading={uploading}>
          {!uploading && <ImagePlus className="size-4" />} Attach image
        </Button>
        <div className="flex-1" />
        <Button variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button size="sm" onClick={() => save(false)} loading={saving === 'unverified'} disabled={!!saving}>
          Save as Unverified
        </Button>
        <Button variant="primary" size="sm" onClick={() => save(true)} loading={saving === 'approve'} disabled={!!saving}>
          {saveLabel}
          <span className="text-[11px] font-normal opacity-75" aria-hidden>
            {isMac ? '⌘↵' : 'Ctrl+↵'}
          </span>
        </Button>
      </div>
    </div>
  )
}
