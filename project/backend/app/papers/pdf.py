"""Turn an export's Word files into PDFs with LibreOffice (T28).

The PDF is the Word file converted, not a second renderer, so chemistry, equations and the CC
styles look the same in both. One `soffice` process converts every file of an export. Each run gets
its own LibreOffice profile directory: two runs sharing one would block or fail.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

from app.errors import AppError

TIMEOUT_SECONDS = 120
"""A cold start converts a short Paper in a few seconds; past this something is stuck."""

FAILED_MESSAGE = "Couldn't make the PDF files. Try again, or export as Word."


def soffice() -> str | None:
    """The LibreOffice binary, or None when it isn't installed."""
    return shutil.which("soffice") or shutil.which("libreoffice")


def convert_to_pdf(docx_paths: list[Path]) -> list[Path]:
    """Write `<name>.pdf` next to each `.docx` and return the PDF paths, in the same order.

    Raises `AppError` 500 when LibreOffice is missing, fails, times out or leaves a file out.
    """
    binary = soffice()
    if binary is None:
        raise AppError(500, "pdf_failed", FAILED_MESSAGE)
    out_dir = docx_paths[0].parent
    pdfs = [path.with_suffix(".pdf") for path in docx_paths]
    with tempfile.TemporaryDirectory(prefix="lo-profile-") as profile:
        command = [
            binary,
            f"-env:UserInstallation={Path(profile).as_uri()}",
            "--headless",
            "--norestore",
            "--convert-to",
            "pdf",
            "--outdir",
            str(out_dir),
            *(str(path) for path in docx_paths),
        ]
        try:
            subprocess.run(command, check=True, capture_output=True, timeout=TIMEOUT_SECONDS)
        except (OSError, subprocess.SubprocessError) as error:
            for pdf in pdfs:
                pdf.unlink(missing_ok=True)
            raise AppError(500, "pdf_failed", FAILED_MESSAGE) from error
    if not all(pdf.is_file() for pdf in pdfs):
        for pdf in pdfs:
            pdf.unlink(missing_ok=True)
        raise AppError(500, "pdf_failed", FAILED_MESSAGE)
    return pdfs
