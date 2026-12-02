import { describe, expect, it } from 'vitest'
import { renderToStaticMarkup } from 'react-dom/server'
import { ChemText } from '@/components/ChemText'
import { prepareChem } from './chem'

describe('prepareChem', () => {
  it('wraps inline \\ce{} in $', () => {
    expect(prepareChem('Water is \\ce{H2O}.')).toBe('Water is $\\ce{H2O}$.')
  })

  it('handles charges and the > of a carbonyl', () => {
    expect(prepareChem('Ion \\ce{CH3CO-} and \\ce{>C=O} group')).toBe('Ion $\\ce{CH3CO-}$ and $\\ce{>C=O}$ group')
  })

  it('keeps nested braces inside one \\ce{}', () => {
    expect(prepareChem('\\ce{[Cu(NH3)4]^{2+}} is blue')).toBe('$\\ce{[Cu(NH3)4]^{2+}}$ is blue')
  })

  it('leaves $...$ maths alone, \\ce{} inside it too', () => {
    expect(prepareChem('$K_a = \\frac{[\\ce{H+}]}{x}$ and \\ce{H+}')).toBe('$K_a = \\frac{[\\ce{H+}]}{x}$ and $\\ce{H+}$')
    expect(prepareChem('$$\n\\ce{A -> B}\n$$')).toBe('$$\n\\ce{A -> B}\n$$')
  })

  it('leaves code alone', () => {
    expect(prepareChem('`\\ce{X}` and \\ce{Y}')).toBe('`\\ce{X}` and $\\ce{Y}$')
  })

  it('keeps an escaped dollar as text', () => {
    expect(prepareChem('costs \\$5 and \\ce{Na+}')).toBe('costs \\$5 and $\\ce{Na+}$')
  })

  it('puts a \\ce{} on its own line on its own line (hard breaks before and after)', () => {
    expect(prepareChem('The reaction:\n\\ce{CH3CHO + HCN -> CH3CH(OH)CN}\nis an addition.')).toBe(
      'The reaction:  \n$\\ce{CH3CHO + HCN -> CH3CH(OH)CN}$  \nis an addition.',
    )
  })

  it('adds no hard break next to a blank line', () => {
    expect(prepareChem('Before.\n\n\\ce{A -> B}\n\nAfter.')).toBe('Before.\n\n$\\ce{A -> B}$\n\nAfter.')
  })

  it('works on an equation line inside a numbered list', () => {
    expect(prepareChem('1. Step one:\n   \\ce{A -> B}\n2. Step two')).toBe('1. Step one:  \n   $\\ce{A -> B}$  \n2. Step two')
  })

  it('leaves a \\ce{ that is still streaming in as plain text', () => {
    expect(prepareChem('Water is \\ce{H2')).toBe('Water is \\ce{H2')
    expect(prepareChem('\\ce{H2O} and \\ce{[Cu(NH3)4]^{2+')).toBe('$\\ce{H2O}$ and \\ce{[Cu(NH3)4]^{2+')
  })
})

const html = (md: string) => renderToStaticMarkup(<ChemText compact>{md}</ChemText>)
const KATEX_ERROR = /katex-error/

describe('ChemText on agent replies', () => {
  const reply = [
    "Here's a **short** answer.",
    '',
    '- Aldehydes have one alkyl group: \\ce{RCHO}',
    '- Ketones have two: \\ce{R2C=O}',
    '',
    '1. Nucleophile attacks \\ce{>C=O}',
    '2. Protonation gives the alcohol',
    '',
    'The ion \\ce{CH3CO-} forms, and $\\Delta G < 0$.',
    '',
    '\\ce{CH3CHO + HCN -> CH3CH(OH)CN}',
  ].join('\n')

  it('renders bold, both kinds of list, chemistry and maths without KaTeX errors', () => {
    const out = html(reply)
    expect(out).toContain('<strong>short</strong>')
    expect(out).toMatch(/<ul>\s*<li>/)
    expect(out).toMatch(/<ol>\s*<li>/)
    expect(out.match(/class="katex"/g)?.length).toBe(6)
    expect(out).not.toMatch(KATEX_ERROR)
    // Raw source only survives inside MathML's <annotation>, never as visible text.
    expect(out.replace(/<annotation[^>]*>.*?<\/annotation>/gs, '')).not.toContain('\\ce{')
  })

  it('never shows a KaTeX error while a reply streams in', () => {
    for (let n = 1; n <= reply.length; n++) {
      const out = html(reply.slice(0, n))
      // A half-written $...$ shows as text until it closes; a half-written \ce{ too.
      expect(out, `after ${n} characters`).not.toMatch(KATEX_ERROR)
    }
  })
})
