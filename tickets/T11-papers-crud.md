# T11 — Papers CRUD and export check
**Status:** DONE
**Prereqs:** T05 · **Branch:** t11-papers-crud

## Goal
The Teacher can create, rename, fill, reorder and delete Papers, and see which items aren't Verified before export.
Part 1 of M3 (PLAN.md §9).

## Scope / files
Paths under `project/backend/`.
- `app/papers/service.py`: `PaperService(session, teacher_id)` with `list()`, `create(title, items=())`, `get(id)`,
  `replace(id, title, items)` (full item list, positions rewritten), `delete(id)`,
  `export_check(id) -> list[PaperItem]` (items whose Answer in the chosen style is missing or not `verified`),
  and `resolve_items(id)` returning each item with its current Answer (looked up by style at call time, §4).
- `app/api/papers.py`: `GET /papers` (with counts for the list's "12 ✓ · 3 !" summary: add
  `verifiedCount`/`unverifiedCount`/`missingCount` to the list item schema in `app/api/schemas.py`),
  `POST /papers`, `GET /papers/{id}`, `PUT /papers/{id}`, `DELETE /papers/{id}`, `GET /papers/{id}/export-check`.
- `app/api/schemas.py`: add the list-item counts above (Scope allows this one schema change) and mirror them in
  `../frontend/PLAN.md` §8.

## Details
- `PaperItem.answerId` in responses is the current Answer for that style, if any.
- A Question added twice to the same Paper is refused (409 `duplicate_item`).
- Done as built: a Question counts as a duplicate whatever its style (same Question, two styles is still 409).
- Done as built: on `PUT`, a Question already in the Paper may stay even if it was deleted from the bank since, so
  reordering never fails on it; a newly added Question must be live (404 `not_found` otherwise).
- Done as built: export-check items carry `answerId` when an Answer exists in that style, so the UI can open it.
  A blank title is 422 `validation_error`. `GET /papers` is newest-changed first; `PUT` bumps `updatedAt`.
- Done as built: `PaperService.items(id)` returns the ordered items; `list()` counts in one SQL query.

## Tests
- `tests/api/test_papers.py`: create, reorder via PUT, delete; export-check lists an Unverified item and a missing
  style; a Revoke after adding makes the item appear in export-check (lookup is by style at call time).

## Check
After `seed-demo`: `POST /papers {"title":"Haloalkanes test","items":[…3 items…]}` → `PUT` with a new order →
`GET /papers/<id>/export-check` lists the Unverified ones.

## Done when
- [x] Papers CRUD and reorder work in the §8 shapes
- [x] Export check lists Unverified and missing items
- [x] Committed: `T11: papers CRUD and export check`
