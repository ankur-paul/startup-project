# T31 — Quieter Verified badge
**Status:** DONE
**Prereqs:** — · **Branch:** t31-quiet-verified-badge

## Goal
Most Answers are Verified, so the Bank's right edge is a column of green pills, and the few that need work don't
stand out. After this ticket, Verified is the quiet badge: green icon and word, no fill. The other three statuses keep
their filled pills.

This is part of the Bank cleanup (T29 → T32, with T30 and T31 beside them). The spec is in
`project/frontend/PLAN.md` §4 (StatusBadge) and `project/backend/ASSUMPTIONS.md` A37.

## Scope / files
- `src/components/StatusBadge.tsx`: the `verified` entry in `STATUS_META` drops `bg-verified-bg`. Keep the same
  height and the icon and word, but drop the left padding, so the word lines up where a filled pill's text would.
  This changes every `StatusBadge` at once (Bank, Question page, AnswerCard, Review, Paper builder, export dialog,
  MatchPrompt), which is the intent.
- `scripts/check-contrast.mjs`: add `['verified-fg', 'bg']` and `['verified-fg', 'surface-2']` (it already checks
  `verified-fg` on `surface`). If a pair fails in either theme, darken (light) or lighten (dark) `--verified-fg` in
  `src/index.css` until it passes.
- Leave `--verified-bg` in place: other components may still use it (check with grep before removing anything).

## Details
- Don't change the badge's text or icon. Colour, icon and word together are PLAN §2 rule 3.
- Check AnswerCard and the Paper builder rows, where the badge sits on `surface` or a hover colour, in both themes.
- Done as built: `--verified-fg` already passes on `bg` and `surface-2` in both themes (light 5.73 and 5.38,
  dark 10.25 and 8.61), so `src/index.css` is unchanged. Checked against the real API rather than mock mode: the
  browser used for the check couldn't register MSW's service worker.

## Tests
- `npm run check:contrast` passes with the new pairs.
- Manual: see Check.

## Check
`npm run dev:mock`, in light and dark (account menu → theme): Bank, a Question page and a Paper show Verified as green
text and icon with no fill; Unverified, Used Unreviewed and Needs an answer are unchanged.

## Done when
- [x] The Verified badge has no fill everywhere; the other three are unchanged
- [x] `check:contrast` checks `verified-fg` on `bg`, `surface` and `surface-2`, and passes in both themes
- [x] Frontend build, lint and tests pass
- [x] Committed: `T31: quieter Verified badge`
