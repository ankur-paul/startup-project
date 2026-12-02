// Sample Answer Bank for the mock backend. Realistic Class 11–12 chemistry so the
// UI can be judged with real formulas, equations and lists in it.
import type { Answer, AnswerStyle, AnswerVersion, Paper, Question, SourceKind, VerificationStatus } from '@/lib/types'
import type { MockDb } from './db'

const ago = (days: number, hours = 0) => new Date(Date.now() - days * 864e5 - hours * 36e5).toISOString()

let n = 0
const id = (p: string) => `${p}_${(++n).toString(36).padStart(3, '0')}`

interface SeedAnswer {
  style: AnswerStyle
  status: VerificationStatus
  source: SourceKind
  body: string
  webSources?: Answer['webSources']
  derivedFrom?: string // key of another seed answer
  key?: string
  days?: number
  priorVersions?: string[]
}

interface SeedQuestion {
  key: string
  body: string
  chapter: string
  topics: string[]
  days: number
  answers: SeedAnswer[]
}

const Q: SeedQuestion[] = [
  {
    key: 'sn1',
    body: 'Explain the $S_N1$ mechanism of tert-butyl bromide with water.',
    chapter: 'Haloalkanes',
    topics: ['SN1', 'Nucleophilic substitution'],
    days: 21,
    answers: [
      {
        key: 'sn1-step',
        style: 'step_by_step',
        status: 'verified',
        source: 'teacher',
        days: 20,
        priorVersions: [
          '1. The C–Br bond breaks to give a carbocation.\n2. Water attacks the carbocation.\n3. Loss of a proton gives the alcohol.',
        ],
        body: `1. **Ionisation (slow, rate-determining).** The C–Br bond breaks heterolytically and bromide leaves, forming a planar tertiary carbocation:
   \\ce{(CH3)3C-Br -> (CH3)3C+ + Br-}
2. **Nucleophilic attack (fast).** A water molecule attacks the carbocation from either face:
   \\ce{(CH3)3C+ + H2O -> (CH3)3C-OH2+}
3. **Deprotonation (fast).** Another water molecule removes a proton to give tert-butyl alcohol:
   \\ce{(CH3)3C-OH2+ + H2O -> (CH3)3C-OH + H3O+}

Rate $= k[\\ce{(CH3)3CBr}]$ — first order, because only the substrate takes part in the slow step.`,
      },
      {
        style: 'short',
        status: 'unverified',
        source: 'ai',
        days: 2,
        body: 'tert-Butyl bromide ionises in water to a stable 3° carbocation \\ce{(CH3)3C+}, which water attacks; loss of \\ce{H+} gives \\ce{(CH3)3COH}. Rate depends only on [substrate].',
      },
    ],
  },
  {
    key: 'sn1-rate',
    body: 'Why is \\ce{(CH3)3CBr} more reactive than \\ce{CH3CH2Br} towards $S_N1$ reaction?',
    chapter: 'Haloalkanes',
    topics: ['SN1', 'Carbocation stability'],
    days: 18,
    answers: [
      {
        style: 'short',
        status: 'verified',
        source: 'import',
        days: 30,
        body: '$S_N1$ goes through a carbocation. \\ce{(CH3)3C+} is a 3° carbocation, stabilised by +I effect and hyperconjugation of nine C–H bonds, so it forms much faster than the 1° \\ce{CH3CH2+}.',
      },
    ],
  },
  {
    key: 'hcn',
    body: 'What happens when ethanal is treated with \\ce{HCN}? Write the equation.',
    chapter: 'Aldehydes & Ketones',
    topics: ['Nucleophilic addition', 'Cyanohydrin'],
    days: 14,
    answers: [
      {
        style: 'detailed',
        status: 'verified',
        source: 'teacher',
        days: 14,
        body: `Ethanal undergoes **nucleophilic addition** of \\ce{HCN} (in the presence of a little base) to give ethanal cyanohydrin (2-hydroxypropanenitrile):

$$\\ce{CH3CHO + HCN ->[OH^-] CH3CH(OH)CN}$$

The base generates \\ce{CN-}, a strong nucleophile, which attacks the carbonyl carbon. The alkoxide formed then takes a proton from \\ce{HCN}.`,
      },
    ],
  },
  {
    key: 'ald-react',
    body: 'Explain why aldehydes are more reactive than ketones towards nucleophilic addition reactions.',
    chapter: 'Aldehydes & Ketones',
    topics: ['Nucleophilic addition', 'Reactivity'],
    days: 9,
    answers: [
      {
        style: 'short',
        status: 'unverified',
        source: 'web',
        days: 1,
        body: 'Two reasons: (1) **Steric** — ketones have two alkyl groups around the carbonyl carbon, which crowd the approaching nucleophile. (2) **Electronic** — two electron-releasing alkyl groups reduce the positive charge on the carbonyl carbon of a ketone more than one group does in an aldehyde.',
        webSources: [
          { title: 'Reactivity of aldehydes and ketones — Chemistry LibreTexts', url: 'https://chem.libretexts.org/' },
          { title: 'NCERT Class 12 Chemistry, Unit 8', url: 'https://ncert.nic.in/' },
          { title: 'Nucleophilic addition — Khan Academy', url: 'https://www.khanacademy.org/' },
        ],
      },
      {
        style: 'step_by_step',
        status: 'verified',
        source: 'teacher',
        days: 9,
        body: `1. In nucleophilic addition, the nucleophile attacks the partially positive carbonyl carbon \\ce{C^{δ+}=O^{δ-}}.
2. Alkyl groups are electron-releasing (+I). A ketone has **two**, an aldehyde **one**, so the ketone's carbonyl carbon is less positive.
3. The two alkyl groups of a ketone also block the nucleophile's approach (**steric hindrance**).
4. So aldehydes react faster: \\ce{HCHO > CH3CHO > CH3COCH3}.`,
      },
    ],
  },
  {
    key: 'cannizzaro',
    body: 'Give the products of the Cannizzaro reaction of benzaldehyde.',
    chapter: 'Aldehydes & Ketones',
    topics: ['Cannizzaro reaction'],
    days: 7,
    answers: [
      {
        style: 'with_mechanism',
        status: 'used_unreviewed',
        source: 'ai',
        days: 6,
        body: `Benzaldehyde has no α-hydrogen, so with concentrated \\ce{NaOH} it disproportionates:

$$\\ce{2 C6H5CHO + NaOH -> C6H5CH2OH + C6H5COONa}$$

**Mechanism:** \\ce{OH-} adds to one molecule's carbonyl carbon; the resulting anion transfers a hydride ion (\\ce{H-}) to a second benzaldehyde molecule. One molecule is oxidised (to benzoate), the other reduced (to benzyl alcohol).`,
      },
    ],
  },
  {
    key: 'aldol',
    body: 'Write the products of the aldol condensation of ethanal.',
    chapter: 'Aldehydes & Ketones',
    topics: ['Aldol condensation'],
    days: 5,
    answers: [],
  },
  {
    key: 'tollens',
    body: "Distinguish between ethanal and propanone using Tollens' reagent.",
    chapter: 'Aldehydes & Ketones',
    topics: ['Tests', "Tollens' reagent"],
    days: 40,
    answers: [
      {
        style: 'short',
        status: 'verified',
        source: 'import',
        days: 40,
        body: "Warm each with Tollens' reagent (ammoniacal \\ce{AgNO3}). **Ethanal** gives a silver mirror because it is oxidised to ethanoate: \\ce{CH3CHO + 2[Ag(NH3)2]+ + 3OH- -> CH3COO- + 2Ag v + 2H2O + 4NH3}. **Propanone** gives no silver mirror.",
      },
    ],
  },
  {
    key: 'emf-zn',
    body: 'Calculate the EMF of the cell \\ce{Zn | Zn^2+ (0.1 M) || Cu^2+ (1 M) | Cu} at 298 K. ($E^\\circ_{cell} = 1.10$ V)',
    chapter: 'Electrochemistry',
    topics: ['Nernst equation', 'EMF'],
    days: 12,
    answers: [
      {
        key: 'emf-zn-step',
        style: 'step_by_step',
        status: 'verified',
        source: 'teacher',
        days: 12,
        body: `1. Cell reaction: \\ce{Zn + Cu^2+ -> Zn^2+ + Cu}, so $n = 2$.
2. Nernst equation: $E_{cell} = E^\\circ_{cell} - \\dfrac{0.0591}{n}\\log\\dfrac{[\\ce{Zn^2+}]}{[\\ce{Cu^2+}]}$
3. Substitute: $E_{cell} = 1.10 - \\dfrac{0.0591}{2}\\log\\dfrac{0.1}{1}$
4. $\\log 0.1 = -1$, so $E_{cell} = 1.10 + 0.0296 = \\mathbf{1.13\\ V}$`,
      },
    ],
  },
  {
    key: 'emf-mg',
    body: 'Calculate the EMF of the cell \\ce{Mg | Mg^2+ (0.01 M) || Cu^2+ (1 M) | Cu} at 298 K. ($E^\\circ_{cell} = 2.71$ V)',
    chapter: 'Electrochemistry',
    topics: ['Nernst equation', 'EMF'],
    days: 1,
    answers: [
      {
        style: 'step_by_step',
        status: 'unverified',
        source: 'ai',
        derivedFrom: 'emf-zn-step',
        days: 1,
        body: `1. Cell reaction: \\ce{Mg + Cu^2+ -> Mg^2+ + Cu}, so $n = 2$.
2. Nernst equation: $E_{cell} = E^\\circ_{cell} - \\dfrac{0.0591}{n}\\log\\dfrac{[\\ce{Mg^2+}]}{[\\ce{Cu^2+}]}$
3. Substitute: $E_{cell} = 2.71 - \\dfrac{0.0591}{2}\\log\\dfrac{0.01}{1}$
4. $\\log 0.01 = -2$, so $E_{cell} = 2.71 + 0.0591 = \\mathbf{2.77\\ V}$`,
      },
    ],
  },
  {
    key: 'kohlrausch',
    body: "State Kohlrausch's law of independent migration of ions.",
    chapter: 'Electrochemistry',
    topics: ['Conductance'],
    days: 3,
    answers: [
      {
        style: 'short',
        status: 'unverified',
        source: 'ai',
        days: 3,
        body: 'At infinite dilution, the limiting molar conductivity of an electrolyte is the sum of the limiting molar conductivities of its cation and anion: $\\Lambda^\\circ_m = \\nu_+\\lambda^\\circ_+ + \\nu_-\\lambda^\\circ_-$.',
      },
    ],
  },
  {
    key: 'sf6',
    body: 'Explain the hybridisation and shape of \\ce{SF6}.',
    chapter: 'Chemical Bonding',
    topics: ['Hybridisation', 'VSEPR'],
    days: 25,
    answers: [
      {
        style: 'detailed',
        status: 'verified',
        source: 'teacher',
        days: 25,
        body: `Sulphur (ground state $3s^2 3p^4$) promotes one $3s$ and one $3p$ electron into $3d$ orbitals, giving six unpaired electrons.

These six orbitals (one $s$, three $p$, two $d$) mix to form six equivalent **$sp^3d^2$** hybrid orbitals, each overlapping with a fluorine $2p$ orbital.

Six bond pairs and no lone pairs → **octahedral** shape, all F–S–F angles $90^\\circ$.`,
      },
    ],
  },
  {
    key: 'h2o-h2s',
    body: 'Why is \\ce{H2O} a liquid while \\ce{H2S} is a gas at room temperature?',
    chapter: 'Chemical Bonding',
    topics: ['Hydrogen bonding'],
    days: 33,
    answers: [
      {
        style: 'short',
        status: 'verified',
        source: 'import',
        days: 33,
        body: 'Oxygen is small and highly electronegative, so \\ce{H2O} molecules form extensive **hydrogen bonds**. Sulphur is larger and less electronegative, so \\ce{H2S} has only weak van der Waals forces.',
      },
      {
        style: 'detailed',
        status: 'unverified',
        source: 'web',
        days: 0,
        body: 'In water, each molecule can form up to four hydrogen bonds (two through its H atoms, two through the lone pairs on O). This network needs a lot of energy to break, so water boils at 373 K. In \\ce{H2S}, the S–H bond is barely polar and S has diffuse lone pairs, so there is no significant hydrogen bonding; \\ce{H2S} boils at 213 K.',
        webSources: [{ title: 'Hydrogen bonding — Chemguide', url: 'https://www.chemguide.co.uk/' }],
      },
    ],
  },
  {
    key: 'kmno4',
    body: 'Write the balanced ionic equation for the reaction of \\ce{KMnO4} with \\ce{FeSO4} in acidic medium.',
    chapter: 'Redox Reactions',
    topics: ['Balancing'],
    days: 4,
    answers: [],
  },
]

