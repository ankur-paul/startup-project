# T07 — Job queue and worker
**Status:** DONE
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
- Done as built: the handler runs inside a savepoint in the job's transaction. If it raises, only its
  writes roll back; the job row stays locked and its failure is committed. Handlers must not commit.
- Done as built: `mark_failed(job, error, *, retry=True)`. `retry=False` fails the job at once, which is how
  an unknown kind fails with `no handler` (1 attempt, no retries). Backoff counts the attempt from 0, so the
  two retries wait 10s and then 20s.
- Done as built: the `running` state is never written. The row lock marks a running job, and the state goes
  straight from `queued` to `done` or `failed` when the transaction commits.
- Done as built: `app/worker.py` also exposes `run_job` and `run_once`, so the tests use the worker's own path.

## Tests
- `tests/jobs/test_queue.py`: enqueue → claim → done; a raising handler retries with growing `run_after` and ends
  `failed` after 3 attempts; two concurrent claims never get the same job; `load_handlers` finds `ping`.

## Check
`docker compose exec api python -m app.cli enqueue-ping` → `docker compose logs worker` shows `job ping done`.

## Done when
- [x] `enqueue`, claim, retry and fail work as in A16
- [x] Handlers in `jobs.py` / `*_jobs.py` modules are found automatically
- [x] The worker runs a `ping` job end to end
- [x] Committed: `T07: job queue and worker`
