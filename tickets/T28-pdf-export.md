# T28 — Export a Paper as PDF
**Status:** IN PROGRESS
**Prereqs:** T27 · **Branch:** t28-pdf-export

## Goal
The Teacher asked the chat for "two PDFs". Export gives Word files only, so a Teacher who wants PDFs has to open
each file in Word and save it again. Let Export give PDFs too.

## Scope / files
- `project/backend/Dockerfile`: LibreOffice Writer (headless) and fonts. T26's `Dockerfile.prod` needs the same.
- `app/papers/pdf.py`: convert the two Word files to PDF with `soffice --headless --convert-to pdf`, one process
  per export, its own profile directory so two exports at once don't share one.
- `POST /papers/:id/export` takes `format: "docx" | "pdf"` (default `docx`). The PDFs are made from the same Word
  files, so they look the same. `paper_export` records the files that went out.
- Frontend: Export (Paper builder) and Download (chat paper card) ask for Word or PDF.
- The agent prompt: PDFs come from Export too.

## Details
- The PDF is the Word file converted, not a second renderer, so chemistry, equations and the CC styles match.
- A failed conversion is a 500 with a plain message, nothing recorded, no files left behind.

## Tests
- Unit: the converter's command and error handling (soffice faked).
- Integration, skipped when `soffice` isn't installed: export a Paper with `\ce{}`, an arrow with a condition and
  maths as PDF; the files are PDFs and their text has the Question.
- By hand: open both PDFs and check chemistry and equations render.

## Done when
- [ ] Export as PDF works from the Paper builder and from the chat paper card
- [ ] Tests pass; frontend build, lint and tests pass
- [ ] Committed: `T28: …`