// Questions that came in from an Import and look like ones already in the bank.
const DUPES: { body: string; chapter: string; topics: string[]; of: string; answer: SeedAnswer }[] = [
  {
    body: 'Explain the SN1 reaction of t-butyl bromide in water.',
    chapter: 'Haloalkanes',
    topics: ['SN1'],
    of: 'sn1',
    answer: {
      style: 'short',
      status: 'verified',
      source: 'import',
      body: 't-Butyl bromide ionises to \\ce{(CH3)3C+}; water attacks it and loses \\ce{H+} to form t-butyl alcohol.',
    },
  },
  {
    body: 'State Kohlrausch law.',
    chapter: 'Electrochemistry',
    topics: ['Conductance'],
    of: 'kohlrausch',
    answer: {
      style: 'short',
      status: 'verified',
      source: 'import',
      body: 'Limiting molar conductivity of an electrolyte = sum of the limiting ionic conductivities of its cation and anion.',
    },
  },
]

export function buildSeed(empty = false): MockDb {
  n = 0
  const questions: Question[] = []
  const versions: Record<string, AnswerVersion[]> = {}
  const byKey: Record<string, Question> = {}
  const answerByKey: Record<string, Answer> = {}

  const makeAnswer = (q: Question, a: SeedAnswer): Answer => {
    const ans: Answer = {
      id: id('a'),
      questionId: q.id,
      style: a.style,
      body: a.body,
      status: a.status,
      source: a.source,
      webSources: a.webSources,
      derivedFromAnswerId: a.derivedFrom ? answerByKey[a.derivedFrom]?.id : undefined,
      version: 1 + (a.priorVersions?.length ?? 0),
      updatedAt: ago(a.days ?? 1),
    }
    const author = a.source === 'teacher' ? 'teacher' : a.source === 'import' ? 'import' : 'ai'
    versions[ans.id] = [
      ...(a.priorVersions ?? []).map((body, i) => ({
        id: id('v'),
        version: i + 1,
        body,
        status: 'unverified' as const,
        author: 'ai' as const,
        webSources: [],
        createdAt: ago((a.days ?? 1) + 3 - i),
      })),
      { id: id('v'), version: ans.version, body: a.body, status: a.status, author, webSources: a.webSources ?? [], createdAt: ans.updatedAt },
    ]
    if (a.key) answerByKey[a.key] = ans
    return ans
  }

  if (!empty) {
    for (const s of Q) {
      const q: Question = {
        id: id('q'),
        body: s.body,
        chapter: s.chapter,
        topics: s.topics,
        answers: [],
        similarQuestionIds: [],
        usedInPaperIds: [],
        createdAt: ago(s.days),
      }
      q.answers = s.answers.map((a) => makeAnswer(q, a))
      questions.push(q)
      byKey[s.key] = q
    }
  }

  const duplicates: MockDb['duplicates'] = []
  if (!empty) {
    for (const d of DUPES) {
      const q: Question = {
        id: id('q'),
        body: d.body,
        chapter: d.chapter,
        topics: d.topics,
        answers: [],
        similarQuestionIds: [],
        usedInPaperIds: [],
        createdAt: ago(0, 5),
      }
      q.answers = [makeAnswer(q, { ...d.answer, days: 0 })]
      questions.push(q)
      duplicates.push({ id: id('dup'), origin: 'import', newQuestionId: q.id, candidateId: byKey[d.of].id, state: 'pending' })
    }
  }

  const item = (key: string, answerStyle: AnswerStyle) => ({ questionId: byKey[key].id, answerStyle })
  const papers: Paper[] = empty
    ? []
    : [
        {
          id: id('p'),
          title: 'Aldehydes & Ketones – Test 1',
          items: [item('hcn', 'detailed'), item('ald-react', 'short'), item('cannizzaro', 'with_mechanism'), item('tollens', 'short'), item('aldol', 'short')],
          updatedAt: ago(0, 3),
        },
        {
          id: id('p'),
          title: 'Electrochemistry worksheet',
          items: [item('emf-zn', 'step_by_step'), item('emf-mg', 'step_by_step'), item('kohlrausch', 'short')],
          updatedAt: ago(2),
        },
      ]

  const importJobId = id('imp')
  const importResults: MockDb['importResults'] = empty
    ? []
    : [
        {
          id: id('ir'),
          importId: importJobId,
          filename: 'Class 11 – Mole concept (old format).docx',
          questionMd: 'Define molarity. How is it different from molality?',
          answerMd:
            'Molarity ($M$) is the number of moles of solute per litre of **solution**: $M = \\dfrac{n_{solute}}{V_{solution}(\\text{L})}$. Molality ($m$) is moles of solute per kilogram of **solvent**. Molarity changes with temperature; molality does not.',
          styleGuess: 'short',
          ownCheckedWork: true,
          createdAt: ago(1),
          state: 'pending',
        },
        {
          id: id('ir'),
          importId: importJobId,
          filename: 'Class 11 – Mole concept (old format).docx',
          questionMd: 'Calculate the number of moles in 22 g of \\ce{CO2}.',
          answerMd: 'Molar mass of \\ce{CO2} = 12 + 2(16) = 44 g mol⁻¹. Moles = 22 / 44 = **0.5 mol**.',
          styleGuess: 'step_by_step',
          ownCheckedWork: true,
          createdAt: ago(1),
          state: 'pending',
        },
        {
          id: id('ir'),
          importId: importJobId,
          filename: 'Class 11 – Mole concept (old format).docx',
          questionMd: 'What is the empirical formula of a compound with 40% C, 6.7% H and 53.3% O?',
          answerMd: null,
          styleGuess: 'short',
          ownCheckedWork: true,
          createdAt: ago(1),
          state: 'pending',
        },
      ]

  const c1 = id('c')
  const conversations: MockDb['conversations'] = empty
    ? []
    : [
        {
          id: c1,
          title: 'Why aldehydes are more reactive than ketones',
          updatedAt: ago(1),
          lastQuestionId: byKey['ald-react'].id,
          lastAnswerId: byKey['ald-react'].answers[0].id,
          messages: [
            { id: id('m'), role: 'teacher', text: 'Why are aldehydes more reactive than ketones towards nucleophilic addition? Short answer please.' },
            {
              id: id('m'),
              role: 'assistant',
              text: "Here's a short draft from the web. Check it before you approve it.",
              events: [
                { type: 'question_saved', questionId: byKey['ald-react'].id },
                { type: 'answer', answer: byKey['ald-react'].answers[0], references: [byKey['hcn'].id] },
              ],
            },
          ],
        },
        {
          id: id('c'),
          title: 'Electrochemistry worksheet',
          updatedAt: ago(2),
          messages: [
            { id: id('m'), role: 'teacher', text: 'Make a worksheet with 3 questions on electrochemistry' },
            {
              id: id('m'),
              role: 'assistant',
              text: 'Your worksheet is ready. 2 Answers still need checking.',
              events: [
                {
                  type: 'paper_created',
                  paper: papers[1],
                  summary: { questions: 3, verified: 1, unverified: 2 },
                },
              ],
            },
          ],
        },
      ]

  return {
    teacher: { id: 't_1', name: 'Meera Sharma', email: 'teacher@example.com' },
    password: 'chemistry',
    session: false,
    questions,
    deletedQuestionIds: [],
    versions,
    papers,
    duplicates,
    importResults,
    imports: [],
    conversations,
    settings: { preferredSites: empty ? [] : ['ncert.nic.in', 'chem.libretexts.org', 'chemguide.co.uk'] },
    approvals: {},
    links: [],
    files: {},
    seq: 1000,
  }
}
