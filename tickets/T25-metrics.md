# T25 — Trial metrics
**Status:** DONE
**Prereqs:** T03 · **Branch:** t25-metrics

## Goal
One request gives the trial numbers from PLAN.md §14: reuse, time to build a Paper, edits before approving, weekly
use and cost. Part of M6.

## Scope / files
Paths under `project/backend/`.
- A new Alembic migration `0002_metrics_views` (Scope allows it, A18) with SQL views: `metrics_reuse_weekly`
  (share of exported Answers that were `verified` at export and created before the Paper),
  `metrics_paper_build_time`, `metrics_edits_before_approve` (edit distance between the first AI version and the
  approved version, for `ai`/`web` Answers; compute with a SQL `levenshtein` from `fuzzystrmatch`, on the first
  255 characters, or in Python if the extension isn't available on the host), `metrics_active_days_weekly`,
  `metrics_cost_daily` (token counts × prices from settings `PRICE_INPUT_PER_MTOK`, `PRICE_OUTPUT_PER_MTOK`,
  `PRICE_CACHE_READ_PER_MTOK`, already in `app/config.py` from T01).
- `app/api/admin.py`: `GET /admin/metrics` → JSON of all views, guarded by `X-Admin-Token` (A11), not the Teacher
  session. Exempt it from the T03 session dependency in `app/main.py`.

## Details
- The T03 "auth required everywhere" test must list `/admin/metrics` as an exception with its own token test.
- Done as built: `metrics_cost_daily` holds token sums only; `/admin/metrics` multiplies them by the `PRICE_*`
  settings, so a price change needs no migration. Cache writes cost 1.25 × input (A20).
- Done as built: days and weeks are in IST, Monday weeks (A19). Reuse counts each Answer once per Paper per week
  (A21). Edits before approve use the first approval, even if it was later revoked and approved again.
- Done as built: `fuzzystrmatch` is in the pgvector image's contrib, so `levenshtein` runs in SQL; the migration
  creates the extension. No Python fallback.
- Done as built: the Check ran on hand-inserted rows (`seed-demo` and export come in later tickets): all five keys
  came back with numbers, and no token gave 401.

## Tests
- `tests/test_metrics.py`: insert a small hand-made history (Answers, versions, events, Papers, exports,
  `llm_call`s) and assert each view's numbers; wrong or missing token → 401.

## Check
After `seed-demo` and one export: `curl -H "X-Admin-Token: $ADMIN_TOKEN" localhost:8000/admin/metrics` returns all
five metrics with numbers.

## Done when
- [x] Five metric views and the admin endpoint exist
- [x] Numbers match a hand-made history in tests
- [x] Committed: `T25: trial metrics`
