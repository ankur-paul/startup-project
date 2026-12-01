# T09 — Search: keyword and fuzzy, fused ranking, bank filters
**Status:** DONE
**Prereqs:** T05 · **Branch:** t09-search

## Goal
The Teacher searches the bank by keywords and fuzzy matches (including formulas and name variants), and the agent
gets the same ranked candidates. Part 1 of M2 (PLAN.md §7); T10 adds meaning search.

## Scope / files
Paths under `project/backend/`.
- `app/bank/search.py`:
  - `@dataclass class Candidate(question_id, score: float, legs: dict[str, int])` (rank per leg).
  - `async def search(session, teacher_id, query: str, limit=8, filters=None) -> list[Candidate]`: keyword leg
    (`websearch_to_tsquery('simple', q)` against `search_tsv`), trigram leg (`similarity(normalized_text,
    normalize(q))` over the GIN index, threshold 0.2), and a `vector_leg` hook that returns `[]` for now (T10 fills
    it). Fuse with reciprocal rank fusion (`k=60`), return the top `limit`. Skip deleted and merged Questions.
  - `async def trigram_similarity(session, a_question_id, normalized_text) -> float` for A13 (T15 uses it).
- `app/bank/service.py`: `TeacherBank.search(query, limit, filters)` and `AgentBank.search(query, limit)` that
  return Questions in fused order. Add both right after each class's `get_question`.
- `app/api/questions.py`: `GET /questions?q=` uses search when `q` is present, keeping the T05 filters.

## Details
- The search code never decides Match vs Similar Question (§7).
- Use the `simple` text-search config so chemical names aren't stemmed.
- Done as built: the trigram leg uses `word_similarity(normalize(q), normalized_text) ≥ 0.6` through the `%>`
  operator, not `similarity ≥ 0.2` (A22): whole-text `similarity` scored the two test queries 0.16 and 0.12 against
  their targets. `trigram_similarity` stays whole-text `similarity`, as A13 needs.
- Done as built: `QuestionFilters` and the live-Question conditions moved to `search.py` (`matching`, `live`) so
  the legs can filter; `service.py` re-exports `QuestionFilters`. Each leg ranks its top 50 before fusion.
  `GET /questions?q=` returns the top 50; a blank `q` lists everything as before. Keyword queries are AND
  (`websearch_to_tsquery`).

## Tests
- `tests/bank/test_search.py`: `t-butyl bromide` finds the `tert-butyl bromide` Question first; `\ce{CH3CH2Br}`
  finds the ethyl bromide Question; a keyword-only query works; filters combine with `q`; deleted and merged
  Questions never appear; RRF ordering on a hand-built example.

## Check
After `seed-demo`: `curl -b jar 'localhost:8000/questions?q=t-butyl%20bromide'` → the tert-butyl bromide Question
is first.

## Done when
- [x] Keyword and trigram legs fused with RRF, with a `vector_leg` hook returning `[]`
- [x] `GET /questions?q=` and `AgentBank.search` return fused results
- [x] Committed: `T09: keyword and fuzzy search`
