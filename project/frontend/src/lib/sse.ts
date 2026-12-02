import type { ChatEvent } from './types'

/**
 * Reads a Server-Sent Events response from a POST (EventSource only does GET).
 * Each event is `event: <type>\ndata: <json>\n\n`; comment lines (`: heartbeat`) are ignored.
 * Lines may end in `\r\n`, `\r` or `\n` (the SSE spec allows all three; sse-starlette sends `\r\n`),
 * so they're turned into `\n` first. A `\r` at the end of a chunk waits for the next one, in case
 * the `\n` of a `\r\n` arrives there.
 */
export async function readEventStream(res: Response, onEvent: (e: ChatEvent) => void) {
  if (!res.body) return
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let carry = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    let text = carry + decoder.decode(value, { stream: true })
    carry = ''
    if (text.endsWith('\r')) {
      carry = '\r'
      text = text.slice(0, -1)
    }
    buffer += text.replace(/\r\n?/g, '\n')
    let idx: number
    while ((idx = buffer.indexOf('\n\n')) !== -1) {
      const raw = buffer.slice(0, idx)
      buffer = buffer.slice(idx + 2)
      const evt = parseEvent(raw)
      if (evt) onEvent(evt)
    }
  }
  // Whatever is left without a closing blank line (a lenient reader handles it anyway).
  const tail = parseEvent((buffer + decoder.decode() + carry).replace(/\r\n?/g, '\n'))
  if (tail) onEvent(tail)
}

function parseEvent(raw: string): ChatEvent | null {
  let type = 'message'
  const data: string[] = []
  for (const line of raw.split('\n')) {
    if (!line || line.startsWith(':')) continue
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    const value = colon === -1 ? '' : line.slice(colon + 1).replace(/^ /, '')
    if (field === 'event') type = value
    else if (field === 'data') data.push(value)
  }
  if (!data.length && type === 'message') return null
  let payload: Record<string, unknown> = {}
  try {
    payload = data.length ? JSON.parse(data.join('\n')) : {}
  } catch {
    return null
  }
  // The event name wins over any `type` key inside the data.
  return { ...payload, type } as ChatEvent
}

export function encodeEvent(e: ChatEvent) {
  const { type, ...data } = e
  return `event: ${type}\ndata: ${JSON.stringify(data)}\n\n`
}
