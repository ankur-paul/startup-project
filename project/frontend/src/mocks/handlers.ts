// MSW handlers implementing PLAN §8 against the in-memory mock db.
import { delay, http, HttpResponse, type HttpResponseResolver, type PathParams } from 'msw'
import type { AnswerStyle, ChapterSummary, ChatEvent, DisplayStatus, PaperListItem, Question, Settings } from '@/lib/types'
import { encodeEvent } from '@/lib/sse'
import { afterMatchDecision, agentTurn } from './agent'
import {
  createAnswer,
  createQuestion,
  db,
  findAnswerFor,
  getAnswer,
  getQuestion,
  guessChapter,
  hydrate,
  livePaper,
  liveQuestions,
  newId,
  now,
  paperCounts,
  pushVersion,
  save,
  searchQuestions,
  setStatus,
} from './db'
import { renderPaper, wordFile } from './render'

const A = (p: string) => `/api${p}`
const UNDO_WINDOW_MS = 5 * 60 * 1000

const err = (status: number, code: string, message: string, extra?: object) =>
  HttpResponse.json({ error: { code, message }, ...extra }, { status })

const wait = () => delay(180 + Math.random() * 220)

function authed() {
  return db.session
}

/** Wraps a handler so it returns 401 without a session, like the real backend. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function guard(fn: HttpResponseResolver<PathParams, any>): HttpResponseResolver<PathParams, any> {
  return (info) => {
    if (!authed()) return err(401, 'not_logged_in', 'Please log in.')
    return fn(info)
  }
}

function sse(gen: AsyncGenerator<ChatEvent>, onEvent: (e: ChatEvent) => void, onEnd: (failed: boolean) => void) {
  const enc = new TextEncoder()
  const body = new ReadableStream({
    async start(controller) {
      let failed = false
      try {
        for await (const e of gen) {
          onEvent(e)
          controller.enqueue(enc.encode(encodeEvent(e)))
        }
        controller.enqueue(enc.encode(encodeEvent({ type: 'done' })))
        controller.close()
      } catch {
        failed = true
        controller.error(new Error('stream broke'))
      } finally {
        onEnd(failed)
      }
    },
  })
  return new HttpResponse(body, { headers: { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache' } })
}

/** Records the assistant's events in the stored conversation, collapsing text deltas. */
function recorder(conv: (typeof db.conversations)[number]) {
  const msg = { id: newId('m'), role: 'assistant' as const, text: '', events: [] as ChatEvent[] }
  return {
    onEvent(e: ChatEvent) {
      if (e.type === 'text_delta') msg.text += e.text
      else if (e.type !== 'status' && e.type !== 'done') msg.events.push(e)
    },
    onEnd() {
      if (msg.text || msg.events.length) conv.messages.push(msg)
      conv.updatedAt = now()
      save()
    },
  }
}

/** Replay stored answer events with the Answer's current state (status may have changed since). */
function freshEvents(events: ChatEvent[] = []): ChatEvent[] {
  return events.flatMap((e): ChatEvent[] => {
    if (e.type === 'answer') {
      const a = getAnswer(e.answer.id)
      return a ? [{ ...e, answer: { ...a } }] : []
    }
    if (e.type === 'match_candidate') {
      const c = getQuestion(e.candidate.id)
      const dup = db.duplicates.find((d) => d.newQuestionId === e.newQuestionId && d.candidateId === e.candidate.id)
      return c && dup?.state === 'pending' ? [{ ...e, candidate: hydrate(c) }] : []
    }
    if (e.type === 'paper_created') {
      const p = db.papers.find((x) => x.id === e.paper.id)
      if (!p) return []
      const c = paperCounts(p)
      return [{ ...e, paper: p, summary: { questions: p.items.length, verified: c.verified, unverified: p.items.length - c.verified } }]
    }
    if (e.type === 'question_saved') return getQuestion(e.questionId) ? [e] : []
    return [e]
  })
}

