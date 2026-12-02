import { memo, useDeferredValue } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'
import 'katex/contrib/mhchem'
import { prepareChem } from '@/lib/chem'
import { cn } from '@/lib/utils'

const katexOptions = { throwOnError: false, strict: false, output: 'htmlAndMathml' as const }

/** Markdown with `\ce{}` chemistry and `$...$` maths (see `prepareChem`). */
export const ChemText = memo(function ChemText({
  children,
  className,
  compact,
  inline,
}: {
  children: string
  className?: string
  compact?: boolean
  /** Render paragraphs as spans (for one-line previews inside buttons/links). */
  inline?: boolean
}) {
  // A streamed chat reply re-renders on every piece; let React skip pieces when it falls behind.
  const md = useDeferredValue(children)
  return (
    <div className={cn('chem-text', compact && 'compact', className)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[[rehypeKatex, katexOptions]]}
        components={{
          a: ({ node: _n, ...props }) => <a {...props} target="_blank" rel="noreferrer" className="text-accent underline" />,
          img: ({ node: _n, alt, ...props }) => <img {...props} alt={alt ?? 'Attached image'} loading="lazy" />,
          ...(inline ? { p: ({ children }) => <span>{children} </span> } : {}),
        }}
      >
        {prepareChem(md)}
      </ReactMarkdown>
    </div>
  )
})
