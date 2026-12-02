"""Export a Paper as PDF: the Word files converted with LibreOffice (T28)."""

import subprocess
from pathlib import Path

import pytest
from sqlalchemy import select

from app.errors import AppError
from app.papers import pdf
from app.papers.models import PaperExport


async def _export_pdf(auth_client, paper):
    return await auth_client.post(
        f"/papers/{paper.id}/export", json={"acceptUnverified": True, "format": "pdf"}
    )


def _fake_soffice(monkeypatch: pytest.MonkeyPatch, *, write: bool = True, fail: bool = False):
    """Stand in for LibreOffice: write a small PDF next to each .docx, or fail."""
    calls: list[list[str]] = []
    monkeypatch.setattr(pdf, "soffice", lambda: "/usr/bin/soffice")

    def run(command, **kwargs):
        calls.append(command)
        out_dir = Path(command[command.index("--outdir") + 1])
        docx = [Path(arg) for arg in command if arg.endswith(".docx")]
        if write:
            for path in docx:
                (out_dir / path.with_suffix(".pdf").name).write_bytes(b"%PDF-1.7 fake")
        if fail:
            raise subprocess.CalledProcessError(1, command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(pdf.subprocess, "run", run)
    return calls


# --- the converter ------------------------------------------------------------------------------


def test_convert_writes_a_pdf_per_file_in_one_run(tmp_path, monkeypatch):
    calls = _fake_soffice(monkeypatch)
    files = [tmp_path / "a.docx", tmp_path / "b.docx"]
    for path in files:
        path.write_bytes(b"docx")

    assert pdf.convert_to_pdf(files) == [tmp_path / "a.pdf", tmp_path / "b.pdf"]
    assert len(calls) == 1
    command = calls[0]
    assert "--headless" in command
    assert command[1].startswith("-env:UserInstallation=file://")  # its own profile


def test_convert_without_libreoffice_is_a_plain_500(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf, "soffice", lambda: None)

    with pytest.raises(AppError) as error:
        pdf.convert_to_pdf([tmp_path / "a.docx"])
    assert error.value.status == 500
    assert error.value.code == "pdf_failed"


def test_a_failed_run_leaves_no_pdfs(tmp_path, monkeypatch):
    _fake_soffice(monkeypatch, fail=True)
    files = [tmp_path / "a.docx", tmp_path / "b.docx"]

    with pytest.raises(AppError):
        pdf.convert_to_pdf(files)
    assert list(tmp_path.glob("*.pdf")) == []


def test_a_missing_output_is_a_failure(tmp_path, monkeypatch):
    _fake_soffice(monkeypatch, write=False)

    with pytest.raises(AppError):
        pdf.convert_to_pdf([tmp_path / "a.docx"])


# --- the API ------------------------------------------------------------------------------------


async def test_export_as_pdf_gives_two_pdfs(
    auth_client, db_session, export_paper, export_storage, monkeypatch
):
    _fake_soffice(monkeypatch)
    paper = export_paper["paper"]

    response = await _export_pdf(auth_client, paper)

    assert response.status_code == 200, response.text
    body = response.json()
    for url in (body["questionPaperUrl"], body["answerKeyUrl"]):
        assert url.endswith(".pdf")
        download = await auth_client.get(url)
        assert download.status_code == 200
        assert download.content.startswith(b"%PDF")
    exports = export_storage / "exports"
    # The Word files are gone: only what went out is kept.
    assert sorted(p.suffix for p in exports.iterdir()) == [".pdf", ".pdf"]
    record = await db_session.scalar(select(PaperExport).where(PaperExport.paper_id == paper.id))
    assert record.question_paper_path.endswith(".pdf")
    assert record.answer_key_path.endswith(".pdf")


async def test_word_is_still_the_default(auth_client, export_paper, export_storage):
    response = await auth_client.post(
        f"/papers/{export_paper['paper'].id}/export", json={"acceptUnverified": True}
    )

    assert response.status_code == 200, response.text
    assert response.json()["questionPaperUrl"].endswith(".docx")


async def test_a_failed_pdf_export_records_nothing(
    auth_client, db_session, export_paper, export_storage, monkeypatch
):
    _fake_soffice(monkeypatch, fail=True)
    paper = export_paper["paper"]

    response = await _export_pdf(auth_client, paper)

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "pdf_failed"
    assert list((export_storage / "exports").iterdir()) == []
    record = await db_session.scalar(select(PaperExport).where(PaperExport.paper_id == paper.id))
    assert record is None


@pytest.mark.skipif(pdf.soffice() is None, reason="LibreOffice isn't installed")
async def test_real_conversion(auth_client, export_paper, export_storage):
    response = await _export_pdf(auth_client, export_paper["paper"])

    assert response.status_code == 200, response.text
    for url in response.json().values():
        content = (await auth_client.get(url)).content
        assert content.startswith(b"%PDF")
        assert len(content) > 5_000