function reviewData() {
  const answersToCheck = liveQuestions()
    .flatMap((q) =>
      q.answers
        .filter((a) => a.status !== 'verified')
        .map((a) => ({ question: { id: q.id, body: q.body, chapter: q.chapter }, answer: { ...a } })),
    )
    .sort((x, y) => {
      const u = Number(y.answer.status === 'used_unreviewed') - Number(x.answer.status === 'used_unreviewed')
      return u || x.answer.updatedAt.localeCompare(y.answer.updatedAt)
    })
  const possibleDuplicates = db.duplicates
    .filter((d) => d.state === 'pending' && d.origin === 'import')
    .map((d) => ({ d, n: getQuestion(d.newQuestionId), c: getQuestion(d.candidateId) }))
    .filter((x) => x.n && x.c)
    .map(({ d, n, c }) => ({ id: d.id, newQuestion: hydrate(n!), candidate: hydrate(c!) }))
  const importResults = db.importResults
    .filter((r) => r.state === 'pending')
    .map(({ state: _s, ...r }) => r)
  return { answersToCheck, possibleDuplicates, importResults }
}

function matchesFilters(q: Question, url: URL) {
  const status = url.searchParams.get('status') as DisplayStatus | null
  const chapter = url.searchParams.get('chapter')
  const noChapter = url.searchParams.get('no_chapter') === 'true'
  const topic = url.searchParams.get('topic')
  const style = url.searchParams.get('style') as AnswerStyle | null
  if (status === 'none' && q.answers.length) return false
  if (status && status !== 'none' && !q.answers.some((a) => a.status === status)) return false
  if (chapter && q.chapter !== chapter) return false
  if (noChapter && q.chapter) return false
  if (topic && !q.topics.includes(topic)) return false
  if (style && !q.answers.some((a) => a.style === style)) return false
  return true
}

