"""What an imported file must pass before anything parses it (PLAN.md §8 "Safety").

Only `.docx`: a zip file with `word/document.xml`, at most `MAX_UPLOAD_MB` on disk and
`MAX_UNZIPPED_MB` once unzipped (a zip bomb is small on disk). We only ever parse the XML, so a
macro in the file never runs. A file that fails gets `AppError(400, "unreadable_file", reason)`,
with a reason the Teacher can read.
"""

import zipfile
from pathlib import Path

from app.config import get_settings
from app.errors import AppError

MB = 1024 * 1024
NOT_WORD = "This isn't a Word file. Only .docx files can be imported."


def unreadable(reason: str) -> AppError:
    return AppError(400, "unreadable_file", reason)


def check_size(size: int) -> None:
    """Refuse a file over `MAX_UPLOAD_MB` (413 `too_large`) before it's stored."""
    limit = get_settings().MAX_UPLOAD_MB
    if size > limit * MB:
        raise AppError(413, "too_large", f"That file is over {limit} MB. Please split it up.")


def check_docx(path: Path) -> None:
    """Raise `unreadable_file` unless `path` is a `.docx` within both size limits."""
    settings = get_settings()
    if path.suffix.lower() != ".docx":
        raise unreadable(NOT_WORD)
    if path.stat().st_size > settings.MAX_UPLOAD_MB * MB:
        raise unreadable(f"This file is over {settings.MAX_UPLOAD_MB} MB.")
    try:
        with zipfile.ZipFile(path) as z:
            entries = z.infolist()
    except (zipfile.BadZipFile, OSError) as exc:
        raise unreadable(NOT_WORD) from exc
    if "word/document.xml" not in {e.filename for e in entries}:
        raise unreadable(NOT_WORD)
    # The uncompressed sizes the zip's directory declares.
    if sum(e.file_size for e in entries) > settings.MAX_UNZIPPED_MB * MB:
        raise unreadable(
            f"This file is too big once unpacked (over {settings.MAX_UNZIPPED_MB} MB). "
            "Please split it up."
        )
