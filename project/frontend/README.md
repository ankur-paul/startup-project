# Frontend: Chemistry Teaching Copilot

The web app for the Teacher, built from [`PLAN.md`](./PLAN.md). It runs fully against a mock backend
(MSW), so every screen works before the FastAPI backend exists.

## Run it

```bash
cd project/frontend
npm install
npm run dev          # http://localhost:5173
```

**Mock login:** `teacher@example.com` / `chemistry` (seeded in `src/mocks/seed.ts`).

| Command | What it does |
|---|---|
| `npm run dev` | Dev server with the mock backend |
| `npm run build` | Type-check and build to `dist/` |
| `npm run lint` | ESLint |
| `npm run check:contrast` | Checks every status/text colour pair meets WCAG AA in light and dark |

### Against the real backend

```bash
VITE_USE_MOCKS=false VITE_API_TARGET=http://localhost:8000 npm run dev
```

The app calls `/api/...`; Vite proxies that to the backend and strips `/api`. In production, serve the
built `dist/` and the API from one origin (backend PLAN §10).

### Mock data

The mock keeps its state in `localStorage`, so a reload keeps what you did.

- `?mock=reset` on any URL: back to the sample bank (and logged in)
- `?mock=empty` on any URL: an empty bank, to try the first-run path (Import → Review → Paper → Export)

The mock chat agent (`src/mocks/agent.ts`) is scripted so every SSE event can be exercised:

| Type in Chat | What happens |
|---|---|
| Any chemistry question | Saved to the bank, Unverified draft from "the web" |
| `Explain the SN1 mechanism of tert-butyl bromide with water` | Match prompt (Same / Different) |
| `Calculate the EMF of the cell Zn …` style question close to a Verified one | Derived Answer with **Compare** |
| `make it shorter` | Revises the last draft in place (an instruction: nothing saved) |
| `write it in the detailed style` | Another Answer Style for the same Question |
| `looks good, approve it` | Highlights the Approve button. **Never approves** |
| `Make a 6 question test on aldehydes` | Builds a Paper, shows a PaperSummaryCard |
| anything with `fail` in it | The stream breaks halfway, to test Retry |

## Layout

```
src/
  lib/         api client (fetch + SSE), types (PLAN §8), queries (TanStack Query), helpers
  components/  shared pieces from PLAN §4: StatusBadge, SourceChip, ChemText, AnswerCard,
               AnswerEditor, MatchPrompt, QuestionRow, Toast, EmptyState, ui/ primitives
  pages/       Chat, Review, Bank (+ Import dialog), Question, Papers, PaperBuilder, Settings, Login
  mocks/       MSW handlers, seed data, scripted agent, export/preview renderer
```

## How the trust rules (PLAN §6, ADR 0001) are kept

- The only calls that make an Answer Verified are `POST /answers/:id/approve` (the **Approve** button),
  `PUT /answers/:id` with `approve: true` (**Save & Approve**), the per-file tick at **Import**, and
  **Same question** on a MatchPrompt (which shows an existing Verified Answer). Each is fired by a click.
- `approval_requested` from chat only highlights and focuses the Approve button (`AnswerCard` `highlightApprove`).
- Approve is optimistic with a toast **Undo** (`/unapprove`); **Revoke** and **Delete** always use an in-app dialog.
- Every Answer shows a `StatusBadge` (colour + icon + word) in Chat, Review, Bank, the Paper builder and the Preview.
- No `window.alert` / `window.confirm` anywhere.

## Contract additions to agree with the backend

The app builds on PLAN §8. It needed these extras; they're implemented in the mock and should be
confirmed (or changed) with the backend developer:

| Addition | Why |
|---|---|
| `GET /papers` rows include `counts: { verified, unverified, usedUnreviewed, missing }` | Papers list shows "12 ✓ · 3 !" without loading every Question |
| `GET /papers/:id` includes `questions: Question[]` | The builder needs every Question and its Answers in one request |
| `PaperItem.customStyleName` | To choose a Custom Answer Style for a Paper item |
| `GET /conversations/:id` → `messages: { id, role, text, events[] }` | Stored turns are replayed through the same renderer as live SSE events |
| `match_candidate` event carries `newQuestionBody` | So the MatchPrompt can show the new wording next to the stored one |
| `POST /match-decisions` with `conversationId` streams SSE; without it returns `204` | Chat vs Review use of the same endpoint (backend PLAN §6.4) |
| `answer` event `references` = Question ids | For the "Based on 2 of your answers" links |
| `POST /questions/:id/answers` takes `approve` with a Teacher-written `body` | Save & Approve vs Save as Unverified for a brand-new Answer |
| `GET /answers/:id`, `DELETE /answers/:id` | Compare panel (load the original) and ⋯ → Delete |
| `GET /tags` → `{ chapters, topics }` | Options for the Bank filter panel |
| `POST /me/password` | Settings → Change password |
| `ImportJob.progress` (0–100) and `ImportJob.state` | Per-file progress bar during Import |
| `409` from `POST /papers/:id/export` includes `unverified` | Same list as export-check, in case it changed between the two calls |

The mock writes `.doc` (Word-readable HTML) for exports; the real backend returns `.docx` from Pandoc.
