"""The 0001 migration: every §4 table, the Answer uniqueness rule, the generated search column."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.bank.models import (
    Answer,
    AnswerStyle,
    Question,
    QuestionOrigin,
    SourceKind,
    Teacher,
    VerificationStatus,
)
from tests.fixtures.db import alembic_config

TABLES = {
    "teacher",
    "question",
    "answer",
    "answer_version",
    "verification_event",
    "duplicate_candidate",
    "question_link",
    "conversation",
    "message",
    "import_job",
    "import_result",
    "paper",
    "paper_item",
    "paper_export",
    "upload",
    "job",
    "llm_call",
}


async def _question(session: AsyncSession, body: str = "What is \\ce{H2SO4}?") -> Question:
    teacher = Teacher(email=f"{uuid.uuid4()}@example.com", password_hash="x", name="T")
    session.add(teacher)
    await session.flush()
    question = Question(
        teacher_id=teacher.id,
        body_md=body,
        normalized_text=body.lower(),
        origin=QuestionOrigin.chat,
    )
    session.add(question)
    await session.flush()
    return question


def _answer(question: Question, style: AnswerStyle, custom: str | None = None) -> Answer:
    return Answer(
        teacher_id=question.teacher_id,
        question_id=question.id,
        style=style,
        custom_style_name=custom,
        status=VerificationStatus.unverified,
        source=SourceKind.ai,
    )


async def test_every_table_exists(db_session: AsyncSession) -> None:
    rows = await db_session.execute(
        text("select table_name from information_schema.tables where table_schema = 'public'")
    )
    assert TABLES <= set(rows.scalars())


async def test_two_answers_in_the_same_style_fail(db_session: AsyncSession) -> None:
    question = await _question(db_session)
    db_session.add(_answer(question, AnswerStyle.short))
    await db_session.flush()

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(_answer(question, AnswerStyle.short))


async def test_custom_styles_are_told_apart_by_name(db_session: AsyncSession) -> None:
    question = await _question(db_session)
    db_session.add(_answer(question, AnswerStyle.custom, "For JEE"))
    db_session.add(_answer(question, AnswerStyle.custom, "For boards"))
    await db_session.flush()

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(_answer(question, AnswerStyle.custom, "For JEE"))


async def test_search_tsv_is_filled_on_insert(db_session: AsyncSession) -> None:
    question = await _question(db_session, "Explain the SN1 mechanism of tert-butyl bromide")
    found = await db_session.execute(
        text("select id from question where search_tsv @@ to_tsquery('simple', 'bromide & sn1')")
    )
    assert found.scalar_one() == question.id


async def test_downgrade_then_upgrade_on_an_empty_database(migrated_db: str) -> None:
    scratch = f"copilot_migration_{uuid.uuid4().hex[:8]}"
    admin = create_async_engine(migrated_db, isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        await conn.execute(text(f'create database "{scratch}"'))
    url = make_url(migrated_db).set(database=scratch).render_as_string(hide_password=False)

    def migrate() -> None:
        config = alembic_config(url)
        command.upgrade(config, "head")
        command.downgrade(config, "base")
        command.upgrade(config, "head")

    try:
        # env.py calls asyncio.run(), which can't run inside pytest-asyncio's loop: use a thread.
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(migrate).result()
        engine = create_async_engine(url)
        async with engine.connect() as conn:
            rows = await conn.execute(
                text("select table_name from information_schema.tables where table_schema='public'")
            )
            assert TABLES <= set(rows.scalars())
        await engine.dispose()
    finally:
        async with admin.connect() as conn:
            await conn.execute(text(f'drop database if exists "{scratch}" with (force)'))
        await admin.dispose()
