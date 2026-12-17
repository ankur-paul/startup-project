# Chemistry Teaching Copilot

**What it is:** A web app that helps a chemistry teacher draft answers with AI and build assignments and exam papers, while making sure every answer students see is one the teacher has checked and written in their own words.

**Who it's for:** A teacher who runs a chemistry coaching centre and currently uses Gemini and Word. AI answers there are often wrong, and the teacher wants every file to read as their own work (see [`interviews/chem-caoching.md`](interviews/chem-caoching.md)).

## How it works

- The teacher asks chemistry questions in a **chat**. The AI drafts answers using the web and the teacher's earlier answers.
- Every question and answer is saved to the teacher's **Answer Bank**, which also fills up from the teacher's past Word files (**Import**).
- Every answer has a status: **Verified**, **Unverified**, or **Used Unreviewed**. Only the teacher can make an answer Verified, by clicking Approve. The AI never can ([ADR 0001](docs/adr/0001-only-the-teacher-verifies.md)).
- The teacher builds **Papers** (assignments, tests, worksheets) from the bank and exports a Question Paper and an Answer Key as Word files. The app warns before any unchecked answer goes out.

The words used across the product and code are defined in [`GLOSSARY.md`](GLOSSARY.md).

## Status

| Part | Where | State |
|---|---|---|
| Frontend | [`project/frontend/`](project/frontend/) | v1 built, runs against a mock backend |
| Backend | [`project/backend/`](project/backend/) | Planned ([`PLAN.md`](project/backend/PLAN.md)), not started |
| Connecting the two | — | After the API contract is agreed (see the frontend README) |

## Run the frontend

```bash
cd project/frontend
npm install
npm run dev
```

Then open http://localhost:5173. It uses mock data, so no backend is needed. The demo login and the chat phrases to try are in [`project/frontend/README.md`](project/frontend/README.md).

## Repository layout

| Path | What's there |
|---|---|
| [`GLOSSARY.md`](GLOSSARY.md) | Product terms: Answer Bank, Question, Answer, Verified, Paper… |
| [`docs/adr/`](docs/adr/) | Design decisions and why they were made |
| [`project/frontend/`](project/frontend/) | Web app (React, TypeScript, Vite) and its [build plan](project/frontend/PLAN.md) |
| [`project/backend/`](project/backend/) | Backend build plan (Python, FastAPI, Postgres, Claude API) |
| [`interviews/`](interviews/) | Notes from conversations with teachers |
| [`presentation/`](presentation/) | Final showcase slides: [PDF](presentation/showcase.pdf) and [PowerPoint](presentation/showcase.pptx) with speaker notes |

### Course steps

| Path | Step | What goes there |
|---|---|---|
| `ideas.md` | 1 | ideas from today |
| `interviews/` | 2 | one file per conversation |
| `proposal.md` | 2 | the idea you'll build |
| `prototype/` | 3 | your code (the app itself lives in `project/`) |
| `feedback.md` | 4 | what owners said |
| `demo.md` | 5 | link to your demo video |
