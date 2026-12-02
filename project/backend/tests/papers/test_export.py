"""Export a Paper as a Question Paper and an Answer Key in our Word template (T13, PLAN.md §9)."""

import io
from pathlib import Path

import pytest
from docx import Document
from sqlalchemy import select

from app.bank.models import (
    Answer,
    AnswerStyle,
    QuestionOrigin,
    VerificationEvent,
    VerificationMethod,
    VerificationStatus,
)
from app.config import get_settings
from app.papers import docx_export
from app.papers.docx_export import ANSWER, ANSWER_STYLE, QUESTION, ExportItem
from app.papers.models import PaperExport


async def _export(auth_client, paper, accept=False):
    return await auth_client.post(f"/papers/{paper.id}/export", json={"acceptUnverified": accept})


async def _download(auth_client, url):
    response = await auth_client.get(url)
    assert response.status_code == 200, response.text
    return response.content


async def _documents(auth_client, export_paper):
    """Export with the flag. Returns both files opened in python-docx, then their bytes."""
    response = await _export(auth_client, export_paper["paper"], accept=True)
    assert response.status_code == 200, response.text
    body = response.json()
    questions = await _download(auth_client, body["questionPaperUrl"])
    key = await _download(auth_client, body["answerKeyUrl"])
    return Document(io.BytesIO(questions)), Document(io.BytesIO(key)), questions, key


def _text(doc):
    return "\n".join(p.text for p in doc.paragraphs)


def _styled(doc, style):
    return [p for p in doc.paragraphs if p.style.name == style]


# --- the 409 and Used Unreviewed ------------------------------------------------------------------


async def test_unverified_without_the_flag_is_409(auth_client, export_paper, export_storage):
    response = await _export(auth_client, export_paper["paper"])

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "unverified_items"
    assert error["message"] == "1 Question in this Paper doesn't have a Verified Answer yet."
    # The list itself comes from export-check (T02: the error format has no room for it).
    check = (await auth_client.get(f"/papers/{export_paper['paper'].id}/export-check")).json()
    assert [i["questionId"] for i in check["unverified"]] == [str(export_paper["sn2"][0].id)]
    assert not (export_storage / "exports").exists() or not any(
        (export_storage / "exports").iterdir()
    )


async def test_all_verified_exports_without_the_flag(
    auth_client, api_bank, api_action, export_paper, db_session
):
    _, sn2 = export_paper["sn2"]
    await api_bank.approve(api_action, sn2.id)

    response = await _export(auth_client, export_paper["paper"])

    assert response.status_code == 200, response.text
    events = await db_session.scalars(
        select(VerificationEvent).where(
            VerificationEvent.method == VerificationMethod.export_unreviewed
        )
    )
    assert list(events) == []


async def test_with_the_flag_unverified_becomes_used_unreviewed(
    auth_client, export_paper, db_session
):
    _, sn2 = export_paper["sn2"]
    _, sulphuric = export_paper["sulphuric"]

    await _documents(auth_client, export_paper)

    await db_session.refresh(sn2)
    await db_session.refresh(sulphuric)
    assert sn2.status == VerificationStatus.used_unreviewed
    assert sulphuric.status == VerificationStatus.verified
    events = list(
        await db_session.scalars(
            select(VerificationEvent).where(
                VerificationEvent.method == VerificationMethod.export_unreviewed
            )
        )
    )
    assert [(e.answer_id, e.from_status, e.to_status) for e in events] == [
        (sn2.id, VerificationStatus.unverified, VerificationStatus.used_unreviewed)
    ]
    assert events[0].answer_version_id == sn2.current_version_id


async def test_paper_export_records_what_went_out(auth_client, export_paper, db_session):
    paper = export_paper["paper"]
    answers = [export_paper[k][1] for k in ("sulphuric", "structure", "sn2")]

    response = await _export(auth_client, paper, accept=True)

    record = await db_session.scalar(select(PaperExport).where(PaperExport.paper_id == paper.id))
    assert record is not None
    assert record.items == [
        {
            "answer_id": str(a.id),
            "answer_version_id": str(a.current_version_id),
            "status": "verified"
            if a is not answers[2]
            else "unverified",  # status when it went out
        }
        for a in answers
    ]
    body = response.json()
    assert body["questionPaperUrl"] == f"/files/exports/{record.question_paper_path}"
    assert body["answerKeyUrl"] == f"/files/exports/{record.answer_key_path}"
    assert record.question_paper_path.startswith("haloalkanes-test-")
    for url in body.values():  # the Teacher who exported can download both (A35)
        assert (await auth_client.get(url)).status_code == 200, url


