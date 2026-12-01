"""A Paper ready to export (T13): formulas, a list, an uploaded image, and a temp storage dir.

- `export_storage`: `STORAGE_DIR` pointed at a temp folder.
- `export_paper`: a dict with the `paper`, its Questions and Answers, for the logged-in `teacher`.
"""

import struct
import zlib
from pathlib import Path
from typing import Any

import pytest

from app.bank.models import AnswerStyle, QuestionOrigin
from app.config import get_settings
from app.papers.service import ItemIn, PaperService
from app.storage import storage_path


def png(width: int = 8, height: int = 8) -> bytes:
    """A real (red) PNG that Pandoc can read the size of."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    rows = b"".join(b"\x00" + b"\xff\x00\x00" * width for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


@pytest.fixture
def export_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(get_settings(), "STORAGE_DIR", tmp_path)
    return tmp_path


@pytest.fixture
async def export_paper(api_bank, api_action, db_session, teacher, export_storage) -> dict[str, Any]:
    """Three items: a Verified step-by-step Answer with a formula and a list, a Verified short
    Answer with an uploaded image, and an Unverified short Answer."""
    storage_path("uploads", "structure.png").write_bytes(png())

    async def item(body: str, style: AnswerStyle, answer: str, approve: bool):
        q = await api_bank.create_question(body, QuestionOrigin.manual)
        a = await api_bank.save_answer(api_action, q.id, style, answer, approve)
        return q, a

    sulphuric = await item(
        "Write the formula of sulphuric acid and its ions.",
        AnswerStyle.step_by_step,
        "1. The acid is \\ce{H2SO4}.\n2. It gives \\ce{SO4^2-} and \\ce{H+}.",
        approve=True,
    )
    structure = await item(
        "Draw the structure of tert-butyl bromide.",
        AnswerStyle.short,
        "See the structure.\n\n![tert-butyl bromide](/files/uploads/structure.png)",
        approve=True,
    )
    sn2 = await item(
        "Name the product of \\ce{CH3Br + KOH(aq)}.",
        AnswerStyle.short,
        "Methanol, \\ce{CH3OH}.",
        approve=False,
    )
    papers = PaperService(db_session, teacher.id)
    paper = await papers.create(
        "Haloalkanes test",
        [ItemIn(q.id, a.style) for q, a in (sulphuric, structure, sn2)],
    )
    return {
        "paper": paper,
        "sulphuric": sulphuric,
        "structure": structure,
        "sn2": sn2,
    }
