// API types. Section 8 of PLAN.md is the source; additions the frontend needed
// are marked "frontend addition" and listed in README.md so the backend can
// agree or push back.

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
  customStyleName?: string // frontend addition: needed to pick a Custom style
  answerId?: string
}

export interface Paper {
  id: string
  title: string
  items: PaperItem[]
  updatedAt: string
}

/** frontend addition: GET /papers/:id also returns the Questions it uses, to avoid N requests. */
export interface PaperDetail extends Paper {
  questions: Question[]
}

/** frontend addition: GET /papers rows carry counts so the list can show "12 ✓ · 3 !". */
export interface PaperListItem extends Paper {
  counts: { verified: number; unverified: number; usedUnreviewed: number; missing: number }
}

export interface AnswerVersion {
  version: number
  body: string
  status: VerificationStatus
  author: 'teacher' | 'ai' | 'import'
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
  origin: 'chat' | 'import'
  newQuestion: Question
  candidate: Question
}

export interface ImportResult {
  id: string
  importId: string
  filename: string
  questionMd: string
  answerMd: string | null
  styleGuess: AnswerStyle
  ownCheckedWork: boolean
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
}

export interface ImportJob {
  id: string
  filename: string
  ownCheckedWork: boolean
  state: 'queued' | 'reading' | 'done' | 'failed'
  progress: number // 0–100, frontend addition
  summary?: ImportSummary
  error?: string
}

export interface QuestionFilters {
  q?: string
  status?: DisplayStatus
  chapter?: string
  topic?: string
  style?: AnswerStyle
}
