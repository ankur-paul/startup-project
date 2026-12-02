import type { ChatEvent } from './types'

/**
 * Reads a Server-Sent Events response from a POST (EventSource only does GET).
 * Each event is `event: <type>\ndata: <json>\n\n`; comment lines (`: heartbeat`) are ignored.
 */
export async function readEventStream(res: Response, onEvent: (e: ChatEvent) => void) {
  if (!res.body) return
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let idx: number
    while ((idx = buffer.indexOf('\n\n')) !== -1) {
      const raw = buffer.slice(0, idx)
      buffer = buffer.slice(idx + 2)
      const evt = parseEvent(raw)
      if (evt) onEvent(evt)
    }
  }
  const tail = parseEvent(buffer)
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
  return { type, ...payload } as ChatEvent
}

export function encodeEvent(e: ChatEvent) {
  const { type, ...data } = e
  return `event: ${type}\ndata: ${JSON.stringify(data)}\n\n`
}
