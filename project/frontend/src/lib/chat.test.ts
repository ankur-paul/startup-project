import { describe, expect, it } from 'vitest'
import { applyEvent, assistantItem, fromStored, matchQuestionText, removeAnswer, type AssistantItem, type Item } from './chat'
import type { Answer, ChatEvent, Paper, Question, StoredMessage } from './types'

const answer = (id: string, over: Partial<Answer> = {}): Answer => ({
  id,
  questionId: `q-${id}`,
  style: 'short',
  body: 'Because \\ce{C=O} is polar.',
  status: 'unverified',
  source: 'ai',
  version: 1,
  updatedAt: '2026-12-01T10:00:00Z',
  ...over,
})
const question = (id: string): Question => ({
  id,
  body: 'Why are aldehydes reactive?',
  topics: [],
  answers: [answer('a-old', { status: 'verified' })],
  similarQuestionIds: [],
  usedInPaperIds: [],
  createdAt: '2026-11-01T10:00:00Z',
})
const paper: Paper = { id: 'p1', title: 'Aldehydes test', items: [], updatedAt: '2026-12-01T10:00:00Z' }

const run = (events: ChatEvent[], items: Item[] = [assistantItem('a', { streaming: true })], target = 'a') =>
  events.reduce((xs, e) => applyEvent(xs, target, e), items)
const only = (items: Item[]) => items[items.length - 1] as AssistantItem

describe('applyEvent', () => {
  it('builds a reply from text, status, answer, saved line and done', () => {
    const it = only(
      run([
        { type: 'status', text: 'Searching your bank…' },
        { type: 'text_delta', text: "Here's a " },
        { type: 'text_delta', text: '**draft**.' },
        { type: 'question_saved', questionId: 'q1' },
        { type: 'answer', answer: answer('a1'), references: ['q9'] },
        { type: 'done' },
      ]),
    )
    expect(it.text).toBe("Here's a **draft**.")
    expect(it.saved).toEqual([{ questionId: 'q1' }])
    expect(it.blocks).toEqual([{ type: 'answer', answer: answer('a1'), references: ['q9'] }])
    expect(it.streaming).toBe(false)
    expect(it.status).toBeUndefined()
  })

  it('starts a new paragraph for text after a tool call, not a run-on sentence', () => {
    const it = only(
      run([
        { type: 'text_delta', text: "I'll check your bank." },
        { type: 'status', text: 'Searching your bank…' },
        { type: 'text_delta', text: 'Found it.' },
        { type: 'text_delta', text: ' Here it is.' },
      ]),
    )
    expect(it.text).toBe("I'll check your bank.\n\nFound it. Here it is.")
  })

  it('updates an Answer already on screen in place, even in an earlier reply', () => {
    let items: Item[] = [assistantItem('a', { blocks: [{ type: 'answer', answer: answer('a1'), references: ['q9'] }] })]
    items.push(assistantItem('b', { streaming: true }))
    items = run([{ type: 'answer', answer: answer('a1', { body: 'Shorter.', version: 2 }) }], items, 'b')
    expect((items[0] as AssistantItem).blocks).toEqual([
      { type: 'answer', answer: answer('a1', { body: 'Shorter.', version: 2 }), references: ['q9'] },
    ])
    expect((items[1] as AssistantItem).blocks).toEqual([])
  })

  it('marks the Answer whose approval was asked for, and approves nothing', () => {
    const items = run([{ type: 'answer', answer: answer('a1') }, { type: 'approval_requested', answerId: 'a1' }])
    const b = only(items).blocks[0]
    expect(b.type === 'answer' && b.highlight).toBeTruthy()
    expect(b.type === 'answer' && b.answer.status).toBe('unverified')
  })

  it('adds match prompts and papers', () => {
    const it = only(
      run([
        { type: 'match_candidate', newQuestionId: 'nq', candidate: question('cq') },
        { type: 'paper_created', paper, summary: { questions: 6, verified: 4, unverified: 2 } },
      ]),
    )
    expect(it.blocks.map((b) => b.type)).toEqual(['match', 'paper'])
  })

  it('keeps every saved Question once', () => {
    const it = only(
      run([
        { type: 'question_saved', questionId: 'q1' },
        { type: 'question_saved', questionId: 'q2' },
        { type: 'question_saved', questionId: 'q1' },
      ]),
    )
    expect(it.saved).toEqual([{ questionId: 'q1' }, { questionId: 'q2' }])
  })

  it('shows an error and stops streaming', () => {
    const it = only(run([{ type: 'text_delta', text: 'Half' }, { type: 'error', message: 'The reply was cut off.' }]))
    expect(it).toMatchObject({ text: 'Half', error: 'The reply was cut off.', streaming: false })
  })

  it('leaves other items alone', () => {
    const teacher: Item = { kind: 'teacher', id: 't', text: 'Hi' }
    const items = run([{ type: 'text_delta', text: 'x' }], [teacher, assistantItem('a')])
    expect(items[0]).toBe(teacher)
  })
})

