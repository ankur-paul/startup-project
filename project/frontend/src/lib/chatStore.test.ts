import { describe, expect, it } from 'vitest'
import { ApiError } from './api'
import { assistantItem, type AssistantItem } from './chat'
import { getChat, runStream, setChat } from './chatStore'

const reply = (convId: string) => getChat(convId)!.items[0] as AssistantItem

describe('runStream', () => {
  it('streams into the chat and clears busy at the end', async () => {
    setChat('c1', { items: [assistantItem('a', { streaming: true })], busy: false })
    const res = await runStream(
      'c1',
      async (onEvent) => {
        expect(getChat('c1')!.busy).toBe(true)
        onEvent({ type: 'text_delta', text: 'Hi' })
      },
      'a',
      'question',
    )
    expect(res).toEqual({ ok: true })
    expect(getChat('c1')!.busy).toBe(false)
    expect(reply('c1')).toMatchObject({ text: 'Hi', streaming: false })
  })

  it('offers Retry when the request never reached the agent', async () => {
    setChat('c2', { items: [assistantItem('a', { streaming: true })], busy: false })
    const res = await runStream(
      'c2',
      async () => {
        throw new ApiError(0, 'network', "Can't reach the server.")
      },
      'a',
      'question',
    )
    expect(res.rejected?.status).toBe(0)
    expect(reply('c2')).toMatchObject({ error: "Can't reach the server.", retryText: 'question', reload: false })
  })

  it("doesn't offer Retry for a refusal like 409, which would only fail again", async () => {
    setChat('c3', { items: [assistantItem('a', { streaming: true })], busy: false })
    await runStream(
      'c3',
      async () => {
        throw new ApiError(409, 'conversation_too_long', 'This chat is long.')
      },
      'a',
      'question',
    )
    expect(reply('c3').retryText).toBeUndefined()
  })

  it('keeps what arrived and offers Reload, not a second send, when the stream breaks', async () => {
    setChat('c4', { items: [assistantItem('a', { streaming: true })], busy: false })
    const res = await runStream(
      'c4',
      async (onEvent) => {
        onEvent({ type: 'text_delta', text: 'Half a rep' })
        throw new TypeError('network error')
      },
      'a',
      'question',
    )
    expect(res).toEqual({ ok: false, rejected: undefined })
    expect(reply('c4')).toMatchObject({ text: 'Half a rep', streaming: false, reload: true, retryText: undefined })
    expect(getChat('c4')!.busy).toBe(false)
  })
})
