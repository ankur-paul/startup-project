import { memo } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'
import 'katex/contrib/mhchem'
import { cn } from '@/lib/utils'

/**
 * Answers and Questions are Markdown where chemistry is written as bare `\ce{...}`
 * and maths as `$...$` (backend PLAN §6.3). remark-math only sees maths inside `$`,
 * so wrap every bare `\ce{}` (with balanced braces) in `$...$` first. A line that is
 * only a `\ce{}` equation gets its own line.
 */
export function prepareChem(md: string): string {
  let out = ''
  let i = 0
  let math: '' | '$' | '$$' = ''
  let code = false
  while (i < md.length) {
    const ch = md[i]
    if (ch === '\\' && md[i + 1] === '$') {
      out += '\\$'
      i += 2
      continue
    }
    if (ch === '`' && !math) {
      code = !code
      out += ch
      i++
      continue
    }
    if (!code && ch === '$') {
      const dbl = md[i + 1] === '$'
      const tok = dbl ? '$$' : '$'
      if (!math) math = tok
      else if (math === tok) math = ''
      out += tok
      i += tok.length
      continue
    }
    if (!code && !math && md.startsWith('\\ce{', i)) {
      let depth = 0
      let j = i + 3
      for (; j < md.length; j++) {
        if (md[j] === '{') depth++
        else if (md[j] === '}' && --depth === 0) break
      }
      const expr = md.slice(i, j + 1)
      const lineStart = md.lastIndexOf('\n', i - 1) + 1
      const lineEnd = md.indexOf('\n', j)
      const alone = md.slice(lineStart, i).trim() === '' && md.slice(j + 1, lineEnd === -1 ? undefined : lineEnd).trim() === ''
      if (alone && lineStart > 0 && !/\n\s*\n$/.test(out)) out = out.replace(/[ \t]*\n([ \t]*)$/, '  \n$1')
      out += `$${expr}$`
      i = j + 1
      continue
    }
    out += ch
    i++
  }
  return out
}

const katexOptions = { throwOnError: false, strict: false, output: 'htmlAndMathml' as const }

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
        {prepareChem(children)}
      </ReactMarkdown>
    </div>
  )
})
