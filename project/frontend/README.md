# Frontend: Chemistry Teaching Copilot

The web app for the Teacher, built from [`PLAN.md`](./PLAN.md). It talks to the FastAPI backend in
`../backend`. A mock backend (MSW) can stand in for it, but only when you ask for it.

## Run it

```bash
cd project/frontend
npm install
npm run dev          # http://localhost:5173, against the backend on http://localhost:8000
npm run dev:mock     # the same, against the mock backend
```

**Mock login:** `teacher@example.com` / `chemistry` (seeded in `src/mocks/seed.ts`).

| Command | What it does |
|---|---|
| `npm run dev` | Dev server against the real backend |
| `npm run dev:mock` | Dev server with the mock backend (`VITE_USE_MOCKS=true`, from `.env.mock`) |
| `npm run build` | Type-check and build to `dist/` |
| `npm run lint` | ESLint |
| `npm run check:contrast` | Checks every status/text colour pair meets WCAG AA in light and dark |

### Against the real backend

```bash
npm run dev                                          # backend on http://localhost:8000
VITE_API_TARGET=http://other-host:8000 npm run dev   # backend somewhere else
```

The mocks run only when `VITE_USE_MOCKS=true`; any other value, or none, means the real API, so a
production build never runs on fake data.

The app calls `/api/...`; Vite proxies that to the backend and strips `/api`. File URLs the API returns
(exported Word files, uploaded images) are `/files/...` at the root, and Vite proxies those unchanged.
In production, serve the built `dist/` and the API from one origin (backend PLAN §10) the same way:
`/api/*` to the backend without the prefix, `/files/*` to the backend as it is.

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

## API contract

`src/lib/types.ts` and `src/lib/api.ts` follow PLAN §8, which the backend implements
(`../backend/app/api/schemas.py`). The mock in `src/mocks/` answers in the same shapes; change all three
together. Paper pages load each Question with `GET /questions/:id` (the same query the Question page
uses), since `GET /papers/:id` returns only the items.

The mock writes `.doc` (Word-readable HTML) for exports; the real backend returns `.docx` from Pandoc.
