"""A small chemistry bank for manual checks: `python -m app.cli seed-demo` (A9). T05.

Dev only. Verified Answers are written as the Teacher, with the same `teacher_action` the HTTP
routes use: whoever runs this CLI already has the database. AI drafts go through `AgentBank`, so
they start Unverified like real ones. Running it twice adds nothing new: a Question whose text is
already in the bank is skipped.
"""

from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import teacher_action
from app.bank.models import AnswerStyle, Question, QuestionOrigin, SourceKind, Teacher
from app.bank.normalize import normalize
from app.bank.service import AgentBank, TeacherBank

S = AnswerStyle
HALO = "Haloalkanes and Haloarenes"
CARBONYL = "Aldehydes, Ketones and Carboxylic Acids"
EQUILIBRIUM = "Equilibrium"


@dataclass(frozen=True)
class DemoAnswer:
    style: AnswerStyle
    body: str
    # verified: Teacher, Save & Approve. unverified: Teacher, Save as Unverified. ai: an AI draft.
    kind: Literal["verified", "unverified", "ai"]
    custom_style_name: str | None = None


@dataclass(frozen=True)
class DemoQuestion:
    body: str
    chapter: str
    topics: list[str]
    answers: list[DemoAnswer] = field(default_factory=list)


DEMO: list[DemoQuestion] = [
    DemoQuestion(
        r"Explain why tert-butyl bromide, \ce{(CH3)3CBr}, undergoes SN1 hydrolysis much faster "
        r"than methyl bromide, \ce{CH3Br}.",
        HALO,
        ["SN1", "carbocation stability"],
        [
            DemoAnswer(
                S.short,
                r"The slow step of SN1 is ionisation to a carbocation. \ce{(CH3)3C+} is a 3° "
                r"carbocation, stabilised by the +I effect and hyperconjugation of three methyl "
                r"groups, so it forms easily. \ce{CH3+} has no such stabilisation and hardly "
                "forms.",
                "verified",
            ),
            DemoAnswer(
                S.step_by_step,
                "1. SN1 has two steps; the first (C–Br bond breaking) is rate-determining.\n"
                r"2. \ce{(CH3)3CBr -> (CH3)3C+ + Br-} gives a 3° carbocation." + "\n"
                "3. Three methyl groups push electron density (+I) and hyperconjugate, "
                "spreading the positive charge.\n"
                "4. The more stable the carbocation, the faster step 1, so the faster the "
                "reaction.\n"
                r"5. \ce{CH3+} is the least stable carbocation, so \ce{CH3Br} reacts by SN2 "
                "instead.",
                "ai",
            ),
        ],
    ),
    DemoQuestion(
        r"Write the mechanism of the SN2 reaction of \ce{CH3CH2Br} with aqueous \ce{OH-} and "
        "state its rate law.",
        HALO,
        ["SN2", "mechanism", "kinetics"],
        [
            DemoAnswer(
                S.with_mechanism,
                r"One step. \ce{OH-} attacks the carbon from the side opposite to \ce{Br}. In the "
                "transition state the carbon is partly bonded to both OH and Br, with the other "
                "three groups in a plane. Br leaves as the C–O bond forms, and the configuration "
                "is inverted.\n\n"
                r"\ce{OH- + CH3CH2Br -> CH3CH2OH + Br-}"
                "\n\nRate = k[\\ce{CH3CH2Br}][\\ce{OH-}] (second order).",
                "verified",
            ),
        ],
    ),
    DemoQuestion(
        "Why does SN2 substitution at a chiral carbon give inversion of configuration, while "
        "SN1 gives racemisation?",
        HALO,
        ["SN1", "SN2", "stereochemistry"],
        [
            DemoAnswer(
                S.detailed,
                "In SN2 the nucleophile can only attack from the back, opposite the leaving group, "
                "so the three other groups flip over like an umbrella in the wind: inversion.\n\n"
                "In SN1 the leaving group goes first and leaves a flat (sp²) carbocation. The "
                "nucleophile can attack either face about equally, giving both enantiomers: "
                "racemisation (usually with a little extra inversion, because the leaving group "
                "partly shields one face).",
                "unverified",
            ),
        ],
    ),
    DemoQuestion(
        r"Arrange in increasing order of SN2 reactivity: \ce{CH3Br}, \ce{(CH3)2CHBr}, "
        r"\ce{(CH3)3CBr}, \ce{CH3CH2Br}. Give a reason.",
        HALO,
        ["SN2", "steric hindrance"],
        [
            DemoAnswer(
                S.short,
                r"\ce{(CH3)3CBr} < \ce{(CH3)2CHBr} < \ce{CH3CH2Br} < \ce{CH3Br}. Each extra alkyl "
                "group on the carbon makes backside attack by the nucleophile harder (steric "
                "hindrance), so SN2 slows down.",
                "verified",
            ),
            DemoAnswer(
                S.custom,
                "Order: 3° < 2° < 1° < methyl bromide (1 mark). Reason: bulky groups hinder the "
                "nucleophile's approach in the SN2 transition state (1 mark).",
                "unverified",
                custom_style_name="CBSE 2-mark",
            ),
        ],
    ),
    DemoQuestion(
        "Haloarenes are less reactive than haloalkanes towards nucleophilic substitution. Give "
        "two reasons.",
        HALO,
        ["haloarenes", "resonance"],
        [
            DemoAnswer(
                S.detailed,
                "1. Resonance: a lone pair on the halogen is delocalised into the ring, giving the "
                "C–X bond partial double-bond character, so it is harder to break.\n"
                "2. The C–X carbon is sp² hybridised: more s-character makes it more "
                "electronegative, so the C–X bond is shorter and stronger than in a haloalkane.\n"
                "3. A phenyl cation is very unstable, so SN1 is ruled out, and the electron-rich "
                "ring repels an approaching nucleophile.",
                "ai",
            ),
        ],
    ),
    DemoQuestion(
        "What is the major product when 2-bromobutane is heated with alcoholic KOH? State the "
        "rule that decides it.",
        HALO,
        ["elimination", "Zaitsev rule"],
        [
            DemoAnswer(
                S.short,
                r"But-2-ene, \ce{CH3CH=CHCH3} (mostly the trans isomer), with some but-1-ene. "
                "Zaitsev's rule: the more substituted alkene, which is more stable, is the major "
                "product of dehydrohalogenation.",
                "ai",
            ),
        ],
    ),
    DemoQuestion(
        "Why are aldehydes generally more reactive than ketones towards nucleophilic addition?",
        CARBONYL,
        ["nucleophilic addition", "reactivity"],
        [
            DemoAnswer(
                S.short,
                "Steric: a ketone has two alkyl groups around the carbonyl carbon, which hinder "
                "the nucleophile; an aldehyde has one. Electronic: two alkyl groups (+I) reduce "
                "the positive charge on a ketone's carbonyl carbon more than one does, making it "
                "less electrophilic.",
                "verified",
            ),
        ],
    ),
    DemoQuestion(
        r"Write the aldol condensation of ethanal, \ce{CH3CHO}, in dilute \ce{NaOH}.",
        CARBONYL,
        ["aldol"],
        [
            DemoAnswer(
                S.short,
                r"\ce{2CH3CHO -> CH3CH(OH)CH2CHO} with dilute \ce{NaOH} (3-hydroxybutanal, "
                "the aldol)"
                "\n\n"
                r"On heating: \ce{CH3CH(OH)CH2CHO -> CH3CH=CHCHO + H2O} (but-2-enal)",
                "verified",
            ),
            DemoAnswer(
                S.with_mechanism,
                r"1. \ce{OH-} removes an α-hydrogen from \ce{CH3CHO}, giving an enolate ion "
                r"and \ce{H2O}." + "\n"
                "2. The enolate attacks the carbonyl carbon of a second ethanal molecule.\n"
                "3. The alkoxide takes a proton from water, giving 3-hydroxybutanal.\n"
                "4. On heating, water is lost to give but-2-enal, an α,β-unsaturated aldehyde.",
                "ai",
            ),
        ],
    ),
    DemoQuestion(
        "How will you distinguish between propanal and propanone? Give one chemical test.",
        CARBONYL,
        ["distinguishing tests", "Tollens' test"],
        [
            DemoAnswer(
                S.short,
                "Tollens' test: warm each with Tollens' reagent. Propanal is oxidised and gives a "
                "silver mirror; propanone gives none. (Or the iodoform test: propanone, a methyl "
                r"ketone, gives a yellow precipitate of \ce{CHI3}; propanal doesn't.)",
                "unverified",
            ),
        ],
    ),
    DemoQuestion(
        "What is the Cannizzaro reaction? Give the equation for methanal.",
        CARBONYL,
        ["Cannizzaro reaction"],
        [
            DemoAnswer(
                S.detailed,
                "Aldehydes with no α-hydrogen, heated with concentrated alkali, disproportionate: "
                "one molecule is reduced to an alcohol and another is oxidised to the salt of a "
                "carboxylic acid.\n\n"
                r"\ce{2HCHO + KOH(conc.) -> CH3OH + HCOOK}",
                "verified",
            ),
        ],
    ),
    DemoQuestion(
        r"For \ce{N2(g) + 3H2(g) <=> 2NH3(g)}, write the expression for Kc and state the effect "
        "of increasing the pressure on the equilibrium.",
        EQUILIBRIUM,
        ["Kc", "Le Chatelier's principle"],
        [
            DemoAnswer(
                S.short,
                r"Kc = [\ce{NH3}]² / ([\ce{N2}][\ce{H2}]³). Raising the pressure shifts the "
                "equilibrium to the side with fewer moles of gas (4 → 2), so more ammonia forms. "
                "Kc itself doesn't change: it depends only on temperature.",
                "verified",
            ),
        ],
    ),
    DemoQuestion(
        r"Calculate the pH of a buffer that is 0.10 M in \ce{CH3COOH} and 0.10 M in "
        r"\ce{CH3COONa}. (pKa of acetic acid = 4.76)",
        EQUILIBRIUM,
        ["buffers", "pH", "Henderson equation"],
        [
            DemoAnswer(
                S.step_by_step,
                "1. Henderson–Hasselbalch: pH = pKa + log([salt]/[acid]).\n"
                "2. [salt]/[acid] = 0.10 / 0.10 = 1, and log 1 = 0.\n"
                "3. pH = 4.76 + 0 = **4.76**.",
                "ai",
            ),
        ],
    ),
]


async def seed(session: AsyncSession, teacher: Teacher) -> tuple[int, int]:
    """Add the demo Questions this Teacher doesn't have yet. Returns (added, skipped)."""
    action = await teacher_action(teacher)
    bank = TeacherBank(session, teacher.id)
    agent = AgentBank(session, teacher.id)
    existing = set(
        await session.scalars(
            select(Question.normalized_text).where(
                Question.teacher_id == teacher.id, Question.deleted_at.is_(None)
            )
        )
    )
    added = skipped = 0
    for item in DEMO:
        if normalize(item.body) in existing:
            skipped += 1
            continue
        question = await bank.create_question(
            item.body, QuestionOrigin.manual, item.chapter, item.topics
        )
        for answer in item.answers:
            if answer.kind == "ai":
                await agent.add_draft_answer(
                    question.id,
                    answer.style,
                    answer.body,
                    SourceKind.ai,
                    custom_style_name=answer.custom_style_name,
                )
            else:
                await bank.save_answer(
                    action,
                    question.id,
                    answer.style,
                    answer.body,
                    approve=answer.kind == "verified",
                    custom_style_name=answer.custom_style_name,
                )
        added += 1
    return added, skipped
