# T30 — Bank rows show what needs doing
**Status:** DONE
**Prereqs:** — · **Branch:** t30-bank-rows

## Goal
A Bank row shows the *best* status among its Answers. "Explain the SN1 mechanism of tert-butyl bromide with water"
shows ✓ Verified, but its Short Answer is Unverified, and the Bank gives no sign of it. Duplicates that Review
already flagged ("State Kohlrausch law." and "State Kohlrausch's law of independent migration of ions.") look like two
ordinary rows. After this ticket, a row tells the Teacher what needs doing.

This is part of the Bank cleanup (T29 → T32, with T30 and T31 beside them). The spec is in
`project/frontend/PLAN.md` §4 (QuestionRow) and `project/backend/ASSUMPTIONS.md` A36.

## Scope / files
Frontend only:
- `src/lib/utils.ts`: replace `bestStatus` with `attentionStatus(q: Pick<Question, 'answers'>): DisplayStatus`.
  The order is `used_unreviewed`, then `unverified`, then `verified`; `none` only when there are no Answers. Change
  `STATUS_RANK` or add a new rank; `bestStatus` has no other users (check with grep).
- `src/components/QuestionRow.tsx`:
  - The badge uses `attentionStatus`.
  - The meta line is the chapter · each Answer Style with its `StatusIcon` (from `StatusBadge.tsx`), e.g.
    `Haloalkanes · Step-by-step ✓ · Short !`. Built-in styles go in `BUILT_IN_STYLES` order, then custom ones by
    name, using `styleLabel` for the text. Show at most three, then `+N`. Drop "N answers".
  - Possible duplicate: the row calls `useReview()` (cached already for the sidebar count). When the Question is the
    `newQuestion` or `candidate` of a pending `PossibleDuplicate`, add a small "Possible duplicate" link to
    `/review?item=d:<duplicate id>` on the meta line, in muted text with the Unverified colour on hover. The link
    sits inside a row that is itself a link, so keep it a sibling of the row link (put it in the `trailing` slot, or
    restructure), not a nested `<a>`.
- Don't touch `src/pages/Bank.tsx`. T32 rewrites it, and the row has to work without changes there.

## Details
- Every case keeps colour, icon and word. The style list uses icons with the status word for screen readers only, as
  the Question page's style tabs already do.
- A Question with no Answers shows no style list, just the chapter and the "Needs an answer" badge.
- When `useReview` hasn't loaded or fails, rows show no duplicate marker. They mustn't wait for it or show an error.
- Done as built: styles follow `BUILT_IN_STYLES` order as Scope says, so the SN1 row reads `Short ! · Step-by-step ✓`
  (the Check's example has them the other way round). `sortByStyle` in `utils.ts` does the ordering. The row link
  is stretched over the row with `::after`, and the duplicate link sits above it, so the two links are siblings.
  `QuestionRow.test.tsx` renders rows for the style list, `+N`, no Answers and the duplicate link. Checked against
  the mock seed in a test and against the real API in the browser; mock mode itself couldn't run there (MSW's
  service worker wouldn't register).

## Tests
- `src/lib/utils.test.ts` (new): `attentionStatus` for no Answers, all Verified, Verified + Unverified, Verified +
  Used Unreviewed, and Unverified + Used Unreviewed.
- Manual: see Check.

## Check
`npm run dev:mock`, log in with the demo account, open Bank:
- The "Explain the SN1 mechanism…" row shows **! Unverified** and `Step-by-step ✓ · Short !`.
- Both Kohlrausch rows and both SN1 t-butyl rows show "Possible duplicate"; clicking one opens Review on that pair.
- Questions with only Verified Answers still show ✓ Verified.

## Done when
- [x] Bank rows show the status that most needs attention, and each style with its icon
- [x] Rows in a pending Possible Duplicate link to it in Review
- [x] `attentionStatus` unit tests pass; frontend build, lint and tests pass
- [x] Committed: `T30: Bank rows show the status that needs attention, styles and duplicates`
