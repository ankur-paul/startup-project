# T22 — Web search with sources and preferred sites
**Status:** DONE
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
- Done as built: the preferred sites note goes **after** the Teacher's new message, not before it. The API takes a
  mid-conversation system message only after a user message (never as `messages[0]` or right after an assistant
  reply), so "before" would 400. If the stored history doesn't end on a user message (e.g. after a Match
  decision's system message), the note waits for the next turn. Clearing the list writes a "none." note; a
  conversation that never had sites gets no note.
- Done as built: the web search tool is added in `run_turn` (`tools=[*build_tools(ctx), web_search_tool()]`), not
  in `request_params()` (which leaves out `tools`) or `build_tools` (whose tests expect only our tool functions).
- Done as built: `code_execution` also shows "Searching the web…". `web_search_20260209` filters results by running
  code on the server, and in the live check the model searched from that code as well as directly; we don't
  declare code execution ourselves.
- Live check (2026-12-01, real key, test DB rolled back): sites `["chem.libretexts.org"]`, the HOCl pKa question →
  "Searching the web…", an `answer` with `source: "web"` and two chem.libretexts.org `webSources`; repeat requests
  read 9–21k tokens from the cache.

## Tests
- `tests/agent/test_web_search.py`: the request includes the web search tool with `max_uses`; a scripted
  `server_tool_use` produces the status event; changing settings appends exactly one system message, and an
  unchanged setting appends none.

## Check
With a real key, set preferred sites to `["chem.libretexts.org"]`, then ask "What is the pKa of hypochlorous acid
at 25 °C, with a source?" → a status line "Searching the web…", an `answer` with `source: "web"` and `webSources`
pointing at real pages.

## Done when
- [x] Web search runs with a per-turn limit and a status event
- [x] Preferred sites go in as a system message only when they change
- [x] Web drafts carry their sources
- [x] Committed: `T22: web search and preferred sites`
