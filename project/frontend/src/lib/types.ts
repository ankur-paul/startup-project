// API types. Section 8 of PLAN.md is the source, and the backend's copy is
// backend/app/api/schemas.py. An optional field comes back as null when it has no value.

export type VerificationStatus = 'verified' | 'unverified' | 'used_unreviewed'
export type DisplayStatus = VerificationStatus | 'none'
export type SourceKind = 'teacher' | 'import' | 'ai' | 'web'
export type AnswerStyle = 'short' | 'detailed' | 'step_by_step' | 'with_mechanism' | 'custom'

export interface WebSource {
  title: string
  url: string
}

export interface Answer {
  id: string
  questionId: string
  style: AnswerStyle
  customStyleName?: string
  body: string
  status: VerificationStatus
  source: SourceKind
  webSources?: WebSource[]
  derivedFromAnswerId?: string
  version: number
  updatedAt: string
}

export interface Question {
  id: string
  body: string
  chapter?: string
  topics: string[]
  answers: Answer[]
  similarQuestionIds: string[]
  usedInPaperIds: string[]
  createdAt: string
}

export interface PaperItem {
  questionId: string
  answerStyle: AnswerStyle
  customStyleName?: string
  answerId?: string
}

export interface Paper {
  id: string
  title: string
  items: PaperItem[]
  updatedAt: string
}

/** GET /papers. `unverifiedCount` includes Used Unreviewed; `missingCount` is items with no Answer in their style. */
export interface PaperListItem {
  id: string
  title: string
  questionCount: number
  verifiedCount: number
  unverifiedCount: number
  missingCount: number
  updatedAt: string
}

/** GET /answers/:id/versions returns these oldest first. */
export interface AnswerVersion {
  id: string
  version: number
  body: string
  status: VerificationStatus // the status this version last had
  author: 'teacher' | 'ai' | 'import'
  webSources: WebSource[]
  createdAt: string
}

export interface Teacher {
  id: string
  name: string
  email: string
}

export interface Settings {
  preferredSites: string[]
}

export interface ConversationSummary {
  id: string
  /** The backend sends null until the first message. */
  title: string | null
  updatedAt: string
  /** What the backend sends instead of updatedAt (PLAN §8). */
  createdAt?: string
}

/** frontend addition: a stored turn, replayed through the same renderer as live SSE events. */
export interface StoredMessage {
  id: string
  role: 'teacher' | 'user' | 'assistant' // the backend says `user` for the Teacher
  text: string
  events?: ChatEvent[]
}

export interface Conversation extends ConversationSummary {
  messages: StoredMessage[]
}

export interface PaperSummary {
  questions: number
  verified: number
  unverified: number
  missing?: number
}

export type ChatEvent =
  | { type: 'status'; text: string }
  | { type: 'text_delta'; text: string }
  | { type: 'match_candidate'; newQuestionId: string; candidate: Question; newQuestionBody?: string }
  | { type: 'answer'; answer: Answer; references?: string[] }
  | { type: 'question_saved'; questionId: string }
  | { type: 'paper_created'; paper: Paper; summary: PaperSummary }
  | { type: 'approval_requested'; answerId: string }
  | { type: 'done' }
  | { type: 'error'; message: string }

export interface AnswerToCheck {
  question: Pick<Question, 'id' | 'body' | 'chapter'>
  answer: Answer
}

export interface PossibleDuplicate {
  id: string
  newQuestion: Question
  candidate: Question
}

export interface ImportResult {
  id: string
  importId: string
  filename: string
  questionMd: string
  answerMd?: string | null
  styleGuess: AnswerStyle
  ownCheckedWork: boolean // the tick the Teacher gave the file at Import
  createdAt: string
}

export interface ReviewData {
  answersToCheck: AnswerToCheck[]
  possibleDuplicates: PossibleDuplicate[]
  importResults: ImportResult[]
}

export interface ImportSummary {
  questionsAdded: number
  possibleDuplicates: number
  needsReview: number
  unreadable: number
}

/** POST /imports → { imports: ImportStatus[] }; GET /imports/:id → ImportStatus. */
export interface ImportStatus {
  id: string
  filename: string
  ownCheckedWork: boolean
  state: 'queued' | 'running' | 'done' | 'failed'
  format?: 'own' | 'other' | null
  summary?: ImportSummary | null
  error?: string | null // why the file couldn't be read, in plain words
}

export interface QuestionFilters {
  q?: string
  status?: DisplayStatus
  chapter?: string
  topic?: string
  style?: AnswerStyle
  /** Only Questions with no chapter (A42). Not with `chapter`. */
  noChapter?: boolean
  /** Page size, 1–100 (A38). Without it, every match. Ignored when `q` is set. */
  limit?: number
  offset?: number
}

/** GET /chapters: one Bank chapter section, sorted ignoring case, `null` ("No chapter") last (A39). */
export interface ChapterSummary {
  chapter: string | null
  questionCount: number
  /** Questions whose Bank row status (A36) isn't Verified. */
  toCheckCount: number
}

/** What `POST /papers/:id/export` writes: Word files, or the same files as PDFs. */
export type ExportFormat = 'docx' | 'pdf'
