import { FileText, Globe, PenLine, Sparkles, CornerDownRight, ExternalLink } from 'lucide-react'
import type { Answer } from '@/lib/types'
import { Popover } from './ui/menu'

const chip =
  'inline-flex h-6 items-center gap-1 rounded-full border border-line px-2 text-xs text-muted whitespace-nowrap'

/** Where an Answer's text came from (PLAN §4). */
export function SourceChip({ answer, onOpenOriginal }: { answer: Answer; onOpenOriginal?: () => void }) {
  if (answer.derivedFromAnswerId)
    return (
      <button type="button" className={`${chip} hover:border-line-strong hover:text-ink`} onClick={onOpenOriginal}>
        <CornerDownRight className="size-3" aria-hidden /> Based on your answer
      </button>
    )
  if (answer.source === 'web') {
    const n = answer.webSources?.length ?? 0
    return (
      <Popover
        trigger={
          <button type="button" className={`${chip} hover:border-line-strong hover:text-ink`} aria-label={`Web, ${n} sources`}>
            <Globe className="size-3" aria-hidden /> Web · {n} {n === 1 ? 'source' : 'sources'}
          </button>
        }
        className="w-80"
      >
        <p className="mb-2 text-xs font-medium text-muted">Drafted from these pages</p>
        <ul className="space-y-1.5">
          {answer.webSources?.map((s) => (
            <li key={s.url}>
              <a
                href={s.url}
                target="_blank"
                rel="noreferrer"
                className="group flex items-start gap-2 rounded-md text-sm hover:text-accent"
              >
                <ExternalLink className="mt-0.5 size-3.5 shrink-0 text-muted group-hover:text-accent" />
                <span>
                  {s.title}
                  <span className="block text-xs text-muted">{new URL(s.url).hostname}</span>
                </span>
              </a>
            </li>
          ))}
        </ul>
      </Popover>
    )
  }
  const meta = {
    teacher: { Icon: PenLine, label: 'Teacher' },
    import: { Icon: FileText, label: 'Import' },
    ai: { Icon: Sparkles, label: 'AI' },
    web: { Icon: Globe, label: 'Web' },
  }[answer.source]
  return (
    <span className={chip}>
      <meta.Icon className="size-3" aria-hidden /> {meta.label}
    </span>
  )
}
