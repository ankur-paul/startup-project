import { describe, expect, it } from 'vitest'
import { bankSearch, NO_CHAPTER, openChapters, toggleOpen } from './bankUrl'

const p = (s: string) => new URLSearchParams(s)

describe('openChapters', () => {
  it('reads each open section, with __none__ as No chapter', () => {
    expect(openChapters(p('open=Haloalkanes&open=__none__&open=Electrochemistry'))).toEqual([
      'Haloalkanes',
      null,
      'Electrochemistry',
    ])
  })

  it('is empty with nothing open, and ignores repeats', () => {
    expect(openChapters(p('q=x'))).toEqual([])
    expect(openChapters(p('open=A&open=A'))).toEqual(['A'])
  })
})

describe('toggleOpen', () => {
  it('opens a closed section and keeps the rest of the URL', () => {
    expect(toggleOpen(p('open=A&status=verified'), 'Aldehydes, Ketones').toString()).toBe(
      'status=verified&open=A&open=Aldehydes%2C+Ketones',
    )
  })

  it('closes an open one', () => {
    expect(toggleOpen(p('open=A&open=B'), 'A').toString()).toBe('open=B')
  })

  it('uses __none__ for No chapter', () => {
    const opened = toggleOpen(p(''), null)
    expect(opened.getAll('open')).toEqual([NO_CHAPTER])
    expect(toggleOpen(opened, null).toString()).toBe('')
  })
})

describe('bankSearch', () => {
  it('keeps search, filters and open sections, and drops the rest', () => {
    expect(bankSearch(p('q=sn1&chapter=X&open=A&open=__none__&import=1'))).toBe(
      'q=sn1&chapter=X&open=A&open=__none__',
    )
  })
})
