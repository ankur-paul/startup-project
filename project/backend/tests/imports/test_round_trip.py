"""Export a Paper, Import the file into an empty bank, get the same Questions and Answers back
(T14, PLAN.md §9 "Round-trip test"). This test protects the own-format reader."""

import re

import pytest
from sqlalchemy import select

from app.bank.models import (
    Answer,
    AnswerStyle,
    AnswerVersion,
    Question,
    QuestionOrigin,
    SourceKind,
    Upload,
    VerificationActor,
    VerificationEvent,
    VerificationMethod,
    VerificationStatus,
    VersionAuthor,
)
from app.imports import pipeline
from app.imports.models import ImportFormat, ImportState
from app.papers.service import ItemIn, PaperService
from app.storage import storage_path
from tests.fixtures.imports import queue_import
from tests.fixtures.papers import png

# Text as our editor writes it, in the form Pandoc gives back: `$mc^{2}$` (not `$mc^2$`) and the
# pipe table's padding are Pandoc's spelling of the same thing. A `\ce{}` with no subscript, charge
# or arrow (`\ce{C-Br}`) comes back as plain text (chem.py), so the seed writes it plain.
SEED = [
    (
        "Write the formula of sulphuric acid and its ions.",
        AnswerStyle.step_by_step,
        None,
        "1. The acid is \\ce{H2SO4}.\n2. It gives \\ce{SO4^2-} and \\ce{H+}.",
    ),
    (
        "Draw the structure of *tert*-butyl bromide.\n\nGive one use.",
        AnswerStyle.short,
        None,
        "See the structure.\n\n![tert-butyl bromide](/files/uploads/structure.png)",
    ),
    (
        "Balance \\ce{H2 + O2 -> H2O}.",
        AnswerStyle.custom,
        "Board style",
        "\\ce{2H2 + O2 -> 2H2O}\n\n- Count the atoms.\n- Fix **oxygen** first.\n\n"
        "Energy: $E = mc^{2}$.",
    ),
    (
        "Name the product of \\ce{CH3Br + KOH(aq)}.",
        AnswerStyle.detailed,
        None,
        "Methanol, \\ce{CH3OH}, by S~N~2.\n\n| Reagent | Product |\n|---------|---------|\n"
        "| KOH     | \\ce{CH3OH} |",
    ),
    (
        "Give the steps of an SN1 reaction.",
        AnswerStyle.step_by_step,
        None,
        "1. The C-Br bond breaks.\n2. The carbocation forms.\n3. Water attacks.",
    ),
    (
        "Find the pH of a buffer, 0.10 M in acid and in salt (pKa = 4.76).",
        AnswerStyle.step_by_step,
        None,
        "1. Henderson–Hasselbalch: pH = pKa + log([salt]/[acid]).\n"
        '2. The ratio is 1, so pH = **4.76**; the buffer\'s pH < 7 ("acidic")...\n'
        "3. Copper gives \\ce{[Cu(NH3)4]^2+} with excess ammonia.",
    ),
    (
        "Why is \\ce{Fe^3+} more stable than \\ce{Fe^2+}?",
        AnswerStyle.short,
        None,
        None,  # no Answer in this style: the Answer Key has just the Question
    ),
]


@pytest.fixture
async def exported_files(api_bank, api_action, db_session, teacher, export_storage):
    """The SEED Paper exported, as (Question Paper path, Answer Key path)."""
    storage_path("uploads", "structure.png").write_bytes(png())
    items = []
    for question_md, style, custom, answer_md in SEED:
        question = await api_bank.create_question(question_md, QuestionOrigin.manual)
        if answer_md is not None:
            await api_bank.save_answer(api_action, question.id, style, answer_md, True, custom)
        items.append(ItemIn(question.id, style, custom))
    papers = PaperService(db_session, teacher.id)
    paper = await papers.create("Haloalkanes test", items)
    files = await papers.export(paper.id, accept_unverified=True)
    return tuple(
        storage_path("exports", url.rsplit("/", 1)[1])
        for url in (files.question_paper_url, files.answer_key_url)
    )