async def test_exporting_again_leaves_used_unreviewed_alone(auth_client, export_paper, db_session):
    await _export(auth_client, export_paper["paper"], accept=True)
    response = await _export(auth_client, export_paper["paper"], accept=True)

    assert response.status_code == 200
    events = await db_session.scalars(
        select(VerificationEvent).where(
            VerificationEvent.method == VerificationMethod.export_unreviewed
        )
    )
    assert len(list(events)) == 1
    exports = list(await db_session.scalars(select(PaperExport)))
    # The first export sent it out Unverified, the second as Used Unreviewed.
    assert {e.items[2]["status"] for e in exports} == {
        "unverified",
        "used_unreviewed",
    }


async def test_unknown_paper_is_404(auth_client, export_storage):
    response = await auth_client.post(
        "/papers/00000000-0000-4000-8000-000000000000/export", json={"acceptUnverified": True}
    )
    assert response.status_code == 404


# --- the Word files -------------------------------------------------------------------------------


async def test_both_files_open_and_carry_our_format(auth_client, export_paper, export_storage):
    questions, key, questions_bytes, key_bytes = await _documents(auth_client, export_paper)

    for doc, raw in ((questions, questions_bytes), (key, key_bytes)):
        path = export_storage / "check.docx"
        path.write_bytes(raw)
        assert docx_export.read_cc_format(path) == "1"
        assert doc.paragraphs[0].style.name == "Title"
        assert doc.paragraphs[0].text == "Haloalkanes test"
    assert questions.paragraphs[1].text == "Question Paper"
    assert key.paragraphs[1].text == "Answer Key"


async def test_question_paper_has_numbered_questions_and_no_answers(auth_client, export_paper):
    questions, _, _, _ = await _documents(auth_client, export_paper)

    numbered = [p.text for p in _styled(questions, QUESTION) if p.text[:1].isdigit()]
    assert [t.split(" ", 1)[0] for t in numbered] == ["1.", "2.", "3."]
    assert numbered[0] == "1. Write the formula of sulphuric acid and its ions."
    assert _styled(questions, ANSWER) == [] and _styled(questions, ANSWER_STYLE) == []
    text = _text(questions)
    for answer_text in ("The acid is", "See the structure", "Methanol"):
        assert answer_text not in text
    assert len(questions.inline_shapes) == 0


async def test_answer_key_has_every_answer_after_its_question(auth_client, export_paper):
    _, key, _, _ = await _documents(auth_client, export_paper)

    blocks = [
        (p.style.name, p.text)
        for p in key.paragraphs
        if p.style.name in (QUESTION, ANSWER_STYLE, ANSWER)
    ]
    assert [style for style, _ in blocks] == [
        QUESTION,
        ANSWER_STYLE,
        ANSWER,  # step 1, a Word list item restyled to CC Answer
        ANSWER,  # step 2
        QUESTION,
        ANSWER_STYLE,
        ANSWER,
        ANSWER,  # the image paragraph
        QUESTION,
        ANSWER_STYLE,
        ANSWER,
    ]
    labels = [text for style, text in blocks if style == ANSWER_STYLE]
    assert labels == ["Answer (Step by step)", "Answer (Short)", "Answer (Short)"]
    answers = [text for style, text in blocks if style == ANSWER]
    assert answers[0] == "The acid is H2SO4."  # Word numbering, not "1." text
    assert "See the structure." in answers
    assert "Methanol, CH3OH." in answers


async def test_list_steps_keep_word_numbering(auth_client, export_paper):
    _, key, _, _ = await _documents(auth_client, export_paper)

    steps = [p for p in _styled(key, ANSWER) if p.text.startswith(("The acid", "It gives"))]
    assert len(steps) == 2
    assert all(p._p.pPr.numPr is not None for p in steps)


async def test_a_formula_comes_out_as_subscript_runs(auth_client, export_paper):
    questions, key, _, _ = await _documents(auth_client, export_paper)

    step = next(p for p in key.paragraphs if p.text == "The acid is H2SO4.")
    subscripts = [r.text for r in step.runs if r.font.subscript]
    assert subscripts == ["2", "4"]
    ions = next(p for p in key.paragraphs if p.text.startswith("It gives"))
    assert [r.text for r in ions.runs if r.font.superscript] == ["2−", "+"]
    # A Question's \ce{} too: CH3Br in the Question Paper.
    q3 = next(p for p in questions.paragraphs if p.text.startswith("3."))
    assert "3" in [r.text for r in q3.runs if r.font.subscript]


async def test_an_uploaded_image_is_embedded(auth_client, export_paper):
    _, key, _, _ = await _documents(auth_client, export_paper)

    assert len(key.inline_shapes) == 1
    image_parts = [
        rel.target_part for rel in key.part.rels.values() if rel.reltype.endswith("/image")
    ]
    assert len(image_parts) == 1
    assert image_parts[0].blob.startswith(b"\x89PNG")