export const handlers = [
  // ── session ──
  http.post(A('/auth/login'), async ({ request }) => {
    await wait()
    const { email, password } = (await request.json()) as { email: string; password: string }
    if (email.trim().toLowerCase() !== db.teacher.email || password !== db.password)
      return err(401, 'bad_login', "That email and password don't match.")
    db.session = true
    save()
    return HttpResponse.json(db.teacher)
  }),
  http.post(A('/auth/logout'), async () => {
    db.session = false
    save()
    return new HttpResponse(null, { status: 204 })
  }),
  http.get(
    A('/me'),
    guard(async () => {
      await delay(120)
      return HttpResponse.json(db.teacher)
    }),
  ),
  http.post(
    A('/auth/password'),
    guard(async ({ request }) => {
      await wait()
      const { currentPassword, newPassword } = (await request.json()) as Record<string, string>
      if (currentPassword !== db.password) return err(400, 'bad_password', 'Your current password is not right.')
      if (newPassword.length < 8) return err(422, 'validation_error', 'Use at least 8 characters.')
      db.password = newPassword
      save()
      return new HttpResponse(null, { status: 204 })
    }),
  ),

  // ── chat ──
  http.get(
    A('/conversations'),
    guard(async () => {
      await wait()
      return HttpResponse.json(
        [...db.conversations]
          .filter((c) => c.messages.length)
          .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
          .map(({ id, title, updatedAt }) => ({ id, title, updatedAt })),
      )
    }),
  ),
  http.post(
    A('/conversations'),
    guard(async () => {
      const c = { id: newId('c'), title: 'New chat', updatedAt: now(), messages: [] }
      db.conversations.push(c)
      save()
      return HttpResponse.json({ id: c.id, title: c.title, updatedAt: c.updatedAt })
    }),
  ),
  http.get(
    A('/conversations/:id'),
    guard(async ({ params }) => {
      await wait()
      const c = db.conversations.find((x) => x.id === params.id)
      if (!c) return err(404, 'not_found', "This chat doesn't exist any more.")
      return HttpResponse.json({
        id: c.id,
        title: c.title,
        updatedAt: c.updatedAt,
        messages: c.messages.map((m) => ({ ...m, events: freshEvents(m.events) })),
      })
    }),
  ),
  http.post(
    A('/conversations/:id/messages'),
    guard(async ({ params, request }) => {
      const c = db.conversations.find((x) => x.id === params.id)
      if (!c) return err(404, 'not_found', "This chat doesn't exist any more.")
      const { text } = (await request.json()) as { text: string }
      c.messages.push({ id: newId('m'), role: 'teacher', text })
      if (c.title === 'New chat') c.title = text.length > 60 ? `${text.slice(0, 57)}…` : text
      save()
      const rec = recorder(c)
      return sse(agentTurn(c, text), rec.onEvent, rec.onEnd)
    }),
  ),
  http.post(
    A('/match-decisions'),
    guard(async ({ request }) => {
      const body = (await request.json()) as {
        newQuestionId: string
        candidateQuestionId: string
        decision: 'same' | 'different'
        conversationId?: string
      }
      const dup = db.duplicates.find(
        (d) => d.newQuestionId === body.newQuestionId && d.candidateId === body.candidateQuestionId && d.state === 'pending',
      )
      if (dup) dup.state = body.decision
      const conv = body.conversationId && db.conversations.find((c) => c.id === body.conversationId)
      if (!conv) {
        // From Review: no chat turn.
        await wait()
        if (body.decision === 'same') {
          const n = getQuestion(body.newQuestionId)
          const c = getQuestion(body.candidateQuestionId)
          // Merge: move any Answer styles the stored Question lacks, then retire the new wording.
          if (n && c)
            for (const a of n.answers)
              if (!findAnswerFor(c, a.style, a.customStyleName)) c.answers.push({ ...a, questionId: c.id })
          db.deletedQuestionIds.push(body.newQuestionId)
          for (const p of db.papers)
            for (const it of p.items) if (it.questionId === body.newQuestionId) it.questionId = body.candidateQuestionId
        } else db.links.push([body.newQuestionId, body.candidateQuestionId])
        save()
        return new HttpResponse(null, { status: 204 })
      }
      save()
      const rec = recorder(conv)
      return sse(afterMatchDecision(conv, body.newQuestionId, body.candidateQuestionId, body.decision), rec.onEvent, rec.onEnd)
    }),
  ),

  // ── bank ──
  http.get(
    A('/questions'),
    guard(async ({ request }) => {
      await wait()
      const url = new URL(request.url)
      const q = url.searchParams.get('q')?.trim()
      if (url.searchParams.get('no_chapter') === 'true' && url.searchParams.get('chapter'))
        return err(422, 'validation_error', 'no_chapter: Choose a chapter or No chapter, not both.')
      const rawLimit = url.searchParams.get('limit')
      const limit = rawLimit === null ? null : Number(rawLimit)
      const offset = Number(url.searchParams.get('offset') ?? 0)
      if ((limit !== null && !(Number.isInteger(limit) && limit >= 1 && limit <= 100)) || !(offset >= 0))
        return err(422, 'validation_error', 'limit: Input should be between 1 and 100')
      if (q) {
        // Search: the best 50, best first; limit and offset are ignored (A38).
        const found = searchQuestions(q).filter((r) => r.score >= 0.34).map((r) => r.q)
        return HttpResponse.json(found.filter((x) => matchesFilters(x, url)).slice(0, 50).map(hydrate))
      }
      const list = [...liveQuestions()]
        .sort((a, b) => b.createdAt.localeCompare(a.createdAt) || b.id.localeCompare(a.id))
        .filter((x) => matchesFilters(x, url))
        .slice(offset, limit === null ? undefined : offset + limit)
      return HttpResponse.json(list.map(hydrate))
    }),
  ),
  http.get(
    A('/chapters'),
    guard(async () => {
      await wait()
      const sections = new Map<string | null, ChapterSummary>()
      for (const q of liveQuestions()) {
        const chapter = q.chapter || null
        const s = sections.get(chapter) ?? { chapter, questionCount: 0, toCheckCount: 0 }
        s.questionCount++
        // Its Bank row isn't Verified (A36): no Answer, or one that is Unverified or Used Unreviewed.
        if (!q.answers.length || q.answers.some((a) => a.status !== 'verified')) s.toCheckCount++
        sections.set(chapter, s)
      }
      return HttpResponse.json(
        [...sections.values()].sort(
          (a, b) =>
            Number(a.chapter === null) - Number(b.chapter === null) ||
            (a.chapter ?? '').localeCompare(b.chapter ?? '', undefined, { sensitivity: 'base' }),
        ),
      )
    }),
  ),
  http.get(
    A('/tags'),
    guard(async () => {
      const qs = liveQuestions()
      return HttpResponse.json({
        chapters: [...new Set(qs.map((q) => q.chapter).filter(Boolean))].sort(),
        topics: [...new Set(qs.flatMap((q) => q.topics))].sort(),
      })
    }),
  ),
  http.get(
    A('/questions/:id'),
    guard(async ({ params }) => {
      await wait()
      const q = getQuestion(String(params.id))
      return q ? HttpResponse.json(hydrate(q)) : err(404, 'not_found', 'This Question is no longer in your bank.')
    }),
  ),
  http.patch(
    A('/questions/:id'),
    guard(async ({ params, request }) => {
      const q = getQuestion(String(params.id))
      if (!q) return err(404, 'not_found', 'This Question is no longer in your bank.')
      const body = (await request.json()) as { chapter?: string; topics?: string[] }
      if (body.chapter !== undefined) q.chapter = body.chapter || undefined
      if (body.topics) q.topics = body.topics
      save()
      return HttpResponse.json(hydrate(q))
    }),
  ),
  http.delete(
    A('/questions/:id'),
    guard(async ({ params }) => {
      await wait()
      db.deletedQuestionIds.push(String(params.id))
      save()
      return new HttpResponse(null, { status: 204 })
    }),
  ),
  http.post(
    A('/questions/:id/answers'),
    guard(async ({ params, request }) => {
      const q = getQuestion(String(params.id))
      if (!q) return err(404, 'not_found', 'This Question is no longer in your bank.')
      const body = (await request.json()) as {
        style: AnswerStyle
        customStyleName?: string
        body?: string
        approve?: boolean
        draft?: boolean
      }
      if (findAnswerFor(q, body.style, body.customStyleName))
        return err(409, 'style_exists', 'This Question already has an Answer in that style.')
      if (body.draft) await delay(1400)
      else await wait()
      const a = body.draft
        ? createAnswer(q, {
            style: body.style,
            customStyleName: body.customStyleName,
            body: draftFor(q, body.style),
            status: 'unverified',
            source: 'ai',
          })
        : createAnswer(q, {
            style: body.style,
            customStyleName: body.customStyleName,
            body: body.body ?? '',
            status: body.approve ? 'verified' : 'unverified',
            source: 'teacher',
          })
      save()
      return HttpResponse.json(a)
    }),
  ),
  http.put(
    A('/answers/:id'),
    guard(async ({ params, request }) => {
      await wait()
      const a = getAnswer(String(params.id))
      if (!a) return err(404, 'not_found', 'This Answer no longer exists.')
      const { body, approve } = (await request.json()) as { body: string; approve: boolean }
      a.body = body
      a.version += 1
      a.updatedAt = now()
      a.source = 'teacher'
      // Edit + Save as Unverified keeps used_unreviewed (backend PLAN §5).
      a.status = approve ? 'verified' : a.status === 'used_unreviewed' ? 'used_unreviewed' : 'unverified'
      pushVersion(a, 'teacher')
      save()
      return HttpResponse.json(a)
    }),
  ),
  http.post(
    A('/answers/:id/approve'),
    guard(async ({ params }) => {
      await wait()
      const a = getAnswer(String(params.id))
      if (!a) return err(404, 'not_found', 'This Answer no longer exists.')
      if (a.status !== 'verified') {
        db.approvals[a.id] = { from: a.status, at: Date.now() }
        setStatus(a, 'verified')
        save()
      }
      return HttpResponse.json(a)
    }),
  ),
  http.post(
    A('/answers/:id/unapprove'),
    guard(async ({ params }) => {
      await wait()
      const a = getAnswer(String(params.id))
      const rec = db.approvals[String(params.id)]
      if (!a) return err(404, 'not_found', 'This Answer no longer exists.')
      if (!rec || Date.now() - rec.at > UNDO_WINDOW_MS)
        return err(409, 'undo_expired', 'Too late to undo. Use Revoke instead.')
      setStatus(a, rec.from)
      delete db.approvals[a.id]
      save()
      return HttpResponse.json(a)
    }),
  ),
  http.post(
    A('/answers/:id/revoke'),
    guard(async ({ params }) => {
      await wait()
      const a = getAnswer(String(params.id))
      if (!a) return err(404, 'not_found', 'This Answer no longer exists.')
      setStatus(a, 'unverified')
      save()
      return HttpResponse.json(a)
    }),
  ),
  http.delete(
    A('/answers/:id'),
    guard(async ({ params }) => {
      await wait()
      for (const q of db.questions) q.answers = q.answers.filter((a) => a.id !== params.id)
      save()
      return new HttpResponse(null, { status: 204 })
    }),
  ),
  http.get(
    A('/answers/:id/versions'),
    guard(async ({ params }) => {
      await wait()
      return HttpResponse.json(db.versions[String(params.id)] ?? []) // oldest first, like the backend
    }),
  ),

  // ── review ──
  http.get(
    A('/review'),
    guard(async () => {
      await wait()
      return HttpResponse.json(reviewData())
    }),
  ),
  http.post(
    A('/import-results/:id/accept'),
    guard(async ({ params, request }) => {
      await wait()
      const r = db.importResults.find((x) => x.id === params.id)
      if (!r) return err(404, 'not_found', 'This item was already handled.')
      const edits = (await request.json()) as { questionMd: string; answerMd: string | null }
      const q = createQuestion(edits.questionMd, guessChapter(edits.questionMd))
      if (edits.answerMd?.trim())
        createAnswer(q, {
          style: r.styleGuess,
          body: edits.answerMd,
          status: r.ownCheckedWork ? 'verified' : 'unverified',
          source: 'import',
        })
      r.state = 'accepted'
      save()
      return HttpResponse.json({ question: hydrate(q) })
    }),
  ),
  http.post(
    A('/import-results/:id/discard'),
    guard(async ({ params }) => {
      await wait()
      const r = db.importResults.find((x) => x.id === params.id)
      if (r) r.state = 'discarded'
      save()
      return new HttpResponse(null, { status: 204 })
    }),
  ),

  // ── import ──
  http.post(
    A('/imports'),
    guard(async ({ request }) => {
      await delay(500)
      const fd = await request.formData()
      const files = fd.getAll('files') as File[]
      const flags = fd.getAll('ownCheckedWork').map((v) => v === 'true')
      if (!files.length || flags.length !== files.length)
        return err(422, 'validation_error', 'Send one ownCheckedWork flag per file.')
      if (files.some((f) => f.size > 20 * 1024 * 1024)) return err(413, 'too_large', 'This file is larger than 20 MB.')
      const jobs = files.map((file, i) => {
        const job: (typeof db.imports)[number] = {
          id: newId('imp'),
          filename: file.name,
          ownCheckedWork: flags[i],
          state: 'queued',
          format: null,
          summary: null,
          error: null,
          startedAt: Date.now(),
          resultIds: [],
        }
        // The real backend reads the file in its worker; this mock decides at once.
        if (!file.name.toLowerCase().endsWith('.docx'))
          Object.assign(job, { state: 'failed', error: 'Only Word (.docx) files can be imported.' })
        else if (file.size < 200) Object.assign(job, { state: 'failed', error: "This file looks empty or damaged, so we couldn't read it." })
        if (job.state === 'failed') job.summary = { questionsAdded: 0, possibleDuplicates: 0, needsReview: 0, unreadable: 1 }
        db.imports.push(job)
        // Finish even if nobody polls, as the worker would.
        setTimeout(() => {
          const j = db.imports.find((x) => x.id === job.id)
          if (j && (j.state === 'queued' || j.state === 'running')) {
            j.state = 'done'
            finishImport(j)
            save()
          }
        }, 9000)
        return job
      })
      save()
      return HttpResponse.json({ imports: jobs.map(({ startedAt: _s, resultIds: _r, ...pub }) => pub) })
    }),
  ),
  http.get(
    A('/imports/:id'),
    guard(async ({ params }) => {
      await delay(150)
      const job = db.imports.find((j) => j.id === params.id)
      if (!job) return err(404, 'not_found', 'Import not found.')
      if (job.state === 'queued' || job.state === 'running') {
        const elapsed = Date.now() - job.startedAt
        const total = 3500 + (job.filename.length % 5) * 600
        job.state = elapsed < 800 ? 'queued' : elapsed < total ? 'running' : 'done'
        if (job.state === 'done') finishImport(job)
        save()
      }
      const { startedAt: _s, resultIds: _r, ...pub } = job
      return HttpResponse.json(pub)
    }),
  ),

  // ── papers ──
  http.get(
    A('/papers'),
    guard(async () => {
      await wait()
      return HttpResponse.json(
        [...db.papers]
          .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
          .map((p): PaperListItem => {
            const lp = livePaper(p)
            const c = paperCounts(lp)
            return {
              id: lp.id,
              title: lp.title,
              questionCount: lp.items.length,
              verifiedCount: c.verified,
              unverifiedCount: c.unverified + c.usedUnreviewed,
              missingCount: c.missing,
              updatedAt: lp.updatedAt,
            }
          }),
      )
    }),
  ),
  http.post(
    A('/papers'),
    guard(async ({ request }) => {
      await wait()
      const { title } = (await request.json()) as { title: string }
      const p = { id: newId('p'), title: title || 'Untitled Paper', items: [], updatedAt: now() }
      db.papers.unshift(p)
      save()
      return HttpResponse.json(p)
    }),
  ),
  http.get(
    A('/papers/:id'),
    guard(async ({ params }) => {
      await wait()
      const p = db.papers.find((x) => x.id === params.id)
      if (!p) return err(404, 'not_found', 'This Paper no longer exists.')
      return HttpResponse.json(livePaper(p))
    }),
  ),
  http.put(
    A('/papers/:id'),
    guard(async ({ params, request }) => {
      await delay(150)
      const p = db.papers.find((x) => x.id === params.id)
      if (!p) return err(404, 'not_found', 'This Paper no longer exists.')
      const body = (await request.json()) as Pick<typeof p, 'title' | 'items'>
      p.title = body.title
      p.items = body.items.map(({ questionId, answerStyle, customStyleName }) => ({ questionId, answerStyle, customStyleName }))
      p.updatedAt = now()
      save()
      return HttpResponse.json(livePaper(p))
    }),
  ),
  http.delete(
    A('/papers/:id'),
    guard(async ({ params }) => {
      db.papers = db.papers.filter((p) => p.id !== params.id)
      save()
      return new HttpResponse(null, { status: 204 })
    }),
  ),
  http.get(
    A('/papers/:id/export-check'),
    guard(async ({ params }) => {
      await wait()
      const p = db.papers.find((x) => x.id === params.id)
      if (!p) return err(404, 'not_found', 'This Paper no longer exists.')
      return HttpResponse.json({ unverified: unverifiedItems(p) })
    }),
  ),
  http.post(
    A('/papers/:id/export'),
    guard(async ({ params, request }) => {
      const p = db.papers.find((x) => x.id === params.id)
      if (!p) return err(404, 'not_found', 'This Paper no longer exists.')
      const { acceptUnverified } = (await request.json()) as { acceptUnverified: boolean }
      const pending = unverifiedItems(p)
      if (pending.length && !acceptUnverified)
        return err(409, 'unverified', 'Some Answers in this Paper are not verified.', { unverified: pending })
      await delay(1200)
      for (const it of pending) {
        const a = it.answerId && getAnswer(it.answerId)
        if (a && a.status === 'unverified') setStatus(a, 'used_unreviewed')
      }
      const slug = p.title.replace(/[^\w]+/g, '-').replace(/^-|-$/g, '')
      const qp = `${slug}-Question-Paper.doc`
      const ak = `${slug}-Answer-Key.doc`
      db.files[qp] = wordFile(p.title, 'Question Paper', renderPaper(p, false))
      db.files[ak] = wordFile(p.title, 'Answer Key', renderPaper(p, true))
      save()
      // Like the backend: file URLs are /files/{area}/{name} at the root, not under /api.
      return HttpResponse.json({ questionPaperUrl: `/files/exports/${qp}`, answerKeyUrl: `/files/exports/${ak}` })
    }),
  ),
  http.get('/files/exports/:name', ({ params }) => {
    const f = db.files[String(params.name)]
    if (!f) return err(404, 'not_found', 'File not found.')
    return new HttpResponse(f, {
      headers: {
        'Content-Type': 'application/msword',
        'Content-Disposition': `attachment; filename="${params.name}"`,
      },
    })
  }),
  http.get(
    A('/papers/:id/preview'),
    guard(async ({ params }) => {
      await delay(500)
      const p = db.papers.find((x) => x.id === params.id)
      if (!p) return err(404, 'not_found', 'This Paper no longer exists.')
      return HttpResponse.json({ questionPaperHtml: renderPaper(p, false), answerKeyHtml: renderPaper(p, true) })
    }),
  ),

  // ── settings & uploads ──
  http.get(
    A('/settings'),
    guard(async () => {
      await wait()
      return HttpResponse.json(db.settings)
    }),
  ),
  http.put(
    A('/settings'),
    guard(async ({ request }) => {
      await wait()
      db.settings = (await request.json()) as Settings
      save()
      return HttpResponse.json(db.settings)
    }),
  ),
  http.post(
    A('/uploads/images'),
    guard(async ({ request }) => {
      const fd = await request.formData()
      const file = fd.get('file') as File
      if (!file.type.startsWith('image/')) return err(400, 'bad_type', 'Only images can be attached.')
      if (file.size > 2 * 1024 * 1024) return err(400, 'too_big', 'Images must be under 2 MB.')
      const url = await new Promise<string>((res) => {
        const r = new FileReader()
        r.onload = () => res(String(r.result))
        r.readAsDataURL(file)
      })
      return HttpResponse.json({ url })
    }),
  ),
]

