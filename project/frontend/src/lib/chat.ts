import type { Answer, ChatEvent, Paper, PaperSummary, Question, StoredMessage } from './types'

// The chat as the page shows it: Teacher messages and assistant replies built from stream events.
// Live streams and replayed history both go through `applyEvent`, so they look the same.

export type MatchBlock = {
  type: 'match'
  newQuestionId: string
  newQuestionBody?: string
  candidate: Question
  /** `expired`: the chat moved on before the Teacher chose (409 `match_out_of_date`). */
  decided?: 'same' | 'different' | 'expired'
}
export type Block =
  | { type: 'answer'; answer: Answer; references?: string[]; highlight?: number }
  | MatchBlock
  | { type: 'paper'; paper: Paper; summary: PaperSummary }

export interface SavedQuestion {
  questionId: string
  undone?: boolean
}

export interface TeacherItem {
  kind: 'teacher'
  id: string
  text: string
}
export interface AssistantItem {
  kind: 'assistant'
  id: string
  text: string
  blocks: Block[]
  /** Every Question this reply saved to the bank ("Saved to your bank · Undo"). */
  saved: SavedQuestion[]
  status?: string
  streaming: boolean
  error?: string
  /** The message to send again when the request never reached the agent. */
  retryText?: string
  /** The stream broke mid-reply; the backend finishes the turn, so reloading shows the rest. */
  reload?: boolean
  /** Something other than text came since the last text: the next text starts a new paragraph. */
  textBreak?: boolean
}
export type Item = TeacherItem | AssistantItem

export const lid = () => `local-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`

export function assistantItem(id: string, init: Partial<AssistantItem> = {}): AssistantItem {
  return { kind: 'assistant', id, text: '', blocks: [], saved: [], streaming: false, ...init }
}

const mapBlocks = (items: Item[], fn: (b: Block) => Block | null): Item[] =>
  items.map((it) =>
    it.kind !== 'assistant'
      ? it
      : { ...it, blocks: it.blocks.map(fn).filter((b): b is Block => b !== null) },
  )

const hasAnswer = (items: Item[], answerId: string) =>
  items.some((it) => it.kind === 'assistant' && it.blocks.some((b) => b.type === 'answer' && b.answer.id === answerId))

/** Applies one SSE event to the chat. Shared by live streams and replayed history. */
export function applyEvent(items: Item[], targetId: string, e: ChatEvent): Item[] {
  // An Answer that's already on screen is updated in place, wherever it is (PLAN §5.1).
  if (e.type === 'answer' && hasAnswer(items, e.answer.id)) {
    return mapBlocks(items, (b) =>
      b.type === 'answer' && b.answer.id === e.answer.id ? { ...b, answer: e.answer, references: e.references ?? b.references } : b,
    )
  }
  if (e.type === 'approval_requested') {
    return mapBlocks(items, (b) => (b.type === 'answer' && b.answer.id === e.answerId ? { ...b, highlight: Date.now() } : b))
  }
  return items.map((it) => {
    if (it.id !== targetId || it.kind !== 'assistant') return it
    const brk = { textBreak: it.text !== '' }
    switch (e.type) {
      case 'status':
        return { ...it, ...brk, status: e.text }
      case 'text_delta': {
        // Text from the next model call (after a tool or a search) is a new paragraph, not a run-on.
        const sep = it.textBreak && it.text && !it.text.endsWith('\n') ? '\n\n' : ''
        return { ...it, text: it.text + sep + e.text, textBreak: false }
      }
      case 'question_saved':
        return it.saved.some((s) => s.questionId === e.questionId)
          ? it
          : { ...it, ...brk, saved: [...it.saved, { questionId: e.questionId }] }
      case 'answer':
        return { ...it, ...brk, blocks: [...it.blocks, { type: 'answer', answer: e.answer, references: e.references }] }
      case 'match_candidate':
        return {
          ...it,
          ...brk,
          blocks: [
            ...it.blocks,
            { type: 'match', newQuestionId: e.newQuestionId, newQuestionBody: e.newQuestionBody, candidate: e.candidate },
          ],
        }
      case 'paper_created':
        return { ...it, ...brk, blocks: [...it.blocks, { type: 'paper', paper: e.paper, summary: e.summary }] }
      case 'error':
        return { ...it, error: e.message, streaming: false, status: undefined }
      case 'done':
        return { ...it, streaming: false, status: undefined }
      default:
        return it
    }
  })
}

/**
 * Stored history to chat items. The backend sends `role: "user"` for the Teacher (the mocks say
 * `teacher`), and one assistant row per model call, so the rows of one turn are joined into one
 * reply. Old `approval_requested` events aren't replayed: they would jump to an old card.
 */
export function fromStored(messages: StoredMessage[]): Item[] {
  let items: Item[] = []
  for (const m of messages) {
    if (m.role !== 'assistant') {
      items.push({ kind: 'teacher', id: m.id, text: m.text })
      continue
    }
    const last = items[items.length - 1]
    let target: AssistantItem
    if (last?.kind === 'assistant') {
      target = { ...last, text: [last.text, m.text].filter(Boolean).join('\n\n'), textBreak: false }
      items = [...items.slice(0, -1), target]
    } else {
      target = assistantItem(m.id, { text: m.text })
      items.push(target)
    }
    for (const e of m.events ?? []) {
      if (e.type === 'approval_requested' || e.type === 'text_delta') continue
      items = applyEvent(items, target.id, e)
    }
  }
  return items.map((it) => (it.kind === 'assistant' ? { ...it, textBreak: undefined, status: undefined } : it))
}

export function updateItem(items: Item[], id: string, fn: (it: AssistantItem) => AssistantItem): Item[] {
  return items.map((it) => (it.id === id && it.kind === 'assistant' ? fn(it) : it))
}

export function replaceAnswer(items: Item[], a: Answer): Item[] {
  return mapBlocks(items, (b) => (b.type === 'answer' && b.answer.id === a.id ? { ...b, answer: a } : b))
}

export function removeAnswer(items: Item[], answerId: string): Item[] {
  return mapBlocks(items, (b) => (b.type === 'answer' && b.answer.id === answerId ? null : b))
}

/** The Question a MatchPrompt is about: the event's text, or else the Teacher's message before it. */
export function matchQuestionText(items: Item[], itemId: string, block: MatchBlock): string {
  if (block.newQuestionBody) return block.newQuestionBody
  const at = items.findIndex((it) => it.id === itemId)
  for (let k = at - 1; k >= 0; k--) {
    const it = items[k]
    if (it.kind === 'teacher') return it.text
  }
  return ''
}
