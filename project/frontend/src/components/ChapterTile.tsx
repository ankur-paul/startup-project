import { chapterHue, chapterSymbol, cn } from '@/lib/utils'

/**
 * A chapter as an element tile: the symbol in the middle and, like an atomic number, the number of Questions in the
 * corner. Decoration only: the chapter name and count are always written out next to it.
 */
export function ChapterTile({
  chapter,
  count,
  size = 'md',
  className,
}: {
  chapter: string | null
  count?: number
  size?: 'sm' | 'md'
  className?: string
}) {
  const hue = chapter ? chapterHue(chapter) : 0
  const style = hue
    ? { color: `var(--el-${hue}-fg)`, background: `var(--el-${hue}-bg)`, borderColor: `color-mix(in srgb, var(--el-${hue}-fg) 30%, transparent)` }
    : undefined
  return (
    <span
      aria-hidden
      style={style}
      className={cn(
        'relative inline-flex shrink-0 items-center justify-center rounded-md border font-serif font-semibold leading-none',
        !hue && 'border-dashed border-line-strong bg-surface-2 text-muted',
        size === 'md' ? 'size-11 text-[19px]' : 'size-6 rounded text-[11px]',
        className,
      )}
    >
      {count !== undefined && size === 'md' && (
        <span className="absolute top-[3px] left-[4px] font-sans text-[9px] font-semibold tabular-nums opacity-80">
          {count}
        </span>
      )}
      {chapter ? chapterSymbol(chapter) : '—'}
    </span>
  )
}
