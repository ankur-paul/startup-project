// A scripted stand-in for the backend's Claude agent (backend PLAN §6), so the
// chat UI can be built and tested against every SSE event it must handle.
//
// Try in chat:
//   • any chemistry question           → saves it, drafts an Unverified Answer from "the web"
//   • "Explain the SN1 mechanism of tert-butyl bromide with water" → Match prompt
//   • "make it shorter"                 → revises the last draft (an instruction: nothing saved)
//   • "write it in the detailed style"  → another Answer Style for the same Question
//   • "looks good, approve it"          → approval_requested (never approves)
//   • "10 questions on aldehydes"       → builds a Paper, shows a PaperSummaryCard
//   • a message containing "fail"       → a stream that breaks halfway
import type { Answer, AnswerStyle, ChatEvent, Question } from '@/lib/types'
import {
  createAnswer,
  createQuestion,
  db,
  findAnswerFor,
  getAnswer,
  getQuestion,
  guessChapter,
  hydrate,
  liveQuestions,
  newId,
  now,
  paperCounts,
  pushVersion,
  save,
  searchQuestions,
  similarity,
} from './db'

type Conv = (typeof db.conversations)[number]
type Emit = AsyncGenerator<ChatEvent, void, unknown>

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

async function* say(text: string): Emit {
  const words = text.split(/(?<=\s)/)
  for (const w of words) {
    yield { type: 'text_delta', text: w }
    await sleep(28 + Math.random() * 40)
  }
}

const STYLE_WORDS: [RegExp, AnswerStyle][] = [
  [/step[- ]?by[- ]?step|steps/i, 'step_by_step'],
  [/mechanism/i, 'with_mechanism'],
  [/detail|longer|elaborate/i, 'detailed'],
  [/short|brief|one[- ]line/i, 'short'],
]

function styleFrom(text: string): AnswerStyle | undefined {
  return STYLE_WORDS.find(([re]) => re.test(text))?.[1]
}

