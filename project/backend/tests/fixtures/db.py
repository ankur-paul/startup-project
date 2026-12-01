"""Test database fixtures (ASSUMPTIONS.md A7).

- `copilot_test` is migrated with Alembic once per test run.
- `db_session`: a session inside a transaction that's rolled back after the test. Code under test
  may call `commit()`; it commits a savepoint, and the outer rollback still undoes it.
- `client`: an `httpx.AsyncClient` on a fresh app whose `get_session` returns `db_session`.
"""

from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from app.config import get_settings
from app.db.session import get_session
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parents[2]


def alembic_config(url: str) -> Config:
    """Alembic config pointed at `url`, without touching the test run's logging."""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["configure_logger"] = False
    return config


def _upgrade_head(url: str) -> None:
    command.upgrade(alembic_config(url), "head")


@pytest.fixture(scope="session")
def migrated_db() -> str:
    url = get_settings().TEST_DATABASE_URL
    # env.py calls asyncio.run(), which can't run inside pytest-asyncio's loop: use a thread.
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(_upgrade_head, url).result()
    return url


@pytest.fixture(scope="session")
async def db_engine(migrated_db: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(migrated_db)
    yield engine
    await engine.dispose()


@pytest.fixture
async def db_session(db_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with db_engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(
            bind=connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
        try:
            yield session
        finally:
            await session.close()
            await transaction.rollback()


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()

    async def _session() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_session] = _session
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
