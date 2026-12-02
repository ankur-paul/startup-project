export type DiffPart = { kind: 'same' | 'add' | 'del'; text: string }

/** Token-level diff (LCS). Answers are short, so O(n·m) is fine. */
export function diffWords(a: string, b: string): DiffPart[] {
  // Words, numbers, runs of spaces, or single symbols: so "Zn → Mg" and "0.1 → 0.01" show as small changes.
  const tok = (s: string) => s.match(/[A-Za-z]+|\d+(?:\.\d+)?|\s+|[^\sA-Za-z\d]/g) ?? []
  const x = tok(a)
  const y = tok(b)
  const n = x.length
  const m = y.length
  const dp: number[][] = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0))
  for (let i = n - 1; i >= 0; i--)
    for (let j = m - 1; j >= 0; j--) dp[i][j] = x[i] === y[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1])
  const out: DiffPart[] = []
  const push = (kind: DiffPart['kind'], text: string) => {
    const last = out[out.length - 1]
    if (last && last.kind === kind) last.text += text
    else out.push({ kind, text })
  }
  let i = 0
  let j = 0
  while (i < n && j < m) {
    if (x[i] === y[j]) {
      push('same', x[i])
      i++
      j++
    } else if (dp[i + 1][j] >= dp[i][j + 1]) push('del', x[i++])
    else push('add', y[j++])
  }
  while (i < n) push('del', x[i++])
  while (j < m) push('add', y[j++])
  return out
}
