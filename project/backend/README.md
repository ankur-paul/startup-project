# Backend

FastAPI API, a background worker and Postgres (with `pgvector` and `pg_trgm`). The build plan is in `PLAN.md`,
the approved defaults in `ASSUMPTIONS.md`, and the work is split into tickets in `../../tickets/`.

## Run it

```bash
cp .env.example .env          # add ANTHROPIC_API_KEY when you need the model
docker compose up -d --build  # db, api and worker
curl localhost:8000/health    # {"ok":true}
docker compose logs -f worker
```

With Podman, use `podman compose` in place of `docker compose` (it needs `podman-compose`:
`uv tool install podman-compose`). The bind mounts carry `:z` so they work under SELinux.

The API reloads when you edit code. The worker doesn't: run `docker compose restart worker`.

The `db` service creates two databases on first start: `copilot` for the app and `copilot_test` for the tests.
To start over with an empty database: `docker compose down -v`.

## Migrations

```bash
docker compose exec api alembic upgrade head
docker compose exec api alembic revision --autogenerate -m "what changed"
```

Migrations live in `app/db/migrations/versions/`. Alembic finds tables in every `app/**/models.py`.

## Tests

```bash
docker compose exec api pytest -q
```

Tests run against `copilot_test`, migrated once per run. Each test gets a `db_session` inside a transaction that's
rolled back afterwards, and `client`, an `httpx.AsyncClient` on the app using that session. Shared fixtures go in
`tests/fixtures/<area>.py`; they load automatically.

To run tests from your machine instead, `uv sync` and set `TEST_DATABASE_URL` to the compose database
(`postgresql+asyncpg://copilot:copilot@localhost:5432/copilot_test`, the default).

Lint and format: `uv run ruff check . && uv run ruff format .`

## Command line

```bash
docker compose exec api python -m app.cli --help
```

## Log in

There is one Teacher, created from the command line (it prompts for the password):

```bash
docker compose exec api python -m app.cli create-teacher --email t@example.com --name Teacher
docker compose exec api python -m app.cli set-password --email t@example.com   # forgotten password
```

`POST /auth/login` sets the `cc_session` cookie (signed, 30 days). Every route except `/auth/login`, `/health` and
`/admin/*` (which takes `X-Admin-Token`) returns 401 `not_logged_in` without it: `app/main.py` adds
`current_teacher` to each router, and `tests/test_auth_required.py` walks every route to check. In a route, take
the Teacher as `teacher: CurrentTeacher` and the database as `session: DbSession`. In tests, use `auth_client`
and `teacher` from `tests/fixtures/auth.py`.

A route that changes an Answer or a Question takes `bank: Bank` and `action: CurrentAction` from `app/auth/deps.py`
and passes the action to `TeacherBank`. `teacher_action` is the only code that issues a `TeacherAction` (ADR 0001).

## Demo bank

```bash
docker compose exec api python -m app.cli seed-demo   # 12 chemistry Questions; safe to run again
```

## Where code goes

| Path | What |
|---|---|
| `app/config.py` | Every setting, read from the environment or `.env` |
| `app/api/<area>.py` | One router per area, already included in `app/main.py`. Routes carry their full path |
| `app/errors.py` | `AppError(status, code, message)`; every error returns `{"error": {"code", "message"}}` |
| `app/auth/` | Password hashing, the session cookie, `current_teacher` / `CurrentTeacher` |
| `app/storage.py` | `storage_path(area, name)` and `file_url(area, name)` for files on the storage volume |
| `app/db/base.py` | `Base`: every table gets a UUID `id` and `created_at` |
| `app/<area>/models.py` | Tables, all created by migration `0001_initial`. Enums live next to their tables |
| `app/api/schemas.py` | API request and response types (camelCase JSON), mirrored in `../frontend/PLAN.md` §8 |
| `app/agent/events.py` | Chat SSE event types; `event.to_sse()` gives what `sse-starlette` sends |
| `app/worker.py` | The background worker |
| `app/cli.py` | Commands, one section per area |
