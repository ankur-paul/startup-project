/** The Bank's URL: search, filters and which chapter sections are open (PLAN §5.3, ASSUMPTIONS A40). */

export const FILTER_KEYS = ['status', 'chapter', 'topic', 'style'] as const

/** `?open=` value for the "No chapter" section. */
export const NO_CHAPTER = '__none__'

/** The open chapter sections, in URL order; `null` is "No chapter". */
export function openChapters(params: URLSearchParams): (string | null)[] {
  return [...new Set(params.getAll('open'))].map((v) => (v === NO_CHAPTER ? null : v))
}

/** `params` with `chapter`'s section opened or closed. Everything else is kept. */
export function toggleOpen(params: URLSearchParams, chapter: string | null): URLSearchParams {
  const value = chapter ?? NO_CHAPTER
  const open = params.getAll('open')
  const next = new URLSearchParams(params)
  next.delete('open')
  for (const v of open.includes(value) ? open.filter((x) => x !== value) : [...open, value]) next.append('open', v)
  return next
}

/** The search, filters and open sections, for the Question page's Back link. */
export function bankSearch(params: URLSearchParams): string {
  const kept = new URLSearchParams()
  for (const k of ['q', ...FILTER_KEYS]) {
    const v = params.get(k)
    if (v) kept.set(k, v)
  }
  for (const v of new Set(params.getAll('open'))) kept.append('open', v)
  return kept.toString()
}
