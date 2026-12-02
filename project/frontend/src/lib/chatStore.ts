import { useSyncExternalStore } from 'react'
import { api, ApiError } from './api'
import { applyEvent, removeAnswer, replaceAnswer, updateItem, type Item } from './chat'
import { invalidateBank, keys, queryClient } from './queries'
import type { ChatEvent } from './types'

/**
 * Chats live here, outside the page, for the whole browser session. Leaving the Chat page and
 * coming back shows the chat as it was, AnswerCards and all, and a reply that was still
 * streaming keeps streaming into it meanwhile (the request isn't tied to the page).
 * Keyed by conversation id; `NEW_CHAT` is the chat that has no conversation yet.
 */
export interface ChatState {
  items: Item[]
  busy: boolean
}

export const NEW_CHAT = ''
const EMPTY: ChatState = { items: [], busy: false }

let owner: string | null = null
const chats = new Map<string, ChatState>()
const listeners = new Set<() => void>()
const emit = () => listeners.forEach((l) => l())

export const getChat = (key: string) => chats.get(key)

export function setChat(key: string, state: ChatState) {
  chats.set(key, state)
  emit()
}

export function updateChat(key: string, fn: (s: ChatState) => ChatState) {
  chats.set(key, fn(chats.get(key) ?? EMPTY))
  emit()
}

export function updateItems(key: string, fn: (items: Item[]) => Item[]) {
  updateChat(key, (s) => ({ ...s, items: fn(s.items) }))
}

export function dropChat(key: string) {
  if (chats.delete(key)) emit()
}

/** The new chat just got its conversation: it carries on under that id. */
export function moveChat(from: string, to: string) {
  const s = chats.get(from)
  chats.delete(from)
  if (s) chats.set(to, s)
  emit()
}

/**
 * Forget every chat when a different Teacher is logged in. Called while rendering the page, so it
 * doesn't notify: the page reads the emptied store in that same render.
 */
export function setChatOwner(teacherId: string) {
  if (owner !== teacherId) {
    owner = teacherId
    chats.clear()
  }
}

const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => {
    listeners.delete(l)
  }
}

export function useChat(key: string): ChatState | undefined {
  return useSyncExternalStore(subscribe, () => chats.get(key))
}

export interface StreamResult {
  ok: boolean
  /** The request was refused or never sent (an `ApiError`), so the agent didn't run it. */
  rejected?: ApiError
}

/**
 * Streams one reply into `targetId` of chat `convId`. When it fails, what arrived so far is kept
 * (PLAN §9). A refused request can be sent again (`retryText`); a stream that broke mid-reply
 * can't, because the backend runs the turn to the end anyway: reloading shows the rest.
 */
export async function runStream(
  convId: string,
  start: (onEvent: (e: ChatEvent) => void) => Promise<void>,
  targetId: string,
  retryText?: string,
): Promise<StreamResult> {
  updateChat(convId, (s) => ({ ...s, busy: true }))
  const onEvent = (e: ChatEvent) => updateItems(convId, (xs) => applyEvent(xs, targetId, e))
  let result: StreamResult = { ok: true }
  try {
    await start(onEvent)
    onEvent({ type: 'done' })
  } catch (err) {
    const rejected = err instanceof ApiError ? err : undefined
    const canResend = !!rejected && (rejected.status === 0 || rejected.status >= 500)
    const message = rejected
      ? rejected.message
      : 'The reply was cut off. What arrived so far is kept, and the rest is still saved to this chat.'
    updateItems(convId, (xs) =>
      updateItem(xs, targetId, (it) => ({
        ...it,
        streaming: false,
        status: undefined,
        error: message,
        retryText: canResend ? retryText : undefined,
        reload: !rejected,
      })),
    )
    result = { ok: false, rejected }
  } finally {
    updateChat(convId, (s) => ({ ...s, busy: false }))
    queryClient.invalidateQueries({ queryKey: keys.conversations })
    invalidateBank()
  }
  return result
}

/**
 * Brings the AnswerCards of a kept chat up to date: the Teacher may have approved, edited or
 * deleted an Answer on another page since. One request per Question in the chat.
 */
export async function refreshAnswers(convId: string) {
  const s = chats.get(convId)
  if (!s || s.busy) return
  const byQuestion = new Map<string, Set<string>>()
  for (const it of s.items)
    if (it.kind === 'assistant')
      for (const b of it.blocks)
        if (b.type === 'answer') {
          const set = byQuestion.get(b.answer.questionId) ?? new Set()
          set.add(b.answer.id)
          byQuestion.set(b.answer.questionId, set)
        }
  await Promise.all(
    [...byQuestion].map(async ([questionId, answerIds]) => {
      try {
        const q = await api.question(questionId)
        updateItems(convId, (xs) => {
          let out = xs
          for (const aid of answerIds) {
            const a = q.answers.find((x) => x.id === aid)
            out = a ? replaceAnswer(out, a) : removeAnswer(out, aid)
          }
          return out
        })
      } catch (e) {
        if (e instanceof ApiError && e.status === 404)
          updateItems(convId, (xs) => [...answerIds].reduce((out, aid) => removeAnswer(out, aid), xs))
      }
    }),
  )
}

// The chat the Teacher was last in, so the Chat link and `/` go back to it. Per Teacher, in
// localStorage (it may be blocked or full: then Chat just opens a new chat).
const lastKey = (teacherId: string) => `chem-copilot:last-chat:${teacherId}`

export function getLastChat(teacherId: string): string | null {
  try {
    return localStorage.getItem(lastKey(teacherId))
  } catch {
    return null
  }
}

export function setLastChat(teacherId: string, convId: string | null) {
  try {
    if (convId) localStorage.setItem(lastKey(teacherId), convId)
    else localStorage.removeItem(lastKey(teacherId))
  } catch {
    /* storage blocked: nothing to remember */
  }
}
