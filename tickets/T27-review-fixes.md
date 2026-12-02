# T27 — Review pass: chat bugs from the first real use
**Status:** DONE
**Prereqs:** — · **Branch:** t27-review-fixes

## Goal
Fix what broke when Ankur used the app as a Teacher, and the bugs a full review finds next to them.

## Scope / files
Reported:
1. Chat replies didn't render Markdown (bold, lists, `\ce{}` showed raw). Ankur's own fix (SSE `\r\n` line ends,
   `ChemText` on the reply) is the first commit.
2. Leaving a chat and coming back opens a new, empty chat instead of the one you were in.
3. Asked for "two PDFs", the agent wrote them with the code execution that `web_search_20260209` brings along,
   saved them to the Anthropic Files API, and told the Teacher they were attached. The app never shows those
   files, so there was nothing to download. The real output, the Paper from `build_paper`, exports Word files.

Plus whatever the review finds in the chat page, the agent and the other pages.

## Details
- Parallel review agents each own a slice and work in their own worktree off this branch; their branches merge
  back here.
- Done as built: a read-only review found the non-chat pages were coded against an early draft of the §8 contract
  (the MSW mocks hid it), so Papers, the Paper builder, Import and Change password failed against the real API.
  Fixed in this ticket, beyond the three reported bugs:
  - Frontend: `api.ts`/`types.ts` follow §8; `/files` proxied in dev; mocks are opt-in (`VITE_USE_MOCKS=true`);
    Paper builder saves in order and export waits for the save; version history order; Preview list markers.
  - Chat (`src/lib/chat.ts`, `chatStore.ts`): Chat reopens the last chat; a reply keeps streaming while you're on
    another page; Download on the paper card (shares `useExportPaper` with the builder); Retry only when the request
    never reached the server.
  - Backend: web search with `allowed_callers: ["direct"]`, so no sandbox and no files (A31); one turn at a time
    per chat (A32); chats replay their cards from stored tool calls (A33); `GET /tags`, `status=none`,
    `DELETE /answers/:id` (refused once exported, A34), `ownCheckedWork` on import results; `/files` checks the
    owner (A35); reaction arrows with conditions, `\Delta` and `\ce` inside `$…$` render in Word and Preview.
- Left for later: the agent eval wasn't rerun after the prompt change (it costs money). Old chat `8e07807d` still
  holds stored code execution blocks; whether the API accepts them now that code execution is off is unchecked.
  Word export reads `/files/uploads/<name>` in an Answer from disk without the owner check (needs a guessed name).

## Tests
- Frontend: unit tests for the SSE reader, `prepareChem` and the chat event reducer.
- Backend: agent tests for whatever changes in `app/agent/`.
- By hand in the browser: send a question, leave the chat and come back, ask for a paper as PDFs.

## Done when
- [x] The three reported bugs are fixed and checked in the browser
- [x] Review findings fixed or listed under Details as left for later
- [x] Backend tests, frontend build and lint pass
- [x] Committed: `T27: …`
