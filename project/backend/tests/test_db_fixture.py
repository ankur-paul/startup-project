from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession


async def test_db_session_uses_test_database(db_session: AsyncSession) -> None:
    name = (await db_session.execute(text("select current_database()"))).scalar_one()
    assert name == "copilot_test"
    extensions = set((await db_session.execute(text("select extname from pg_extension"))).scalars())
    assert {"vector", "pg_trgm"} <= extensions


async def test_commit_in_a_test_stays_inside_the_rolled_back_transaction(
    db_session: AsyncSession, db_engine: AsyncEngine
) -> None:
    await db_session.execute(text("create table rollback_probe (n int)"))
    await db_session.execute(text("insert into rollback_probe values (1)"))
    await db_session.commit()

    # The commit only released a savepoint: the table is visible here...
    count = (await db_session.execute(text("select count(*) from rollback_probe"))).scalar_one()
    assert count == 1
    # ...but not to another connection, because the outer transaction is never committed.
    async with db_engine.connect() as other:
        found = (await other.execute(text("select to_regclass('rollback_probe')"))).scalar_one()
    assert found is None
