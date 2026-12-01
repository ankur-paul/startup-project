# T12 — Image uploads
**Status:** DONE
**Prereqs:** T03 · **Branch:** t12-uploads

## Goal
The editor can attach an image (for example a ChemDraw PNG) to an Answer and gets a URL to put in the Markdown
(frontend §8 `POST /uploads/images`).

## Scope / files
Paths under `project/backend/`.
- `app/api/uploads.py`: `POST /uploads/images` (multipart, field `file`): accept `image/png`, `image/jpeg`,
  `image/gif`, `image/webp` checked by magic bytes (not only the header), max 10 MB; save as
  `storage_path("uploads", f"{uuid}.{ext}")`, write an `upload` row, return `{ "url": file_url(...) }`.
- Errors: 415 `bad_image_type`, 413 `too_large`, with plain messages.

## Details
- Serving is already done by `GET /files/uploads/{name}` (T03).
- T13 resolves `/files/uploads/...` links in Markdown to disk paths when exporting.
- Done as built: the type comes from the magic bytes alone; the declared content type and file name are
  ignored, so a PNG sent as `image/jpeg` is stored as `.png`. JPEGs are saved as `.jpg`. Success is 200.

## Tests
- `tests/api/test_uploads.py`: a PNG uploads and is served back; a `.txt` renamed to `.png` → 415; 11 MB → 413.

## Check
`curl -b jar -F file=@structure.png localhost:8000/uploads/images` → `{"url":"/files/uploads/<id>.png"}`;
`curl -b jar localhost:8000/files/uploads/<id>.png -o out.png` returns the same file.

## Done when
- [x] Upload validates type and size and returns a working URL
- [x] Committed: `T12: image uploads`
