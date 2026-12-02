import type {
  Answer,
  AnswerStyle,
  AnswerVersion,
  ChatEvent,
  Conversation,
  ConversationSummary,
  ImportJob,
  Paper,
  PaperDetail,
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

async function toApiError(res: Response): Promise<ApiError> {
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
  if (res.status === 401) {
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
    const err = await toApiError(res)
    if (res.status === 401 && path !== '/auth/login' && path !== '/me') sessionListeners.forEach((l) => l())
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
    const err = await toApiError(res)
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
    request<void>('POST', '/me/password', { currentPassword, newPassword }),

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
      `/questions${qs({ q: f.q, status: f.status, chapter: f.chapter, topic: f.topic, style: f.style })}`,
    ),
  question: (id: string) => request<Question>('GET', `/questions/${id}`),
  deleteQuestion: (id: string) => request<void>('DELETE', `/questions/${id}`),
  updateTags: (id: string, tags: { chapter?: string; topics: string[] }) =>
    request<Question>('PATCH', `/questions/${id}`, tags),
  tags: () => request<{ chapters: string[]; topics: string[] }>('GET', '/tags'),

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
  versions: (id: string) => request<AnswerVersion[]>('GET', `/answers/${id}/versions`),
  answer: (id: string) => request<Answer>('GET', `/answers/${id}`),

  // Review
  review: () => request<ReviewData>('GET', '/review'),
  acceptImportResult: (id: string, edits: { questionMd: string; answerMd: string | null }) =>
    request<void>('POST', `/import-results/${id}/accept`, edits),
  discardImportResult: (id: string) => request<void>('POST', `/import-results/${id}/discard`),

  // Import
  startImport: (file: File, ownCheckedWork: boolean) => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('ownCheckedWork', String(ownCheckedWork))
    return request<ImportJob>('POST', '/imports', fd)
  },
  importJob: (id: string) => request<ImportJob>('GET', `/imports/${id}`),

  // Papers
  papers: () => request<PaperListItem[]>('GET', '/papers'),
  createPaper: (title: string) => request<Paper>('POST', '/papers', { title, items: [] }),
  paper: (id: string) => request<PaperDetail>('GET', `/papers/${id}`),
  updatePaper: (id: string, data: { title: string; items: PaperItem[] }) => request<Paper>('PUT', `/papers/${id}`, data),
  deletePaper: (id: string) => request<void>('DELETE', `/papers/${id}`),
  exportCheck: (id: string) => request<{ unverified: PaperItem[] }>('GET', `/papers/${id}/export-check`),
  exportPaper: (id: string, acceptUnverified: boolean) =>
    request<{ questionPaperUrl: string; answerKeyUrl: string }>('POST', `/papers/${id}/export`, { acceptUnverified }),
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
