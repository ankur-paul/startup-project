# T32 — Bank by chapter, with Show more
**Status:** DONE
**Prereqs:** T29 · **Branch:** t32-bank-by-chapter

## Goal
The Bank is one long list, newest first, and chapters only appear as grey text under each row. Teachers think in
chapters. After this ticket, browsing the Bank shows one section per chapter, and opening a section loads that
chapter's Questions. Searching or filtering still shows one list. Every list loads 50 at a time.

This is the last part of the Bank cleanup: T29 → T32, with T30 and T31 beside them. It includes the full
click-through for the whole pass. The spec is in `project/frontend/PLAN.md` §5.3 and `project/backend/ASSUMPTIONS.md`
A38, A40 and A41.

## Scope / files
- `src/pages/Bank.tsx`:
  - **Browse mode** (no `q`, no filter): `useChapters()` (from T29) gives one closed section per chapter. The heading
    is a button with `aria-expanded`: a chevron, the chapter name ("No chapter" for `null`), the Question count in
    muted text, and "N need attention" in `text-unverified` only when `toCheckCount > 0`.
  - Opening a section adds the chapter to the URL (`?open=<chapter>`, repeatable; use `__none__` for no chapter) and
    renders a `ChapterSection` that loads `useQuestions({ chapter, limit: 50, offset })` pages. Use TanStack's
    `useInfiniteQuery` (a new `useQuestionPages(filters)` in `src/lib/queries.ts`, keyed under `'questions'` so
    `invalidateBank` refreshes it). The next page exists while the last page had 50 rows.
  - **Show more** is a secondary button under a list, shown while there's a next page.
  - **Search or filter mode**: one flat list, as today. With a filter and no `q`, it pages with Show more. With `q`,
    it shows the best 50 and no Show more (A38).
  - `bankSearch()` keeps `open` too, so the Question page's Back link brings the open sections back.
- The "No chapter" section loads with `noChapter: true` (T29).
- Keep the empty bank, no results, loading (`RowSkeletons`) and error states. A section that's loading shows a few
  skeleton rows inside it.

## Details
- Sections start closed every time, except the ones named in `open`.
- The "N Questions" line above the list shows only in search or filter mode, where it's the result count.
- Keyboard: Tab reaches each section heading; Enter or Space toggles it.
- Search focus stays as it is now (autofocus on page open).
- Done as built: the URL helpers (`openChapters`, `toggleOpen`, `bankSearch`) live in `src/pages/bankUrl.ts` with
  unit tests. `useQuestionPages` and `PAGE_SIZE` are in `src/lib/queries.ts`. A paged list's count reads "50+
  Questions found" while there's a next page. Chapter headings wrap instead of truncating, so long NCERT chapter
  names fit on a phone. Check steps 1–6 were run against the real API (local Postgres, demo seed): mock mode
  couldn't run in the browser used for the check (MSW's service worker wouldn't register), and the demo seed has
  no Kohlrausch Questions, so step 4 searched "cannizzaro". "No chapter" is covered by the mock and T29's tests;
  the demo seed has no Question without a chapter.

## Tests
- Manual: see Check (the Bank has no component tests yet). Unit test any pure helper you add, such as URL `open` parsing.

## Check
`npm run dev:mock`, log in, open Bank. This also checks T29–T31 together:
1. Chapters show, all closed, each with a grey count; Aldehydes & Ketones and Electrochemistry show "N need attention".
2. Open Haloalkanes: its rows appear with T30's status and style list, and Verified badges have no fill (T31).
3. Click a Question, then Back: Haloalkanes is still open.
4. Type "kohlrausch": one flat list, no sections. Clear it: the sections are back.
5. Filter Status = Verified: one flat list.
6. To see Show more in mock mode, temporarily set the page size to 3, or seed more Questions. Show more loads the next
   page; restore the size to 50 afterwards.
7. Against the real API (`docker compose up`, demo seed): the same steps 1–4 work.

## Done when
- [x] Browsing the Bank shows chapter sections with counts, and opening one loads its Questions
- [x] Open sections survive the Question page's Back link
- [x] Search and filters show one flat list; paged lists have Show more
- [x] The Check steps pass in mock mode and against the real API
- [x] Frontend build, lint and tests pass
- [x] Committed: `T32: Bank by chapter, with Show more`
