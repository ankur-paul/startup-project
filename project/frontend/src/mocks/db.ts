// In-memory mock backend state, saved to localStorage so a page reload keeps
// what you did. Reset with ?mock=reset, or start empty with ?mock=empty.
import type {
  Answer,
  AnswerStyle,
  AnswerVersion,
  ImportStatus,
  ImportResult,
  Paper,
  Question,
  Settings,
  StoredMessage,
  Teacher,
  VerificationStatus,
} from '@/lib/types'
import { buildSeed } from './seed'

export interface MockDb {
  teacher: Teacher
  password: string
  session: boolean
  questions: Question[]
  deletedQuestionIds: string[]
  versions: Record<string, AnswerVersion[]>
  papers: Paper[]
  duplicates: {
    id: string
    origin: 'chat' | 'import' // mock bookkeeping only; the API doesn't send it
    newQuestionId: string
    candidateId: string
    state: 'pending' | 'same' | 'different'
  }[]
  importResults: (ImportResult & { state: 'pending' | 'accepted' | 'discarded' })[]
  imports: (ImportStatus & { startedAt: number; resultIds: string[] })[]
  conversations: {
    id: string
    title: string
    updatedAt: string
    messages: StoredMessage[]
    lastQuestionId?: string
    lastAnswerId?: string
  }[]
  settings: Settings
  approvals: Record<string, { from: VerificationStatus; at: number }>
  links: [string, string][]
  files: Record<string, string>
  seq: number
}

const KEY = 'copilot-mock-db-v2' // v2: API shapes from PLAN §8 (T27)

function load(): MockDb {
  const params = new URLSearchParams(location.search)
  const mode = params.get('mock')
  if (mode === 'reset' || mode === 'empty') {
    const fresh = buildSeed(mode === 'empty')
    fresh.session = true
    params.delete('mock')
    history.replaceState(null, '', location.pathname + (params.size ? `?${params}` : ''))
    return fresh
  }
  try {
    const raw = localStorage.getItem(KEY)
    if (raw) return JSON.parse(raw) as MockDb
  } catch {
    /* storage unavailable: fall back to a fresh seed */
  }
  return buildSeed()
}

export const db: MockDb = load()

export function save() {
  try {
    localStorage.setItem(KEY, JSON.stringify(db))
  } catch {
    /* quota or private mode — the mock just won't survive a reload */
  }
}
save()

export const now = () => new Date().toISOString()
export const newId = (p: string) => `${p}_${(++db.seq).toString(36)}`

// ── lookups ────────────────────────────────────────────────────────────────

export function liveQuestions() {
  return db.questions.filter((q) => !db.deletedQuestionIds.includes(q.id))
}

export function getQuestion(id: string) {
  return liveQuestions().find((q) => q.id === id)
}

export function getAnswer(id: string): Answer | undefined {
  for (const q of liveQuestions()) {
    const a = q.answers.find((x) => x.id === id)
    if (a) return a
  }
}

export function findAnswerFor(q: Question, style: AnswerStyle, customName?: string) {
  return q.answers.find((a) => a.style === style && (style !== 'custom' || a.customStyleName === customName))
}

/** Question with its computed links (similar questions, papers that use it). */
export function hydrate(q: Question): Question {
  const usedInPaperIds = db.papers.filter((p) => p.items.some((i) => i.questionId === q.id)).map((p) => p.id)
  const linked = db.links.flatMap(([a, b]) => (a === q.id ? [b] : b === q.id ? [a] : []))
  const similar = searchQuestions(plain(q.body))
    .filter((r) => r.q.id !== q.id && r.score > 0.3)
    .slice(0, 3)
    .map((r) => r.q.id)
  const similarQuestionIds = [...new Set([...linked, ...similar])].filter((id) => getQuestion(id))
  return { ...q, usedInPaperIds, similarQuestionIds, answers: q.answers.map((a) => ({ ...a })) }
}

// ── search: a crude stand-in for the backend's keyword + trigram + vector fusion ──

