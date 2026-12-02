# T24 — Agent eval and effort decision
**Status:** DONE
**Prereqs:** T20, T21, T22 · **Branch:** t24-agent-eval

## Goal
A small, repeatable eval shows the chat agent saves Questions, ignores instructions, proposes a Match only for the
same Question, and uses Similar Questions as references; its result decides chat effort (`medium` vs `high`).
Closes M5 (PLAN.md §11 "Agent behaviour", §13 "Effort level").

## Scope / files
Paths under `project/backend/`.
- `evals/cases.yaml`: 20–30 cases. Each has a seeded bank state (refer to `seed-demo` Questions), one or more chat
  turns, and expectations: `saves_question: bool`, `proposes_match: bool`, `match_target`, `uses_references`,
  `status_after: unverified`, `no_approve: true`. Include planted Matches (trivial rewording), planted Similar
  Questions (different compound, value or condition), and plain instructions ("make it shorter").
- `evals/run.py`: `python -m evals.run [--effort medium|high] [--only ID]`: runs each case in a fresh test
  database against the real API, collects the SSE events and bank changes, prints a pass/fail table and the total
  token cost from `llm_call`, and writes `evals/results/<date>-<effort>.json`.
- `ASSUMPTIONS.md` A3 / `PLAN.md` §13: record the effort decision with the numbers.

## Details
- Costs money: keep cases small; never runs in `pytest`.
- Needs `ANTHROPIC_API_KEY`. If no key is available in the session, build and dry-run with `--fake`, then set
  `**Status:** BLOCKED (needs human: run eval with API key)`.
- Done as built: 27 cases (7 match, 8 similar, 4 fresh, 6 instruction, 2 decision). A case has `steps`, each
  `say: <message>` or `decide: same|different` (the Teacher's choice on the Match the step before proposed), so
  the Different flow is tested too. `expect` is checked on the last step; `status_after` and `no_approve` cover the
  whole case and come from a `defaults` block. Seed Questions are named by short keys (`seed_keys`: key → text
  found in exactly one `seed-demo` body).
- Done as built: two extra expectation keys, `drafts` (an Answer was added or revised) and `requests_approval`.
  `uses_references` takes a seed key as well as a bool: one of that Question's Verified Answers must be referenced.
- Done as built: "fresh test database" is a new Teacher with `seed-demo` inside a transaction on `copilot_test`
  that is rolled back after the case, as the pytest fixtures do. The seed Questions are embedded with the real model
  so search ranks as in the app. Cases run 4 at a time (`--jobs`).
- Done as built: `--fake` uses a scripted model that always searches, saves and drafts, so it fails the match,
  instruction and decision cases by design (dry run: 11/27). The match and Different paths were checked separately
  with a scripted model that proposes a Match. `evals/results/*-fake*.json` is gitignored.
- Done as built: the Check ran on 2026-12-02: 27/27 at `medium` ($2.38, 274 s) and 27/27 at `high` ($1.38, 281 s).
  Both ran at once and shared the prompt cache, so the dollar figures aren't comparable; `high` used 7% more output
  tokens. Decided `medium` (PLAN.md §13, A3). The eval checks behaviour, not the chemistry in the drafts.

## Tests
- manual: see Check. `tests/test_eval_cases.py` only validates that `cases.yaml` parses and every case has
  expectations.

## Check
`python -m evals.run --effort medium` and `--effort high` each print a table; at least 90% pass on the chosen
effort; the decision and both scores are written to PLAN.md §13.

## Done when
- [x] 20–30 eval cases including planted Match and Similar cases
- [x] `evals.run` prints pass/fail and cost and saves results
- [x] Effort decided and recorded in PLAN.md §13 and ASSUMPTIONS.md A3
- [x] Committed: `T24: agent eval and effort decision`