const isApproveAsk = (t: string) => /\b(approve|looks good|mark (it )?(as )?verified|that'?s correct)\b/i.test(t)
const isPaperAsk = (t: string) =>
  /\b(paper|assignment|worksheet|test|exam|quiz)\b/i.test(t) || /\b\d+\s+questions?\b/i.test(t)
const isInstruction = (t: string) =>
  /^(please |can you |now |also )?(make|rewrite|redo|change|write|try|put) (it|this|that)\b/i.test(t.trim()) ||
  /^(shorten|simplify|expand|add|remove|use)\b/i.test(t.trim()) ||
  /\b(shorter|simpler|longer|in (the )?\S[\w" -]* style)\b/i.test(t)

// ── drafting: canned chemistry, keyed by topic ───────────────────────────────

function draftBody(question: string, style: AnswerStyle): string {
  const t = question.toLowerCase()
  if (/sn2/.test(t))
    return pick(style, {
      short:
        'One-step, concerted: the nucleophile attacks from the back as the leaving group departs, through a five-coordinate transition state. Rate $= k[\\ce{RX}][\\ce{Nu-}]$, with inversion of configuration.',
      long: `1. The nucleophile (e.g. \\ce{OH-}) approaches the carbon **from the side opposite** the leaving group.
2. A single transition state forms, in which the C–Nu bond is forming while the C–X bond is breaking: \\ce{[HO\\bond{...}C\\bond{...}Br]^-}
3. The leaving group departs and the configuration at carbon is **inverted** (Walden inversion).
4. Rate $= k[\\ce{RX}][\\ce{OH-}]$ — second order. Reactivity: \\ce{CH3X} > 1° > 2° > 3°.`,
    })
  if (/sn1|tert|carbocation|haloalkane|bromide|chloride/.test(t))
    return pick(style, {
      short:
        'The C–X bond ionises to a carbocation (slow step), which the nucleophile then attacks (fast). Rate $= k[\\ce{RX}]$; favoured for 3° substrates and polar protic solvents.',
      long: `1. **Ionisation (slow).** \\ce{R-X -> R+ + X-} — the rate-determining step.
2. **Attack (fast).** The nucleophile adds to the planar carbocation from either face, giving a racemic product for a chiral centre.
3. **Rate law.** Rate $= k[\\ce{RX}]$ — first order.
4. **Order of reactivity.** 3° > 2° > 1°, following carbocation stability.`,
    })
  if (/aldol/.test(t))
    return pick(style, {
      short:
        'Two molecules of ethanal combine in dilute \\ce{NaOH} to give 3-hydroxybutanal (aldol), which loses water on heating to give but-2-enal: \\ce{2CH3CHO ->[dil. NaOH] CH3CH(OH)CH2CHO ->[\\Delta] CH3CH=CHCHO + H2O}',
      long: `1. \\ce{OH-} removes an α-hydrogen from ethanal to form the enolate \\ce{^-CH2CHO}.
2. The enolate attacks the carbonyl carbon of a second ethanal molecule.
3. Protonation gives the aldol, 3-hydroxybutanal: \\ce{CH3CH(OH)CH2CHO}.
4. On heating it dehydrates to but-2-enal: $$\\ce{CH3CH(OH)CH2CHO ->[\\Delta] CH3CH=CHCHO + H2O}$$`,
    })
  if (/aldehyde|ketone|carbonyl|ethanal|propanone|benzaldehyde/.test(t))
    return pick(style, {
      short:
        'The carbonyl carbon \\ce{C^{δ+}=O^{δ-}} is attacked by nucleophiles. Aldehydes react faster than ketones (less steric crowding, less +I effect).',
      long: `1. The \\ce{C=O} bond is polar, so the carbon is electrophilic.
2. A nucleophile attacks this carbon, and the π electrons move onto oxygen, giving a tetrahedral alkoxide.
3. The alkoxide is protonated to give the addition product.
4. Order of reactivity: \\ce{HCHO > RCHO > R2CO}.`,
    })
  if (/cell|emf|nernst|electrode|electro/.test(t))
    return pick(style, {
      short:
        'Use the Nernst equation: $E_{cell} = E^\\circ_{cell} - \\dfrac{0.0591}{n}\\log Q$ at 298 K, where $Q$ is the reaction quotient.',
      long: `1. Write the cell reaction and find $n$, the electrons transferred.
2. Nernst equation at 298 K: $E_{cell} = E^\\circ_{cell} - \\dfrac{0.0591}{n}\\log\\dfrac{[\\text{products}]}{[\\text{reactants}]}$
3. Substitute the concentrations (solids are taken as 1).
4. Calculate the log term and subtract from $E^\\circ_{cell}$.`,
    })
  if (/hybrid|shape|vsepr|bond/.test(t))
    return pick(style, {
      short:
        'Count bond pairs and lone pairs on the central atom; that number of electron domains fixes the hybridisation ($sp$, $sp^2$, $sp^3$, $sp^3d$, $sp^3d^2$) and VSEPR gives the shape.',
      long: `1. Write the valence-shell configuration of the central atom.
2. Count σ bond pairs and lone pairs — the steric number.
3. Steric number → hybridisation: 2 = $sp$, 3 = $sp^2$, 4 = $sp^3$, 5 = $sp^3d$, 6 = $sp^3d^2$.
4. Lone pairs distort the ideal geometry (e.g. \\ce{H2O} is bent, 104.5°).`,
    })
  return pick(style, {
    short: `Key idea: identify what is being asked, write the relevant equation (for example \\ce{A + B -> C}), and state the result with units.`,
    long: `1. **Identify the concept** being tested and write the relevant definition.
2. **Write the equation** involved, balanced, with states: \\ce{A(aq) + B(aq) -> C(s) v}
3. **Apply it** to the given data, showing each step.
4. **State the answer** clearly, with units.`,
  })
}

function pick(style: AnswerStyle, b: { short: string; long: string }) {
  if (style === 'short') return b.short
  if (style === 'with_mechanism') return `${b.long}\n\n**Mechanism note:** curly arrows show electron-pair movement from nucleophile to electrophile.`
  if (style === 'detailed') return `${b.short}\n\n${b.long.replace(/^\d\. /gm, '- ')}`
  return b.long
}

function webSourcesFor() {
  const preferred = db.settings.preferredSites
  const base = [
    { title: 'NCERT Chemistry Part II', url: 'https://ncert.nic.in/textbook.php' },
    { title: 'Chemistry LibreTexts', url: 'https://chem.libretexts.org/' },
    { title: 'Chemguide', url: 'https://www.chemguide.co.uk/' },
  ]
  return base.sort((a, b) => Number(preferred.some((p) => b.url.includes(p))) - Number(preferred.some((p) => a.url.includes(p))))
}

function shorten(body: string) {
  const firstPara = body.split(/\n\n/)[0]
  const lines = firstPara.split('\n').slice(0, 2)
  return lines.join('\n').replace(/^\d\.\s*/gm, '').trim()
}

// ── the turn ─────────────────────────────────────────────────────────────────

export async function* agentTurn(conv: Conv, text: string): Emit {
  if (/fail/i.test(text)) {
    yield { type: 'status', text: 'Searching your bank…' }
    await sleep(500)
    yield* say("Here's what I found so far — ")
    await sleep(300)
    throw new Error('stream broke')
  }

  const lastAnswer = conv.lastAnswerId ? getAnswer(conv.lastAnswerId) : undefined
  const lastQuestion = conv.lastQuestionId ? getQuestion(conv.lastQuestionId) : undefined

  // 1. "Approve it" — the agent can only point at the button (ADR 0001).
  if (isApproveAsk(text)) {
    if (lastAnswer && lastAnswer.status !== 'verified') {
      yield* say("I can't approve Answers — only you can. I've highlighted the Approve button on the card above.")
      yield { type: 'approval_requested', answerId: lastAnswer.id }
    } else {
      yield* say("There's nothing waiting for approval in this chat.")
    }
    return
  }

  // 2. Build a Paper.
  if (isPaperAsk(text) && !/\b(it|this|that)\b/i.test(text.split(' ').slice(0, 3).join(' '))) {
    yield* buildPaper(conv, text)
    return
  }

  // 3. Instructions about the last draft: revise or restyle. Never saved as a Question.
  if (isInstruction(text) && lastQuestion) {
    const style = /in (the )?\w[\w -]* style|another style/i.test(text) ? styleFrom(text) : undefined
    if (style && (!lastAnswer || style !== lastAnswer.style)) {
      const existing = findAnswerFor(lastQuestion, style)
      if (existing) {
        yield* say(`You already have a ${style.replace(/_/g, '-')} Answer for this Question.`)
        yield { type: 'answer', answer: { ...existing } }
        return
      }
      yield { type: 'status', text: 'Writing a new draft…' }
      await sleep(700)
      const a = createAnswer(lastQuestion, {
        style,
        body: draftBody(lastQuestion.body, style),
        status: 'unverified',
        source: 'ai',
      })
      conv.lastAnswerId = a.id
      save()
      yield* say('Here it is in that style.')
      yield { type: 'answer', answer: { ...a } }
      return
    }
    if (lastAnswer) {
      if (lastAnswer.status !== 'unverified') {
        yield* say(
          "That Answer is already Verified, so I won't change it. Use Edit on the card if you want to change your wording.",
        )
        return
      }
      yield { type: 'status', text: 'Revising the draft…' }
      await sleep(600)
      lastAnswer.body = /short|brief|simpl/i.test(text)
        ? shorten(lastAnswer.body)
        : `${lastAnswer.body}\n\n*Revised as asked: ${text.trim()}*`
      lastAnswer.version += 1
      lastAnswer.updatedAt = now()
      pushVersion(lastAnswer, 'ai')
      save()
      yield* say("Sure — here's the revised version.")
      yield { type: 'answer', answer: { ...lastAnswer } }
      return
    }
  }

  // 4. A chemistry Question.
  yield { type: 'status', text: 'Searching your bank…' }
  await sleep(650)
  const results = searchQuestions(text)
  const q = createQuestion(text.trim(), guessChapter(text))
  conv.lastQuestionId = q.id
  conv.lastAnswerId = undefined
  save()
  yield { type: 'question_saved', questionId: q.id }

  const match = liveQuestions()
    .filter((c) => c.id !== q.id && c.answers.some((a) => a.status === 'verified'))
    .map((c) => ({ c, s: similarity(text, c.body) }))
    .sort((a, b) => b.s - a.s)[0]
  if (match && match.s >= 0.75) {
    db.duplicates.push({ id: newId('dup'), origin: 'chat', newQuestionId: q.id, candidateId: match.c.id, state: 'pending' })
    save()
    yield { type: 'match_candidate', newQuestionId: q.id, candidate: hydrate(match.c), newQuestionBody: q.body }
    return
  }

  yield* draftNew(conv, q, text, results.filter((r) => r.q.id !== q.id && r.score > 0.34).slice(0, 2).map((r) => r.q))
}

async function* draftNew(conv: Conv, q: Question, text: string, refs: Question[]): Emit {
  const style = styleFrom(text) ?? 'step_by_step'
  const derivedFrom = refs
    .flatMap((r) => r.answers)
    .find((a) => a.status === 'verified' && a.style === style && similarity(text, getQuestion(a.questionId)!.body) > 0.6)

  let answer: Answer
  if (derivedFrom) {
    yield { type: 'status', text: 'Adapting one of your answers…' }
    await sleep(900)
    answer = createAnswer(q, {
      style,
      body: derivedFrom.body,
      status: 'unverified',
      source: 'ai',
      derivedFromAnswerId: derivedFrom.id,
    })
  } else {
    yield { type: 'status', text: 'Searching the web…' }
    await sleep(1100)
    yield { type: 'status', text: 'Writing a draft…' }
    await sleep(500)
    answer = createAnswer(q, {
      style,
      body: draftBody(text, style),
      status: 'unverified',
      source: 'web',
      webSources: webSourcesFor(),
    })
  }
  conv.lastAnswerId = answer.id
  save()
  yield* say(
    derivedFrom
      ? 'I adapted this from one of your Verified Answers. Compare it with the original before you approve it.'
      : "Here's a draft. Check it before you approve it.",
  )
  yield { type: 'answer', answer: { ...answer }, references: refs.map((r) => r.id) }
}

/** After the Teacher picks Same / Different on a MatchPrompt in chat (backend PLAN §6.4). */
export async function* afterMatchDecision(conv: Conv, newQuestionId: string, candidateId: string, decision: 'same' | 'different'): Emit {
  const candidate = getQuestion(candidateId)
  const newQ = getQuestion(newQuestionId)
  if (!candidate) return
  if (decision === 'same') {
    // Merge: the new wording becomes an alias; the stored Verified Answer applies.
    if (newQ && newQ.answers.length === 0) db.deletedQuestionIds.push(newQ.id)
    const verified = candidate.answers.find((a) => a.status === 'verified')!
    conv.lastQuestionId = candidate.id
    conv.lastAnswerId = verified.id
    save()
    yield { type: 'answer', answer: { ...verified } }
    return
  }
  db.links.push([newQuestionId, candidateId])
  save()
  if (newQ) yield* draftNew(conv, newQ, newQ.body, [candidate])
}

async function* buildPaper(_conv: Conv, text: string): Emit {
  const n = Math.min(Number(text.match(/\b(\d{1,2})\b/)?.[1] ?? 8), 20)
  const chapter = guessChapter(text)
  yield { type: 'status', text: 'Searching your bank…' }
  await sleep(700)
  let pool = liveQuestions().filter((q) => !chapter || q.chapter === chapter)
  if (!pool.length) pool = liveQuestions()
  // Verified first, like the backend's build_paper.
  pool = [...pool].sort((a, b) => Number(b.answers.some((x) => x.status === 'verified')) - Number(a.answers.some((x) => x.status === 'verified')))
  const chosen = pool.slice(0, n)
  yield { type: 'status', text: 'Drafting answers for the gaps…' }
  await sleep(800)
  const items = chosen.map((q) => {
    const best = q.answers.find((a) => a.status === 'verified') ?? q.answers[0]
    if (best) return { questionId: q.id, answerStyle: best.style, customStyleName: best.customStyleName }
    const a = createAnswer(q, { style: 'short', body: draftBody(q.body, 'short'), status: 'unverified', source: 'ai' })
    return { questionId: q.id, answerStyle: a.style }
  })
  const title = chapter ? `${chapter} – ${/worksheet/i.test(text) ? 'Worksheet' : 'Test'}` : 'New Paper'
  const paper = { id: newId('p'), title, items, updatedAt: now() }
  db.papers.unshift(paper)
  save()
  const c = paperCounts(paper)
  yield* say(
    items.length < n
      ? `Your bank only has ${items.length} Questions on this, so the Paper has ${items.length}.`
      : 'Your Paper is ready.',
  )
  yield {
    type: 'paper_created',
    paper,
    summary: { questions: items.length, verified: c.verified, unverified: c.unverified + c.usedUnreviewed + c.missing },
  }
}
