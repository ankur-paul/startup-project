import { describe, expect, it } from 'vitest'
import type { Answer, AnswerStyle, VerificationStatus } from './types'
import { attentionStatus, sortByStyle, chapterHue, chapterSymbol } from './utils'

const answer = (status: VerificationStatus, style: AnswerStyle = 'short', customStyleName?: string) =>
  ({ status, style, customStyleName }) as Answer

describe('attentionStatus', () => {
  it('is none with no Answers', () => {
    expect(attentionStatus({ answers: [] })).toBe('none')
  })

  it('is verified when every Answer is Verified', () => {
    expect(attentionStatus({ answers: [answer('verified'), answer('verified', 'detailed')] })).toBe('verified')
  })

  it('is unverified when one of them is Unverified', () => {
    expect(attentionStatus({ answers: [answer('verified', 'step_by_step'), answer('unverified')] })).toBe('unverified')
  })

  it('is used_unreviewed when one of them is Used Unreviewed', () => {
    expect(attentionStatus({ answers: [answer('verified'), answer('used_unreviewed', 'detailed')] })).toBe(
      'used_unreviewed',
    )
  })

  it('puts Used Unreviewed ahead of Unverified, in either order', () => {
    expect(attentionStatus({ answers: [answer('unverified'), answer('used_unreviewed', 'detailed')] })).toBe(
      'used_unreviewed',
    )
    expect(attentionStatus({ answers: [answer('used_unreviewed'), answer('unverified', 'detailed')] })).toBe(
      'used_unreviewed',
    )
  })
})

describe('sortByStyle', () => {
  it('puts built-in styles in their order, then custom ones by name', () => {
    const sorted = sortByStyle([
      answer('verified', 'custom', 'viva'),
      answer('verified', 'step_by_step'),
      answer('verified', 'custom', 'Board exam'),
      answer('verified', 'short'),
      answer('verified', 'with_mechanism'),
    ])
    expect(sorted.map((a) => a.customStyleName ?? a.style)).toEqual([
      'short',
      'step_by_step',
      'with_mechanism',
      'Board exam',
      'viva',
    ])
  })
})

describe('chapterSymbol and chapterHue', () => {
  it('makes a two-letter symbol like an element', () => {
    expect(chapterSymbol('Aldehydes & Ketones')).toBe('Ak')
    expect(chapterSymbol('Equilibrium')).toBe('Eq')
    expect(chapterSymbol('Haloalkanes and Haloarenes')).toBe('Ha')
    expect(chapterSymbol('p-Block Elements')).toBe('Pb')
    expect(chapterSymbol('123')).toBe('?')
  })
  it('gives a chapter the same hue every time, one of six', () => {
    expect(chapterHue('Equilibrium')).toBe(chapterHue('equilibrium'))
    for (const c of ['Equilibrium', 'Redox Reactions', 'Chemical Bonding']) {
      expect(chapterHue(c)).toBeGreaterThanOrEqual(1)
      expect(chapterHue(c)).toBeLessThanOrEqual(6)
    }
  })
})