function unverifiedItems(p: (typeof db.papers)[number]) {
  return livePaper(p).items.filter((it) => {
    const a = it.answerId ? getAnswer(it.answerId) : undefined
    return !a || a.status !== 'verified'
  })
}

function draftFor(q: Question, style: AnswerStyle) {
  const verified = q.answers.find((a) => a.status === 'verified')
  if (verified && style === 'short') return verified.body.split('\n')[0].replace(/^\d\.\s*/, '')
  return `${q.body.replace(/\?$/, '')}:\n\n1. State the principle involved.\n2. Write the relevant equation, e.g. \\ce{A + B -> C}.\n3. Apply it to this case and state the result.`
}

const IMPORT_SAMPLES = [
  { q: 'Define the term **molar conductivity**.', a: 'Molar conductivity $\\Lambda_m$ is the conductance of all the ions produced by one mole of electrolyte in a solution: $\\Lambda_m = \\dfrac{\\kappa \\times 1000}{M}$ (S cm² mol⁻¹).', chapter: 'Electrochemistry' },
  { q: 'Why does \\ce{NH3} act as a Lewis base?', a: 'The nitrogen atom in \\ce{NH3} has a lone pair of electrons that it can donate to an electron-deficient species, e.g. \\ce{NH3 + H+ -> NH4+}.', chapter: 'Chemical Bonding' },
  { q: 'What is the IUPAC name of \\ce{CH3COCH2CH3}?', a: 'Butan-2-one.', chapter: 'Aldehydes & Ketones' },
  { q: 'Write the Clemmensen reduction of propanone.', a: '\\ce{CH3COCH3 ->[Zn-Hg/HCl] CH3CH2CH3 + H2O}', chapter: 'Aldehydes & Ketones' },
]

