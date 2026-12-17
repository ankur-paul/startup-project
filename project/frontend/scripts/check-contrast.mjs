// Checks WCAG AA contrast (4.5:1 for text) for every status badge and text token,
// in both themes, by reading the custom properties straight from src/index.css.
// Run: npm run check:contrast
import { readFileSync } from 'node:fs'

const css = readFileSync(new URL('../src/index.css', import.meta.url), 'utf8')
const block = (sel) => {
  const m = css.match(new RegExp(`${sel.replace('.', '\\.')} \\{([\\s\\S]*?)\\n\\}`))
  return Object.fromEntries([...m[1].matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})/g)].map(([, k, v]) => [k, v]))
}
const lum = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
const ratio = (a, b) => {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p)
  return (x + 0.05) / (y + 0.05)
}
const PAIRS = [
  ['verified-fg', 'verified-bg'],
  ['unverified-fg', 'unverified-bg'],
  ['used-fg', 'used-bg'],
  ['none-fg', 'none-bg'],
  ['text', 'bg'],
  ['text', 'surface'],
  ['muted', 'bg'],
  ['muted', 'surface'],
  ['accent-fg', 'accent'],
  ['accent', 'surface'],
  ['verified-fg', 'surface'],
  // The Verified badge has no fill, so it sits on whatever is behind it (A37).
  ['verified-fg', 'bg'],
  ['verified-fg', 'surface-2'],
  ['unverified-fg', 'surface'],
  ['used-fg', 'surface'],
  // The navigation bar (white and muted text on indigo, at rest, hovered and active).
  ['nav-fg', 'nav-bg'],
  ['nav-muted', 'nav-bg'],
  ['nav-muted', 'nav-hover'],
  ['nav-fg', 'nav-active'],
  // Chapter tiles.
  ...[1, 2, 3, 4, 5, 6].map((n) => [`el-${n}-fg`, `el-${n}-bg`]),
]
let failed = 0
for (const [name, sel] of [['light', ':root'], ['dark', '.dark']]) {
  const t = block(sel)
  for (const [fg, bg] of PAIRS) {
    const r = ratio(t[fg], t[bg])
    const ok = r >= 4.5
    if (!ok) failed++
    console.log(`${ok ? '✓' : '✗'} ${name.padEnd(5)} ${fg} on ${bg}: ${r.toFixed(2)}:1`)
  }
}
if (failed) {
  console.error(`\n${failed} pair(s) below 4.5:1`)
  process.exit(1)
}
console.log('\nAll pairs meet WCAG AA (4.5:1).')
