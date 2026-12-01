# T07 — Job queue and worker
**Status:** IN PROGRESS
**Prereqs:** T02 · **Branch:** t07-job-queue

## Goal
Background work (embeddings, imports, tagging) runs in the worker from a Postgres job table, with retries.
Prefactoring for T10, T14, T17 (PLAN.md §2 "Background jobs").

## Scope / files
Paths under `project/backend/app/jobs/`.
- `queue.py`: `async def enqueue(session, kind: str, payload: dict, run_after: datetime | None = None) -> UUID`;
  `async def claim_next(session) -> Job | None` using `SELECT … FOR UPDATE SKIP LOCKED` on `state='queued' and
  run_after <= now()`; `mark_done`, `mark_failed(job, error)` (3 attempts, backoff `10s × 2^attempt`, then
  `state='failed'`) (A16).
- `registry.py`: `job_handler(kind)` decorator storing `async def handler(session, payload)`;
  `load_handlers()` auto-imports every module under `app` whose name is `jobs` or ends with `_jobs` (A18).
- `app/worker.py`: replace the T01 loop: `load_handlers()`, then poll every second, run one job per transaction,
  log `job <kind> done` / `failed`. Unknown kind → failed with `no handler`.
- `app/jobs/ping_jobs.py`: a `ping` handler that logs its payload (used by the Check).
- `app/cli.py` under `# --- dev ---`: `enqueue-ping`.

## Details
- One worker process in v1, but the SKIP LOCKED claim keeps two workers safe.
- A job's handler gets its own session; the job row update commits with the handler's work.

## Tests
- `tests/jobs/test_queue.py`: enqueue → claim → done; a raising handler retries with growing `run_after` and ends
  `failed` after 3 attempts; two concurrent claims never get the same job; `load_handlers` finds `ping`.

## Check
`docker compose exec api python -m app.cli enqueue-ping` → `docker compose logs worker` shows `job ping done`.

## Done when
- [ ] `enqueue`, claim, retry and fail work as in A16
- [ ] Handlers in `jobs.py` / `*_jobs.py` modules are found automatically
- [ ] The worker runs a `ping` job end to end
- [ ] Committed: `T07: job queue and worker`
