"""Preview: the export's Markdown as HTML (T13, PLAN.md §9)."""

import re

from app.bank.models import AnswerStyle
from app.papers import docx_export
from app.papers.docx_export import ExportItem


async def test_preview_has_both_documents(auth_client, export_paper):
    response = await auth_client.get(f"/papers/{export_paper['paper'].id}/preview")

    assert response.status_code == 200, response.text
    body = response.json()
    questions, key = body["questionPaperHtml"], body["answerKeyHtml"]
    assert "H<sub>2</sub>SO<sub>4</sub>" in key
    assert "<sub>3</sub>" in questions  # CH3Br in Question 3
    assert "The acid is" in key and "The acid is" not in questions
    assert 'data-custom-style="CC Question"' in questions
    assert 'data-custom-style="CC Answer"' in key
    assert 'src="/files/uploads/structure.png"' in key  # a URL the browser can load


async def test_preview_does_not_change_statuses(auth_client, export_paper, db_session):
    _, sn2 = export_paper["sn2"]

    await auth_client.get(f"/papers/{export_paper['paper'].id}/preview")

    await db_session.refresh(sn2)
    assert sn2.status.value == "unverified"


def test_raw_html_is_not_passed_through():
    items = [ExportItem("<script>alert(1)</script> \\ce{H2O}", AnswerStyle.short, None, None)]

    html = docx_export.render_html(docx_export.build_markdown(items, "questions"))

    assert "<script>" not in html
    assert "H<sub>2</sub>O" in html


def test_maths_is_mathml():
    items = [ExportItem("Find $x^2$.", AnswerStyle.short, None, None)]

    html = docx_export.render_html(docx_export.build_markdown(items, "questions"))

    assert "<math" in html


def test_arrows_with_conditions_and_ce_in_maths_are_mathml():
    # From the dev bank: a condition on the arrow, \Delta, and \ce{} inside $…$.
    answer = (
        r"\ce{CH3COCH3 ->[NaBH4] CH3CH(OH)CH3} and \ce{CH3CH2Br + KOH ->[\Delta] CH2=CH2}."
        "\n\n"
        r"Rate $= k[\ce{(CH3)3CBr}]$."
    )
    items = [ExportItem("Reduce it.", AnswerStyle.short, None, answer)]

    html = docx_export.render_html(docx_export.build_markdown(items, "answer_key"))

    shown = re.sub(r"<annotation.*?</annotation>", "", html, flags=re.S)
    assert "->[" not in shown and "\\" not in shown and "$" not in shown
    assert shown.count("<mover><mo>→</mo>") == 2  # the condition above the arrow
    assert "<mi>Δ</mi>" in shown
