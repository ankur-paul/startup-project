# T01 — Skeleton: compose, FastAPI, config, Alembic, pytest
**Status:** TODO
**Prereqs:** — · **Branch:** t01-skeleton

## Goal
`docker compose up` starts Postgres (pgvector + pg_trgm), the API and the worker, and every later ticket has a
place to put its code without editing shared files. Part of M0 (PLAN.md §12). First ticket of the backend pass:
T01 → T02 → everything else.

## Scope / files
All paths under `project/backend/`.
- `pyproject.toml` (uv, Python 3.12) with **every** dependency the plan needs, so no later ticket touches it
  (ASSUMPTIONS.md A18): `fastapi`, `uvicorn[standard]`, `sqlalchemy[asyncio]>=2`, `asyncpg`, `alembic`,
  `pgvector`, `pydantic-settings`, `argon2-cffi`, `itsdangerous`, `anthropic`, `fastembed`, `pypandoc`,
  `python-docx`, `markdown-it-py`, `python-multipart`, `sse-starlette`, `typer`; dev: `pytest`, `pytest-asyncio`,
  `httpx`, `ruff`. Commit `uv.lock`.
- `Dockerfile` (dev image: Python 3.12 + `pandoc` installed via apt), `docker-compose.yml`: `db`
  (`pgvector/pgvector:pg16`, creates databases `copilot` and `copilot_test`), `api` (uvicorn, reload), `worker`
  (`python -m app.worker`). A `STORAGE_DIR` volume (A5). `.env.example`.
- `app/config.py`: `Settings(BaseSettings)` with every setting: `DATABASE_URL`, `TEST_DATABASE_URL`,
  `ANTHROPIC_API_KEY`, `MODEL="claude-opus-5-5"`, `EFFORT="medium"`, `SESSION_SECRET`, `COOKIE_SECURE=True`,
  `ALLOWED_ORIGINS: list[str]`, `STORAGE_DIR`, `MAX_UPLOAD_MB=20`, `MAX_UNZIPPED_MB=100`,
  `UNDO_WINDOW_SECONDS=300`, `NEAR_DUP_TRIGRAM=0.6`, `EMBEDDING_MODEL="BAAI/bge-small-en-v1.5"`,
  `CONVERSATION_MAX_MESSAGES=200`, `ADMIN_TOKEN`, `WEB_SEARCH_MAX_USES=5`,
  `CENTRE_NAME="Chemistry Classes"`, `FRONTEND_DIST=None`, `PRICE_INPUT_PER_MTOK`, `PRICE_OUTPUT_PER_MTOK`,
  `PRICE_CACHE_READ_PER_MTOK` (fill from current Anthropic pricing for the model). `get_settings()` cached.
- `app/db/session.py`: async engine, `async_sessionmaker`, `get_session` dependency. `app/db/base.py`:
  `Base(DeclarativeBase)` with `id` (UUID v4) and `created_at` mixin (A17). Alembic set up in `app/db/migrations/`
  (async env, `target_metadata = Base.metadata`), with no migration yet.
- `app/errors.py`: `class AppError(Exception)(status: int, code: str, message: str)` and a handler that returns
  `{"error": {"code", "message"}}`; also map `RequestValidationError` → 422 and unhandled → 500 in that format.
- `app/middleware.py`: Origin check on POST/PUT/PATCH/DELETE: reject with 403 `bad_origin` when the `Origin`
  header is present and not in `ALLOWED_ORIGINS`.
- `app/api/`: one file per area, each with an empty `router = APIRouter()`: `auth.py`, `settings.py`,
  `conversations.py`, `questions.py`, `answers.py`, `matches.py`, `review.py`, `imports.py`, `papers.py`,
  `uploads.py`, `files.py`, `admin.py`. `app/main.py` creates the app, adds the middleware and error handlers, and
  `include_router`s all of them; plus `GET /health` → `{"ok": true}`.
- `app/storage.py`: `storage_path(area: str, name: str) -> Path` (creates the area folder; rejects names with `/`
  or `..`) and `file_url(area, name) -> str` (`/files/{area}/{name}`) (A5).
- `app/cli.py`: a `typer` app run as `python -m app.cli`, with section comments `# --- auth ---`, `# --- dev ---`,
  `# --- llm ---` and no commands yet (A18).
- `app/worker.py`: logs `worker started` and loops (`asyncio.sleep(1)`); T07 fills it in.
- `tests/conftest.py`: auto-loads every module in `tests/fixtures/` via `pytest_plugins` built from a glob (A18);
  `tests/fixtures/db.py`: runs Alembic `upgrade head` once on `copilot_test`, yields a session per test inside a
  rolled-back transaction, and an `httpx.AsyncClient` fixture `client` bound to the app with that session (A7).
- `README.md` (backend): how to run compose, tests and the CLI.

## Details
- Keep routers empty: later tickets fill in their own file only.
- `pytest-asyncio` in auto mode.

## Tests
- `tests/test_health.py`: `/health` returns 200 `{"ok": true}`; an unknown route returns 404 in the error format.
- `tests/test_origin.py`: a POST with a foreign `Origin` → 403 `bad_origin`; without `Origin` → passes through.
- `tests/test_storage.py`: `storage_path` rejects `../x`.

## Check
`docker compose up -d && curl localhost:8000/health` → `{"ok":true}`; `docker compose logs worker` shows
`worker started`; `docker compose exec api alembic upgrade head` succeeds; `docker compose exec api pytest -q` is
green; `docker compose exec api pandoc --version` prints a version.

## Done when
- [ ] `docker compose up` starts db, api and worker; `/health` answers
- [ ] Every router file exists and is included in `main.py`
- [ ] Error format and Origin check have passing tests
- [ ] `pytest` runs against `copilot_test` with rolled-back transactions
- [ ] Committed: `T01: backend skeleton`
