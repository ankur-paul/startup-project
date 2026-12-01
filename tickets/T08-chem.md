# T08 — chem.py: \ce{} to Pandoc Markdown and back
**Status:** TODO
**Prereqs:** T01 · **Branch:** t08-chem

## Goal
Chemistry written as `\ce{…}` turns into Pandoc Markdown that becomes real subscripts and superscripts in Word, and
Pandoc's output turns back into `\ce{}`. The exporter (T13) and the own-format reader (T14) both rely on it
(PLAN.md §9 step 3, §8 step 2).

## Scope / files
Paths under `project/backend/`.
- `app/papers/chem.py`:
  - `ce_to_pandoc(md: str) -> str`: rewrites every `\ce{…}` in a Markdown string. `H2SO4` → `H~2~SO~4~`; charges
    `SO4^2-` → `SO~4~^2−^`, `Na+` → `Na^+^`; `->` → `→`, `<=>` → `⇌`, `<-` → `←`; states `(aq)`, `(s)`, `(l)`, `(g)`
    unchanged; leading coefficients `2H2O` → `2H~2~O`; `^` after a species (gas) → `↑`, ` v ` (precipitate) → `↓`.
    Leaves `$…$` maths and everything outside `\ce{}` untouched.
  - `pandoc_to_ce(md: str) -> str`: the reverse for runs Pandoc produces from Word (`H~2~O` → `\ce{H2O}`), wrapping
    each maximal chemical-looking span in one `\ce{}`.
- `tests/papers/test_chem.py`.

## Details
- Use a small tokenizer rather than one big regex; nested braces inside `\ce{}` are allowed.
- The round trip must hold for every table case: `pandoc_to_ce(ce_to_pandoc(x)) == x` when `x` is a single
  `\ce{}` expression.

## Tests
- `tests/papers/test_chem.py`: a parametrised table of at least 25 `\ce{}` inputs → expected Pandoc Markdown
  (formulas, ions, coefficients, arrows, states, gas/precipitate), the same table reversed, text with `$…$` maths
  left alone, and a Pandoc → docx smoke test (`pypandoc.convert_text(..., 'docx')` then `python-docx` finds a run
  with `font.subscript` set).

## Check
`pytest tests/papers/test_chem.py -q` is green; `python -c "from app.papers.chem import ce_to_pandoc;
print(ce_to_pandoc(r'\ce{2H2 + O2 -> 2H2O}'))"` prints `2H~2~ + O~2~ → 2H~2~O`.

## Done when
- [ ] `ce_to_pandoc` and `pandoc_to_ce` pass the table in both directions
- [ ] A converted formula shows as a real subscript in a generated `.docx`
- [ ] Committed: `T08: chem conversion`