describe('fromStored', () => {
  it('reads the backend shape: role "user" is the Teacher, text only', () => {
    const items = fromStored([
      { id: 'm1', role: 'user', text: 'Why are aldehydes reactive?' },
      { id: 'm2', role: 'assistant', text: 'Because the carbonyl is **polar**.' },
    ])
    expect(items).toEqual([
      { kind: 'teacher', id: 'm1', text: 'Why are aldehydes reactive?' },
      assistantItem('m2', { text: 'Because the carbonyl is **polar**.' }),
    ])
  })

  it('reads the mock shape: role "teacher"', () => {
    expect(fromStored([{ id: 'm1', role: 'teacher', text: 'Hi' }])[0].kind).toBe('teacher')
  })

  it('joins the assistant rows of one turn (one per model call) into one reply', () => {
    const items = fromStored([
      { id: 'm1', role: 'user', text: 'Make a test' },
      { id: 'm2', role: 'assistant', text: "I'll search your bank." },
      { id: 'm3', role: 'assistant', text: 'Your Paper is ready.' },
      { id: 'm4', role: 'user', text: 'Thanks' },
      { id: 'm5', role: 'assistant', text: 'You are welcome.' },
    ])
    expect(items.map((i) => i.kind)).toEqual(['teacher', 'assistant', 'teacher', 'assistant'])
    expect((items[1] as AssistantItem).text).toBe("I'll search your bank.\n\nYour Paper is ready.")
  })

  it('replays stored events into the same blocks a live stream makes', () => {
    const events: ChatEvent[] = [
      { type: 'status', text: 'Searching…' },
      { type: 'question_saved', questionId: 'q1' },
      { type: 'answer', answer: answer('a1'), references: ['q9'] },
      { type: 'match_candidate', newQuestionId: 'nq', candidate: question('cq') },
      { type: 'paper_created', paper, summary: { questions: 6, verified: 4, unverified: 2 } },
      { type: 'error', message: 'The reply was cut off.' },
    ]
    const stored: StoredMessage[] = [
      { id: 'm1', role: 'teacher', text: 'Q' },
      { id: 'm2', role: 'assistant', text: 'Reply', events },
    ]
    const live = run(
      [{ type: 'text_delta', text: 'Reply' }, ...events, { type: 'done' }],
      [{ kind: 'teacher', id: 'm1', text: 'Q' }, assistantItem('m2', { streaming: true })],
      'm2',
    )
    const replayed = fromStored(stored)
    const strip = (xs: Item[]) => xs.map((x) => (x.kind === 'assistant' ? { ...x, textBreak: undefined } : x))
    expect(strip(replayed)).toEqual(strip(live))
  })

  it("doesn't replay old approval requests or text deltas (the text is already there)", () => {
    const items = fromStored([
      {
        id: 'm2',
        role: 'assistant',
        text: 'Done.',
        events: [
          { type: 'text_delta', text: 'Done.' },
          { type: 'answer', answer: answer('a1') },
          { type: 'approval_requested', answerId: 'a1' },
        ],
      },
    ])
    const it = only(items)
    expect(it.text).toBe('Done.')
    expect(it.blocks[0]).toEqual({ type: 'answer', answer: answer('a1'), references: undefined })
  })
})

describe('helpers', () => {
  it('removes a deleted Answer', () => {
    const items = removeAnswer([assistantItem('a', { blocks: [{ type: 'answer', answer: answer('a1') }] })], 'a1')
    expect(only(items).blocks).toEqual([])
  })

  it("uses the Teacher's message as the MatchPrompt's new question when the event has none", () => {
    const items = run(
      [{ type: 'match_candidate', newQuestionId: 'nq', candidate: question('cq') }],
      [{ kind: 'teacher', id: 't', text: 'Why are aldehydes reactive?' }, assistantItem('a')],
    )
    const block = only(items).blocks[0]
    if (block.type !== 'match') throw new Error('expected a match block')
    expect(matchQuestionText(items, 'a', block)).toBe('Why are aldehydes reactive?')
    expect(matchQuestionText(items, 'a', { ...block, newQuestionBody: 'Stored wording' })).toBe('Stored wording')
  })
})