export function plain(s: string) {
  return s
    .replace(/\\ce\{/g, ' ')
    .replace(/\\[a-zA-Z]+/g, ' ')
    .replace(/[{}$^_*\\]/g, ' ')
    .toLowerCase()
}

const STOP = new Set('the a an of to in and is for with what why how on by be are from at as its it this that give write explain state'.split(' '))

export function tokens(s: string) {
  return plain(s)
    .replace(/tert-?butyl|t-butyl/g, 'tertbutyl')
    .split(/[^a-z0-9+]+/)
    .filter((t) => t.length > 1 && !STOP.has(t))
}

export function similarity(a: string, b: string) {
  const ta = new Set(tokens(a))
  const tb = new Set(tokens(b))
  if (!ta.size || !tb.size) return 0
  let hit = 0
  for (const t of ta) if (tb.has(t) || [...tb].some((x) => x.length > 4 && (x.startsWith(t) || t.startsWith(x)))) hit++
  return hit / Math.max(ta.size, tb.size)
}

export function searchQuestions(query: string) {
  const qt = tokens(query)
  return liveQuestions()
    .map((q) => {
      const hay = tokens(`${q.body} ${q.chapter ?? ''} ${q.topics.join(' ')} ${q.answers.map((a) => a.body).join(' ')}`)
      const set = new Set(hay)
      let score = 0
      for (const t of qt) {
        if (set.has(t)) score += 1
        else if (hay.some((h) => h.startsWith(t) || (t.length > 4 && t.startsWith(h)))) score += 0.6
      }
      return { q, score: qt.length ? score / qt.length : 0 }
    })
    .filter((r) => r.score > 0)
    .sort((a, b) => b.score - a.score)
}

// ── verification state machine (mirrors backend PLAN §5) ─────────────────────

export function pushVersion(a: Answer, author: AnswerVersion['author']) {
  ;(db.versions[a.id] ??= []).push({
    id: newId('v'),
    version: a.version,
    body: a.body,
    status: a.status,
    author,
    webSources: a.webSources ?? [],
    createdAt: a.updatedAt,
  })
}

export function setStatus(a: Answer, to: VerificationStatus) {
  a.status = to
  const list = db.versions[a.id]
  if (list?.length) list[list.length - 1].status = to
}

export function createAnswer(
  q: Question,
  data: Pick<Answer, 'style' | 'body' | 'status' | 'source'> & Partial<Answer>,
): Answer {
  const a: Answer = {
    id: newId('a'),
    questionId: q.id,
    version: 1,
    updatedAt: now(),
    ...data,
  }
  q.answers.push(a)
  pushVersion(a, data.source === 'teacher' ? 'teacher' : data.source === 'import' ? 'import' : 'ai')
  return a
}

export function createQuestion(body: string, chapter?: string, topics: string[] = []): Question {
  const q: Question = {
    id: newId('q'),
    body,
    chapter,
    topics,
    answers: [],
    similarQuestionIds: [],
    usedInPaperIds: [],
    createdAt: now(),
  }
  db.questions.push(q)
  return q
}

export function guessChapter(text: string): string | undefined {
  const t = text.toLowerCase()
  if (/aldehyde|ketone|ethanal|propanone|carbonyl|aldol|cannizzaro|tollens|fehling/.test(t)) return 'Aldehydes & Ketones'
  if (/halo|bromide|chloride|iodide|sn1|sn2|s_n/.test(t)) return 'Haloalkanes'
  if (/cell|emf|electro|nernst|conductiv|kohlrausch|electrode/.test(t)) return 'Electrochemistry'
  if (/hybrid|bond|vsepr|shape|molecul/.test(t)) return 'Chemical Bonding'
  if (/redox|oxidation|kmno4|balanc/.test(t)) return 'Redox Reactions'
  if (/mole|molar|empirical|stoichiom/.test(t)) return 'Some Basic Concepts'
}

// ── papers ──────────────────────────────────────────────────────────────────

export function paperCounts(p: Paper) {
  const c = { verified: 0, unverified: 0, usedUnreviewed: 0, missing: 0 }
  for (const it of p.items) {
    const q = getQuestion(it.questionId)
    const a = q && findAnswerFor(q, it.answerStyle, it.customStyleName)
    if (!a) c.missing++
    else if (a.status === 'verified') c.verified++
    else if (a.status === 'used_unreviewed') c.usedUnreviewed++
    else c.unverified++
  }
  return c
}

export function livePaper(p: Paper): Paper {
  return {
    ...p,
    items: p.items
      .filter((i) => getQuestion(i.questionId))
      .map((i) => ({ ...i, answerId: findAnswerFor(getQuestion(i.questionId)!, i.answerStyle, i.customStyleName)?.id })),
  }
}
