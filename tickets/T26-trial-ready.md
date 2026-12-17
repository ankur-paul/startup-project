# T26 — Trial readiness: production image, end-to-end check, deploy
**Status:** IN PROGRESS
**Prereqs:** T12, T16, T17, T23, T24, T25 · **Branch:** t26-trial-ready

## Goal
The backend runs in production with the frontend on one origin, an end-to-end script proves the whole flow, and
the Teacher's account exists. Closes the pass and M6 (PLAN.md §10, §12; ASSUMPTIONS.md A6).

## Scope / files
Paths under `project/backend/`.
- `Dockerfile.prod`: multi-stage, Pandoc and LibreOffice Writer + Math (PDF export, T28) installed, embedding model baked in, non-root user; runs the API or the
  worker by command.
- Serve the built frontend from FastAPI (`StaticFiles` at `/`, API routes first) when `FRONTEND_DIST` is set, so
  API and app share one origin; `COOKIE_SECURE=true`, `ALLOWED_ORIGINS` set to the real origin.
- `scripts/smoke.sh BASE_URL`: logs in, imports a fixture file, waits for the job, searches, sends a chat message
  and reads the SSE stream to `done`, builds a Paper, export-checks, exports with `acceptUnverified`, downloads both
  files. Prints one line per step and exits non-zero on the first failure.
- `scripts/export_openapi.py` → `openapi.json` committed; tell the frontend side it replaces the hand-written §8
  once both agree (§10).
- Error handling pass: every `AppError` message reads as plain words for the UI; unknown exceptions are logged with
  a request id and return the generic 500 message.
- `docs/deploy.md` (backend): env vars, migrations, how to create the Teacher, backups of Postgres and
  `STORAGE_DIR`.

## Details
- Hosting isn't chosen (PLAN.md §13). Build everything host-neutral, then set
  `**Status:** BLOCKED (needs human: pick host)` until the user picks one; finish the deploy afterwards.
- This is the integration ticket: the smoke script is the end-to-end click-through for the pass.

## Tests
- `tests/test_static.py`: with `FRONTEND_DIST` pointing at a tiny fake build, `/` serves `index.html` and
  `/questions` still hits the API.
- manual: see Check.

## Check
`docker compose -f docker-compose.prod.yml up` locally, then `scripts/smoke.sh http://localhost:8000` prints every
step OK; after deploy, the same script passes against the real URL and the Teacher can log in.

## Done when
- [ ] Production image builds and runs API and worker
- [ ] Frontend served from the same origin with secure cookies
- [ ] `scripts/smoke.sh` passes locally and against the deployed URL
- [ ] `openapi.json` committed and shared with the frontend side
- [ ] Committed: `T26: trial readiness`
