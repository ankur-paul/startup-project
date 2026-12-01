# T22 — Web search with sources and preferred sites
**Status:** IN PROGRESS
**Prereqs:** T19 · **Branch:** t22-web-search

## Goal
When the bank doesn't cover a Question, the agent searches the web (the Teacher's preferred websites first) and the
draft shows its sources. Part 5 of M5 (PLAN.md §6.1, §6.3, §6.6).

## Scope / files
Paths under `project/backend/app/agent/`.
- `runner.py`:
  - In `request_params()`, add the server tool `{"type": "web_search_20260209", "name": "web_search",
    "max_uses": settings.WEB_SEARCH_MAX_USES}` after the bank tools (tools → system → messages order stays fixed).
  - Emit `StatusEvent("Searching the web…")` when a `server_tool_use` block for `web_search` starts streaming.
  - In history building (`history.load` call site in `run_turn`): if the Teacher's `preferred_sites` differ from
    the last ones written to this conversation, append a `system` message "The Teacher's preferred websites: …
    Search these first with `site:`." before the user message (§6.3: not in the system prompt, so the cache
    holds).
- `tools.py`: no change; `add_draft_answer` already takes `web_sources` and `source="web"`.

## Details
- T20 adds `run_after_decision` at the end of `runner.py` at the same time; keep this ticket's edits inside
  `request_params()` and `run_turn`.

## Tests
- `tests/agent/test_web_search.py`: the request includes the web search tool with `max_uses`; a scripted
  `server_tool_use` produces the status event; changing settings appends exactly one system message, and an
  unchanged setting appends none.

## Check
With a real key, set preferred sites to `["chem.libretexts.org"]`, then ask "What is the pKa of hypochlorous acid
at 25 °C, with a source?" → a status line "Searching the web…", an `answer` with `source: "web"` and `webSources`
pointing at real pages.

## Done when
- [ ] Web search runs with a per-turn limit and a status event
- [ ] Preferred sites go in as a system message only when they change
- [ ] Web drafts carry their sources
- [ ] Committed: `T22: web search and preferred sites`
