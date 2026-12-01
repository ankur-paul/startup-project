"""`seed-demo` fills a usable bank and is safe to run twice (T05)."""

from collections import Counter

from sqlalchemy import select

from app.bank.models import Answer, SourceKind, VerificationStatus
from app.bank.service import TeacherBank
from app.papers.chem import ce_to_pandoc
from app.seed_demo import DEMO, seed


async def test_seed_fills_a_mixed_bank_once(db_session, teacher):
    assert await seed(db_session, teacher) == (len(DEMO), 0)

    questions = await TeacherBank(db_session, teacher.id).list_questions()
    assert len(questions) == len(DEMO) >= 12
    answers = list(await db_session.scalars(select(Answer).where(Answer.teacher_id == teacher.id)))
    statuses = Counter(a.status for a in answers)
    assert statuses[VerificationStatus.verified] and statuses[VerificationStatus.unverified]
    assert {a.source for a in answers} == {SourceKind.teacher, SourceKind.ai}
    assert all(
        a.status == VerificationStatus.unverified for a in answers if a.source == SourceKind.ai
    )

    assert await seed(db_session, teacher) == (0, len(DEMO))


def test_seed_chemistry_survives_export_conversion():
    for item in DEMO:
        for text in [item.body, *(a.body for a in item.answers)]:
            assert "\\ce{" not in ce_to_pandoc(text), text
