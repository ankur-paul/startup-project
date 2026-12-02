import { describe, expect, it } from 'vitest'
import { readEventStream } from './sse'
import type { ChatEvent } from './types'

/** A streamed Response that sends `chunks` one read at a time. Strings or raw bytes. */
function streamOf(chunks: (string | Uint8Array)[]) {
  const enc = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      for (const ch of chunks) c.enqueue(typeof ch === 'string' ? enc.encode(ch) : ch)
      c.close()
    },
  })
  return new Response(body, { headers: { 'Content-Type': 'text/event-stream' } })
}

async function read(chunks: (string | Uint8Array)[]) {
  const out: ChatEvent[] = []
  await readEventStream(streamOf(chunks), (e) => out.push(e))
  return out
}

const delta = (text: string): ChatEvent => ({ type: 'text_delta', text })

describe('readEventStream', () => {
  it('reads LF events', async () => {
    expect(await read(['event: text_delta\ndata: {"text":"Hi"}\n\nevent: done\ndata: {}\n\n'])).toEqual([
      delta('Hi'),
      { type: 'done' },
    ])
  })

  it('reads CRLF events, as sse-starlette sends them', async () => {
    expect(
      await read(['event: text_delta\r\ndata: {"text":"**bold**"}\r\n\r\nevent: done\r\ndata: {}\r\n\r\n']),
    ).toEqual([delta('**bold**'), { type: 'done' }])
  })

  it('reads lone CR line ends', async () => {
    expect(await read(['event: text_delta\rdata: {"text":"a"}\r\r'])).toEqual([delta('a')])
  })

  it('joins events split across chunks, anywhere', async () => {
    const whole = 'event: text_delta\r\ndata: {"text":"one"}\r\n\r\nevent: text_delta\r\ndata: {"text":"two"}\r\n\r\n'
    for (let cut = 1; cut < whole.length; cut++) {
      expect(await read([whole.slice(0, cut), whole.slice(cut)])).toEqual([delta('one'), delta('two')])
    }
  })

  it('keeps a \\r at the end of a chunk until it sees the next one', async () => {
    expect(
      await read(['event: text_delta\r', '\ndata: {"text":"x"}\r', '\n\r', '\nevent: done\r\ndata: {}\r\n\r\n']),
    ).toEqual([delta('x'), { type: 'done' }])
  })

  it('reads one byte at a time, including a multi-byte character split in half', async () => {
    const bytes = new TextEncoder().encode('event: text_delta\r\ndata: {"text":"→ \\u2192 é"}\r\n\r\n')
    const chunks = [...bytes].map((b) => new Uint8Array([b]))
    expect(await read(chunks)).toEqual([delta('→ → é')])
  })

  it('skips heartbeat comments, alone or inside an event', async () => {
    expect(
      await read([
        ': ping - 2026-12-02 10:00:00\r\n\r\n',
        'event: status\r\n: ping\r\ndata: {"text":"Searching the web…"}\r\n\r\n',
      ]),
    ).toEqual([{ type: 'status', text: 'Searching the web…' }])
  })

  it('joins multi-line data with \\n', async () => {
    expect(await read(['event: text_delta\ndata: {"text":\ndata: "two lines"}\n\n'])).toEqual([delta('two lines')])
  })

  it('takes "data:" with or without the space', async () => {
    expect(await read(['event: text_delta\ndata:{"text":" lead"}\n\n'])).toEqual([delta(' lead')])
  })

  it('reads a last event that has no closing blank line', async () => {
    expect(await read(['event: text_delta\r\ndata: {"text":"a"}\r\n\r\nevent: done\r\ndata: {}\r'])).toEqual([
      delta('a'),
      { type: 'done' },
    ])
  })

  it('drops an event whose data is not JSON and carries on', async () => {
    expect(await read(['event: text_delta\ndata: {oops\n\nevent: done\ndata: {}\n\n'])).toEqual([{ type: 'done' }])
  })

  it('keeps the event name over a type key in the data', async () => {
    expect(await read(['event: text_delta\ndata: {"type":"done","text":"a"}\n\n'])).toEqual([delta('a')])
  })
})
