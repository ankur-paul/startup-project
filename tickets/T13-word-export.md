# T13 — Word template, export and preview
**Status:** DONE
**Prereqs:** T08, T11 · **Branch:** t13-word-export

## Goal
The Teacher exports a Paper as two Word files (Question Paper and Answer Key) in our own template, with real
subscripts. Exporting Unverified Answers needs explicit consent and marks them Used Unreviewed. Preview shows the
same content as HTML. Closes M3 (PLAN.md §9).

## Scope / files
Paths under `project/backend/app/papers/`.
- `template/make_reference.py`: builds `template/reference.docx` from Pandoc's default
  (`pandoc -o ref.docx --print-default-data-file reference.docx`) and sets styles with `python-docx`: one serif
  body font, heading sizes, generous margins, and paragraph styles `CC Question`, `CC Answer`, `CC Answer Style`.
  Commit both the script and the generated `reference.docx`.
- `docx_export.py`:
  - `build_markdown(items, kind: Literal["questions", "answer_key"]) -> str`: numbered Questions; for the Answer Key,
    each Question followed by its Answer. Runs `chem.ce_to_pandoc`. Rewrites `/files/uploads/x.png` links to disk
    paths.
  - `render_docx(md, out_path, paper_title)`: Pandoc `md → docx` with `--reference-doc`, then `python-docx`
    post-processing: custom document property `cc-format=1`, `CC Question` / `CC Answer` / `CC Answer Style`
    styles on the right paragraphs (mark blocks with Pandoc custom-style divs `::: {custom-style="CC Question"}`),
    header (`CENTRE_NAME` setting + Paper title) and footer page numbers.
  - `render_html(md) -> str` for preview.
- `service.py`: `export(action_or_none, paper_id, accept_unverified: bool) -> ExportResponse` following §9 steps
  1–6: 409 `unverified_items` with the list when needed; both files under `storage_path("exports", …)`;
  `verification.apply(..., export_unreviewed)` for each exported Unverified Answer, all in one transaction; a
  `paper_export` row with `items` (answer_id, answer_version_id, status at export). `preview(paper_id)` →
  `{questionPaperHtml, answerKeyHtml}`.
- `app/api/papers.py`: `POST /papers/{id}/export`, `GET /papers/{id}/preview`. Add them after `export-check`.

## Details
- Pandoc runs in `asyncio.to_thread` (A8). Maths in `$…$` is left to Pandoc (Word equations).
- The custom-style divs are the contract the own-format reader (T14) relies on. Write the paragraph-style layout in
  the module docstring so T14 can follow it.
- Done as built:
  - The 409 `unverified_items` carries only code and message ("N Questions in this Paper don't have a Verified
    Answer yet."), as T02 decided; the UI gets the list from `export-check`. It fires for the same items
    `export-check` lists, so a missing Answer counts too. With the flag, such a Question goes out alone: no Answer
    Style or Answer paragraph in the Answer Key.
  - `cc-format=1` is set by Pandoc (`--metadata`), which writes unknown metadata to `docProps/custom.xml`;
    `python-docx` 1.2 has no custom-property API. `read_cc_format(path)` reads it back for T14.
  - `PaperService.export(paper_id, accept_unverified)` takes no action: `export_unreviewed` is a system event.
    `render_docx` also takes `kind` for the Subtitle ("Question Paper" / "Answer Key"); `build_markdown` takes
    `local_images` (off for the Preview, which keeps `/files/uploads/…` URLs).
  - Post-processing restyles every paragraph after the first `CC …` one to its block's style (Pandoc gives list
    items `Compact`); what follows an Answer Style paragraph is always `CC Answer`, even an Answer that starts with
    a list. List items keep Word numbering. Layout and `STYLE_LABELS` are in the `docx_export.py` docstring.
  - Markdown is `markdown-raw_html-raw_attribute-raw_tex-implicit_figures`: no raw HTML in the Preview, and no
    caption paragraph from an image's alt text (T14 would read it as Answer text). Only uploaded images are read
    from disk; any other image becomes a link, so Pandoc never fetches a URL.
  - Files are `exports/<title-slug>-<8 hex>-questions.docx` and `…-answer-key.docx`; `paper_export` stores those
    names. Items record `status` as it was when the Answer went out (`unverified`, not `used_unreviewed`), which
    the T25 reuse view reads.
  - Template: Cambria 11.5 pt, A4, 2.5 cm margins, black headings; header has `CENTRE_NAME` left and the title
    right, footer "Page N of M".
  - Check run on the dev bank with an API container on port 8013: 409, then two URLs; LibreOffice shows numbered
    Questions, subscripts and the header; the step-by-step Answer became `used_unreviewed`.

## Tests
- `tests/papers/test_export.py`: all Verified → both files exist and open in `python-docx`; the Question Paper has
  no Answer text; the Answer Key has every Answer; `cc-format` property set; styles applied; Unverified without the
  flag → 409 with the list; with the flag → statuses become `used_unreviewed`, events written, `paper_export`
  recorded; a formula comes out as a subscript run; an uploaded image is embedded.
- `tests/papers/test_preview.py`: preview HTML contains `<sub>`.

## Check
After `seed-demo`, build a Paper with one Unverified item: `POST /papers/<id>/export {"acceptUnverified":false}` →
409 listing it; with `true` → two URLs; download both and open them in LibreOffice or Word: numbered Questions,
subscripts, header with the centre name; that Answer is now `used_unreviewed`.

## Done when
- [x] `reference.docx` and its generator script are committed
- [x] Export makes both files, enforces the 409, and marks Used Unreviewed in one transaction
- [x] Preview returns HTML for both documents
- [x] Committed: `T13: word export and preview`