async def _bank(db_session, teacher_id):
    """[(question_md, [(style, custom, body, status, source, author)])] in import order."""
    questions = (
        await db_session.scalars(
            select(Question)
            .where(Question.teacher_id == teacher_id)
            .order_by(Question.created_at, Question.id)
        )
    ).all()
    out = []
    for question in questions:
        rows = (
            await db_session.execute(
                select(Answer, AnswerVersion)
                .join(AnswerVersion, AnswerVersion.id == Answer.current_version_id)
                .where(Answer.question_id == question.id)
            )
        ).all()
        out.append(
            (
                question,
                [
                    (a.style, a.custom_style_name, v.body_md, a.status, a.source, v.author)
                    for a, v in rows
                ],
            )
        )
    return out


async def _import(db_session, teacher_id, path, checked):
    job = await queue_import(db_session, teacher_id, path, checked)
    await pipeline.run_import(db_session, job.id)
    await db_session.refresh(job)
    return job


_UPLOAD_URL = re.compile(r"/files/uploads/([0-9a-f-]+\.png)")


@pytest.mark.parametrize(
    ("checked", "status", "method", "actor"),
    [
        (True, VerificationStatus.verified, VerificationMethod.import_checked, "teacher"),
        (False, VerificationStatus.unverified, VerificationMethod.import_unchecked, "system"),
    ],
)
async def test_answer_key_round_trip(
    db_session, exported_files, other_teacher, export_storage, checked, status, method, actor
):
    _, answer_key = exported_files

    job = await _import(db_session, other_teacher.id, answer_key, checked)

    assert job.state == ImportState.done, job.error
    assert job.format == ImportFormat.own
    assert job.summary == {
        "questionsAdded": len(SEED),
        "possibleDuplicates": 0,
        "needsReview": 0,
        "unreadable": 0,
    }
    bank = await _bank(db_session, other_teacher.id)
    assert [q.body_md for q, _ in bank] == [s[0] for s in SEED]
    assert all(q.origin == QuestionOrigin.import_ for q, _ in bank)

    for (question_md, style, custom, answer_md), (_, answers) in zip(SEED, bank, strict=True):
        if answer_md is None:
            assert answers == [], question_md
            continue
        [(got_style, got_custom, body, got_status, source, author)] = answers
        assert (got_style, got_custom) == (style, custom)
        assert (got_status, source, author) == (status, SourceKind.import_, VersionAuthor.import_)
        # The image comes back as a new upload with the same picture.
        if m := _UPLOAD_URL.search(body):
            assert storage_path("uploads", m[1]).read_bytes() == png()
            body = body.replace(m[0], "/files/uploads/structure.png")
        assert body == answer_md

    uploads = (
        await db_session.scalars(select(Upload).where(Upload.teacher_id == other_teacher.id))
    ).all()
    assert [(u.mime, u.size) for u in uploads] == [("image/png", len(png()))]

    events = (
        await db_session.scalars(
            select(VerificationEvent)
            .join(Answer, Answer.id == VerificationEvent.answer_id)
            .where(Answer.teacher_id == other_teacher.id)
        )
    ).all()
    assert len(events) == sum(s[3] is not None for s in SEED)
    assert {(e.method, e.actor, e.from_status, e.to_status) for e in events} == {
        (method, VerificationActor(actor), None, status)
    }


async def test_question_paper_imports_questions_only(
    db_session, exported_files, other_teacher, export_storage
):
    question_paper, _ = exported_files

    job = await _import(db_session, other_teacher.id, question_paper, checked=True)

    assert job.state == ImportState.done, job.error
    assert job.summary["questionsAdded"] == len(SEED)
    bank = await _bank(db_session, other_teacher.id)
    assert [q.body_md for q, _ in bank] == [s[0] for s in SEED]
    assert all(answers == [] for _, answers in bank)