function finishImport(job: (typeof db.imports)[number]) {
  const looksOurs = /test|paper|answer key|copilot/i.test(job.filename)
  if (looksOurs) {
    // Our own template: straight into the bank.
    for (const s of IMPORT_SAMPLES.slice(0, 3)) {
      const q = createQuestion(s.q, s.chapter)
      createAnswer(q, { style: 'short', body: s.a, status: job.ownCheckedWork ? 'verified' : 'unverified', source: 'import' })
    }
    const dupOf = liveQuestions().find((q) => /kohlrausch/i.test(q.body))
    const dq = createQuestion("What is Kohlrausch's law?", 'Electrochemistry', ['Conductance'])
    if (dupOf) db.duplicates.push({ id: newId('dup'), origin: 'import', newQuestionId: dq.id, candidateId: dupOf.id, state: 'pending' })
    job.format = 'own'
    job.summary = { questionsAdded: 4, possibleDuplicates: dupOf ? 1 : 0, needsReview: 0, unreadable: 0 }
  } else {
    // Some other format: the AI extracts items for review.
    for (const s of IMPORT_SAMPLES.slice(3)) {
      const r = {
        id: newId('ir'),
        importId: job.id,
        filename: job.filename,
        questionMd: s.q,
        answerMd: s.a,
        styleGuess: 'short' as const,
        ownCheckedWork: job.ownCheckedWork,
        createdAt: now(),
        state: 'pending' as const,
      }
      db.importResults.push(r)
      job.resultIds.push(r.id)
    }
    job.format = 'other'
    job.summary = { questionsAdded: 0, possibleDuplicates: 0, needsReview: job.resultIds.length, unreadable: 0 }
  }
}
