/**
 * Answers and Questions are Markdown where chemistry is written as bare `\ce{...}`
 * and maths as `$...$` (backend PLAN §6.3). remark-math only sees maths inside `$`,
 * so wrap every bare `\ce{}` (with balanced braces) in `$...$` first. A line that is
 * only a `\ce{}` equation gets its own line (hard breaks before and after it).
 *
 * Chat replies arrive in pieces, so the text can end half way through a `\ce{`. An
 * unclosed `\ce{` is left as plain text until its closing brace arrives; wrapping it
 * would make KaTeX draw a red parse error on every partial render.
 */
export function prepareChem(md: string): string {
  let out = ''
  let i = 0
  let math: '' | '$' | '$$' = ''
  let code = false
  while (i < md.length) {
    const ch = md[i]
    if (ch === '\\' && (md[i + 1] === '$' || md[i + 1] === '\\')) {
      out += ch + md[i + 1]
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
      const tok = md[i + 1] === '$' ? '$$' : '$'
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
      if (j >= md.length) {
        // Not closed (yet): leave the rest as it is.
        out += md.slice(i)
        break
      }
      const expr = md.slice(i, j + 1)
      const lineStart = md.lastIndexOf('\n', i - 1) + 1
      const lineEnd = md.indexOf('\n', j)
      const alone =
        md.slice(lineStart, i).trim() === '' && md.slice(j + 1, lineEnd === -1 ? undefined : lineEnd).trim() === ''
      if (alone && lineStart > 0 && !/\n\s*\n$/.test(out)) out = out.replace(/[ \t]*\n([ \t]*)$/, '  \n$1')
      out += `$${expr}$`
      i = j + 1
      if (alone && lineEnd !== -1) {
        // End the line with a hard break too, unless a blank line (a new paragraph) follows anyway.
        if (!/^[ \t]*(\n|$)/.test(md.slice(lineEnd + 1))) out += '  '
        i = lineEnd
      }
      continue
    }
    out += ch
    i++
  }
  return out
}
