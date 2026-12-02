# T27 — Review pass: chat bugs from the first real use
**Status:** IN PROGRESS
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

## Tests
- Frontend: unit tests for the SSE reader, `prepareChem` and the chat event reducer.
- Backend: agent tests for whatever changes in `app/agent/`.
- By hand in the browser: send a question, leave the chat and come back, ask for a paper as PDFs.

## Done when
- [ ] The three reported bugs are fixed and checked in the browser
- [ ] Review findings fixed or listed under Details as left for later
- [ ] Backend tests, frontend build and lint pass
- [ ] Committed: `T27: …`
