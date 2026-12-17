import type {
  Answer,
  ChapterSummary,
  AnswerStyle,
  AnswerVersion,
  ChatEvent,
  Conversation,
  ConversationSummary,
  ExportFormat,
  ImportStatus,
  Paper,
  PaperItem,
  PaperListItem,
  Question,
  QuestionFilters,
  ReviewData,
  Settings,
  Teacher,
} from './types'
import { readEventStream } from './sse'

export const API_BASE = '/api'

/** Error shape from backend PLAN §10: { error: { code, message } }. `message` is safe to show. */
export class ApiError extends Error {
  status: number
  code: string
  data?: unknown
  constructor(status: number, code: string, message: string, data?: unknown) {
    super(message)
    this.status = status
    this.code = code
    this.data = data
  }
}

type SessionListener = () => void
const sessionListeners = new Set<SessionListener>()
/** Fires when any request comes back 401, so the shell can send the Teacher to Login. */
export function onSessionExpired(fn: SessionListener) {
  sessionListeners.add(fn)
  return () => sessionListeners.delete(fn)
}

// A 401 from these means a wrong password or no session yet, not a session that ended.
const NO_SESSION_PATHS = new Set(['/auth/login', '/me'])

async function toApiError(res: Response, path: string): Promise<ApiError> {
  let code = 'unknown'
  let message = 'Something went wrong. Please try again.'
  let data: unknown
  try {
    const body = await res.json()
    data = body
    if (body?.error?.message) message = body.error.message
    if (body?.error?.code) code = body.error.code
  } catch {
    /* not JSON */
  }
  if (res.status === 401 && !NO_SESSION_PATHS.has(path)) {
    message = 'Your session has ended. Please log in again.'
  }
  return new ApiError(res.status, code, message, data)
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response
  try {
    res = await fetch(API_BASE + path, {
      method,
      credentials: 'same-origin',
      headers: body instanceof FormData ? undefined : body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: body instanceof FormData ? body : body !== undefined ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new ApiError(0, 'network', "Can't reach the server. Check your connection and try again.")
  }
  if (!res.ok) {
    const err = await toApiError(res, path)
    if (res.status === 401 && !NO_SESSION_PATHS.has(path)) sessionListeners.forEach((l) => l())
    throw err
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

async function stream(path: string, body: unknown, onEvent: (e: ChatEvent) => void, signal?: AbortSignal) {
  let res: Response
  try {
    res = await fetch(API_BASE + path, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(body),
      signal,
    })
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ApiError(0, 'network', "Can't reach the server. Check your connection and try again.")
  }
  if (!res.ok) {
    const err = await toApiError(res, path)
    if (res.status === 401) sessionListeners.forEach((l) => l())
    throw err
  }
  if (!res.headers.get('content-type')?.includes('text/event-stream')) return
  await readEventStream(res, onEvent)
}

function qs(params: Record<string, string | undefined>) {
  const s = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v) s.set(k, v)
  const str = s.toString()
  return str ? `?${str}` : ''
}

export const api = {
  // Session
  login: (email: string, password: string) => request<Teacher>('POST', '/auth/login', { email, password }),
  logout: () => request<void>('POST', '/auth/logout'),
  me: () => request<Teacher>('GET', '/me'),
  changePassword: (currentPassword: string, newPassword: string) =>
    request<void>('POST', '/auth/password', { currentPassword, newPassword }),

  // Chat
  conversations: () => request<ConversationSummary[]>('GET', '/conversations'),
  createConversation: () => request<ConversationSummary>('POST', '/conversations'),
  conversation: (id: string) => request<Conversation>('GET', `/conversations/${id}`),
  sendMessage: (id: string, text: string, onEvent: (e: ChatEvent) => void, signal?: AbortSignal) =>
    stream(`/conversations/${id}/messages`, { text }, onEvent, signal),

  // Match decisions. From chat (with conversationId) the response is an SSE stream.
  matchDecision: (
    body: { newQuestionId: string; candidateQuestionId: string; decision: 'same' | 'different'; conversationId?: string },
    onEvent?: (e: ChatEvent) => void,
  ) =>
    onEvent ? stream('/match-decisions', body, onEvent) : request<void>('POST', '/match-decisions', body),

  // Bank
  questions: (f: QuestionFilters) =>
    request<Question[]>(
      'GET',
      `/questions${qs({
        q: f.q,
        status: f.status,
        chapter: f.chapter,
        topic: f.topic,
        style: f.style,
        no_chapter: f.noChapter ? 'true' : undefined,
        limit: f.limit?.toString(),
        offset: f.offset ? String(f.offset) : undefined,
      })}`,
    ),
  question: (id: string) => request<Question>('GET', `/questions/${id}`),
  deleteQuestion: (id: string) => request<void>('DELETE', `/questions/${id}`),
  updateTags: (id: string, tags: { chapter?: string; topics: string[] }) =>
    request<Question>('PATCH', `/questions/${id}`, tags),
  tags: () => request<{ chapters: string[]; topics: string[] }>('GET', '/tags'),
  chapters: () => request<ChapterSummary[]>('GET', '/chapters'),

  // Answers
  writeAnswer: (questionId: string, style: AnswerStyle, body: string, approve: boolean, customStyleName?: string) =>
    request<Answer>('POST', `/questions/${questionId}/answers`, { style, customStyleName, body, approve }),
  draftAnswer: (questionId: string, style: AnswerStyle, customStyleName?: string) =>
    request<Answer>('POST', `/questions/${questionId}/answers`, { style, customStyleName, draft: true }),
  saveAnswer: (id: string, body: string, approve: boolean) => request<Answer>('PUT', `/answers/${id}`, { body, approve }),
  approve: (id: string) => request<Answer>('POST', `/answers/${id}/approve`),
  unapprove: (id: string) => request<Answer>('POST', `/answers/${id}/unapprove`),
  revoke: (id: string) => request<Answer>('POST', `/answers/${id}/revoke`),
  deleteAnswer: (id: string) => request<void>('DELETE', `/answers/${id}`),
  /** Oldest first: the last one is the current version. */
  versions: (id: string) => request<AnswerVersion[]>('GET', `/answers/${id}/versions`),

  // Review
  review: () => request<ReviewData>('GET', '/review'),
  acceptImportResult: (id: string, edits: { questionMd: string; answerMd: string | null }) =>
    request<{ question: Question }>('POST', `/import-results/${id}/accept`, edits),
  discardImportResult: (id: string) => request<void>('POST', `/import-results/${id}/discard`),

  // Import
  /** Multipart: `files` and `ownCheckedWork` repeated in the same order, one flag per file. */
  startImports: (files: { file: File; ownCheckedWork: boolean }[]) => {
    const fd = new FormData()
    for (const f of files) {
      fd.append('files', f.file)
      fd.append('ownCheckedWork', String(f.ownCheckedWork))
    }
    return request<{ imports: ImportStatus[] }>('POST', '/imports', fd)
  },
  importStatus: (id: string) => request<ImportStatus>('GET', `/imports/${id}`),

  // Papers
  papers: () => request<PaperListItem[]>('GET', '/papers'),
  createPaper: (title: string) => request<Paper>('POST', '/papers', { title, items: [] }),
  paper: (id: string) => request<Paper>('GET', `/papers/${id}`),
  updatePaper: (id: string, data: { title: string; items: Pick<PaperItem, 'questionId' | 'answerStyle' | 'customStyleName'>[] }) =>
    request<Paper>('PUT', `/papers/${id}`, data),
  deletePaper: (id: string) => request<void>('DELETE', `/papers/${id}`),
  exportCheck: (id: string) => request<{ unverified: PaperItem[] }>('GET', `/papers/${id}/export-check`),
  exportPaper: (id: string, acceptUnverified: boolean, format: ExportFormat = 'docx') =>
    request<{ questionPaperUrl: string; answerKeyUrl: string }>('POST', `/papers/${id}/export`, { acceptUnverified, format }),
  preview: (id: string) =>
    request<{ questionPaperHtml: string; answerKeyHtml: string }>('GET', `/papers/${id}/preview`),

  // Settings
  settings: () => request<Settings>('GET', '/settings'),
  saveSettings: (s: Settings) => request<Settings>('PUT', '/settings', s),

  uploadImage: (file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    return request<{ url: string }>('POST', '/uploads/images', fd)
  },
}
