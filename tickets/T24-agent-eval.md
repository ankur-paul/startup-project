# T24 — Agent eval and effort decision
**Status:** IN PROGRESS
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

## Tests
- manual: see Check. `tests/test_eval_cases.py` only validates that `cases.yaml` parses and every case has
  expectations.

## Check
`python -m evals.run --effort medium` and `--effort high` each print a table; at least 90% pass on the chosen
effort; the decision and both scores are written to PLAN.md §13.

## Done when
- [ ] 20–30 eval cases including planted Match and Similar cases
- [ ] `evals.run` prints pass/fail and cost and saves results
- [ ] Effort decided and recorded in PLAN.md §13 and ASSUMPTIONS.md A3
- [ ] Committed: `T24: agent eval and effort decision`