async def test_header_has_the_centre_and_title_and_footer_numbers_pages(
    auth_client, export_paper, monkeypatch
):
    monkeypatch.setattr(get_settings(), "CENTRE_NAME", "Sharma Chemistry Classes")
    questions, key, _, _ = await _documents(auth_client, export_paper)

    for doc in (questions, key):
        section = doc.sections[-1]
        assert section.header.paragraphs[0].text == "Sharma Chemistry Classes\tHaloalkanes test"
        footer = section.footer.paragraphs[0]._p.xml
        assert 'w:instr="PAGE"' in footer and 'w:instr="NUMPAGES"' in footer


async def test_styles_come_from_our_template(auth_client, export_paper):
    questions, _, _, _ = await _documents(auth_client, export_paper)

    names = {s.name for s in questions.styles}
    assert {QUESTION, ANSWER_STYLE, ANSWER} <= names
    assert questions.styles["Normal"].font.name == "Cambria"
    section = questions.sections[-1]
    assert round(section.left_margin.cm, 1) == 2.5


# --- Markdown building, no database ---------------------------------------------------------------


def test_build_markdown_skips_a_missing_answer():
    items = [
        ExportItem("What is \\ce{NaCl}?", AnswerStyle.short, None, None),
        ExportItem("Why?", AnswerStyle.custom, "Exam style", "Because."),
    ]

    md = docx_export.build_markdown(items, "answer_key")

    assert md.count('custom-style="CC Question"') == 2
    assert md.count('custom-style="CC Answer Style"') == 1
    assert "Answer (Custom: Exam style)" in md
    assert "2\\. Why?" in md


def test_only_uploaded_images_are_read_from_disk(export_storage):
    items = [
        ExportItem(
            "Q",
            AnswerStyle.short,
            None,
            "![a](/files/uploads/x.png) ![b](https://example.com/y.png) "
            "![c](/files/uploads/../z.png)",
        )
    ]

    md = docx_export.build_markdown(items, "answer_key")
    preview = docx_export.build_markdown(items, "answer_key", local_images=False)

    assert f"![a](<{Path(export_storage) / 'uploads' / 'x.png'}>)" in md
    assert "[b](<https://example.com/y.png>)" in md and "![b]" not in md  # never fetched
    assert "![c]" not in md
    assert "![a](/files/uploads/x.png)" in preview


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("Haloalkanes test", "haloalkanes-test"),
        ("  ", "paper"),
        ("Unit 3: Acids & Bases!", "unit-3-acids-bases"),
    ],
)
def test_file_names_come_from_the_title(title, slug):
    from app.papers.service import _slug

    assert _slug(title) == slug


async def test_a_question_deleted_from_the_bank_still_exports(
    auth_client, api_bank, api_action, export_paper
):
    q, _ = export_paper["sulphuric"]
    await api_bank.delete_question(api_action, q.id)

    response = await _export(auth_client, export_paper["paper"], accept=True)

    assert response.status_code == 200, response.text


async def test_custom_style_label_in_the_key(
    auth_client, api_bank, api_action, db_session, teacher, export_storage
):
    from app.papers.service import ItemIn, PaperService

    q = await api_bank.create_question("Explain SN1.", QuestionOrigin.manual)
    await api_bank.save_answer(
        api_action, q.id, AnswerStyle.custom, "Carbocation first.", True, "Board exam"
    )
    paper = await PaperService(db_session, teacher.id).create(
        "Custom", [ItemIn(q.id, AnswerStyle.custom, "Board exam")]
    )

    response = await _export(auth_client, paper)
    key = Document(io.BytesIO(await _download(auth_client, response.json()["answerKeyUrl"])))

    assert [p.text for p in _styled(key, ANSWER_STYLE)] == ["Answer (Custom: Board exam)"]
    answer = await db_session.scalar(select(Answer).where(Answer.question_id == q.id))
    assert answer.status == VerificationStatus.verified


def test_an_arrow_with_a_condition_is_a_word_equation(tmp_path):
    # From the dev bank: `->[NaBH4]` came out as raw `->[NaBH~4~]` before T27.
    answer = r"\ce{CH3COCH3 ->[NaBH4] CH3CH(OH)CH3}"
    items = [ExportItem("Reduce propanone.", AnswerStyle.short, None, answer)]
    path = tmp_path / "key.docx"

    docx_export.render_docx(
        docx_export.build_markdown(items, "answer_key"), path, "Test", "answer_key"
    )

    key = Document(str(path))
    assert "->[" not in _text(key) and "NaBH~" not in key.element.xml
    [above] = key.element.findall(f".//{_M}limUpp")  # the condition sits above the arrow
    assert "".join(t.text for t in above.find(f"{_M}e").iter(f"{_M}t")) == "→"
    assert "".join(t.text for t in above.find(f"{_M}lim").iter(f"{_M}t")) == "NaBH4"


_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
