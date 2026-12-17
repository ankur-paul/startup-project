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

## Production

The live app is on AWS Lightsail (Mumbai) at https://52-66-161-51.sslip.io: `docker-compose.prod.yml` runs the
database, API, worker and Caddy, which serves the frontend and proxies `/api` and `/files`. `docs/deploy.md` has
the settings, deploying, updates and backups. After any deploy, run the end-to-end check with a smoke Teacher (never
the real one): `SMOKE_EMAIL=... SMOKE_PASSWORD=... scripts/smoke.sh https://52-66-161-51.sslip.io/api`.

After a route change, run `python scripts/export_openapi.py` and commit `openapi.json`.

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

Two kinds of test are left out of the default run: `pytest -m slow` loads the real embedding model, and
`pytest -m eval` calls the real Anthropic API (it needs `ANTHROPIC_API_KEY` and costs money).

Lint and format: `uv run ruff check . && uv run ruff format .`

## Agent eval

```bash
docker compose exec api python -m evals.run --effort medium   # or --effort high; --only <case id>
docker compose exec api python -m evals.run --fake             # free dry run: scripted model
```

Runs the 27 chat cases in `evals/cases.yaml` through the real API and model, each in a fresh bank (a new Teacher with
the `seed-demo` Questions, inside a rolled-back transaction on `copilot_test`). It prints pass/fail per case and the
token cost, and saves `evals/results/<date>-<effort>.json`. It needs `ANTHROPIC_API_KEY` and costs money, so run it
when you change the system prompt, the tools, the effort or the model. `--fake` results don't measure the agent and
aren't committed.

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

## Trial metrics

The trial numbers from PLAN.md §14 are SQL views (migration `0002`), all returned by one request:

```bash
curl -H "X-Admin-Token: $ADMIN_TOKEN" localhost:8000/admin/metrics
```

| Key | View | One row per |
|---|---|---|
| `reuseWeekly` | `metrics_reuse_weekly` | week: exported Answers, how many were Verified and older than the Paper |
| `paperBuildTime` | `metrics_paper_build_time` | exported Paper: minutes from creating it to its first export |
| `editsBeforeApprove` | `metrics_edits_before_approve` | approved `ai`/`web` Answer: edit distance, first AI version → approved |
| `activeDaysWeekly` | `metrics_active_days_weekly` | week: days with a chat message or an export |
| `costDaily` | `metrics_cost_daily` | day: model calls, tokens and `costUsd` from the `PRICE_*` settings |

Days and weeks are in IST, weeks start on Monday (A19). With `ADMIN_TOKEN` unset, the endpoint always returns 401.

## Word export

`POST /papers/:id/export` writes the Question Paper and the Answer Key to `STORAGE_DIR/exports/` and returns
their `/files/exports/…` URLs; `GET /papers/:id/preview` gives the same content as HTML. The header shows the
`CENTRE_NAME` setting. Pandoc runs in the API image (the `Dockerfile` installs it), so run the export tests there.

The Word template is `app/papers/template/reference.docx`. To change its look, edit `make_reference.py` next to it,
then rebuild it and commit both:

```bash
docker compose exec api python -m app.papers.template.make_reference
```

The paragraph styles (`CC Question`, `CC Answer Style`, `CC Answer`) are the contract the own-format Import reads:
see the docstring of `app/papers/docx_export.py` before changing them.

## Import

`POST /imports` (multipart: `files` and one `ownCheckedWork` flag per file, in the same order) stores each file
under `STORAGE_DIR/imports/`, adds an `import_job` and queues an `import_file` job; `GET /imports/:id` gives its
state, summary and, for a file it couldn't read, the reason. A file over `MAX_UPLOAD_MB` refuses the request.

```bash
curl -b jar -F files=@answer_key.docx -F ownCheckedWork=true localhost:8000/imports
```

The worker runs `app/imports/pipeline.py`: the safety checks (`safety.py`: `.docx` only, `MAX_UPLOAD_MB`,
`MAX_UNZIPPED_MB`), then a file in our own format goes straight into the bank (`own_format.py`), Verified if the
Teacher ticked "my own checked work" (A23), Unverified if not. Other files fail with "Only our own format is
supported yet" until T16. The round-trip test (`tests/imports/test_round_trip.py`) exports a Paper and imports it
back: run it after any change to the export or the reader.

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
