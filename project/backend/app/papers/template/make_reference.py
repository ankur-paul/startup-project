"""Build `reference.docx`, the Word template every export uses (PLAN.md §9, Q30). T13.

    python -m app.papers.template.make_reference

Starts from Pandoc's default reference document (so every style Pandoc writes exists) and sets our
look with `python-docx`: one serif font everywhere, black headings in a clear size scale, A4 with
generous margins, and the three paragraph styles our own format is built on (`CC Question`,
`CC Answer Style`, `CC Answer`; the layout is in `app/papers/docx_export.py`). Run it again after
changing anything here, and commit both this script and the generated `reference.docx`.
"""

import subprocess
import tempfile
from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.styles.style import ParagraphStyle

OUT = Path(__file__).with_name("reference.docx")

SERIF = "Cambria"  # LibreOffice substitutes the metric-compatible Caladea
BODY_PT = 11.5
INK = RGBColor(0x1A, 0x1A, 0x1A)
MUTED = RGBColor(0x55, 0x55, 0x55)

# style id → (size in points, bold, space before, space after)
HEADINGS = {
    "Title": (20, True, 0, 4),
    "Subtitle": (13, False, 0, 14),
    "Heading1": (15, True, 18, 6),
    "Heading2": (13, True, 14, 4),
    "Heading3": (12, True, 12, 4),
}


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        default = Path(tmp) / "default.docx"
        subprocess.run(
            ["pandoc", "-o", str(default), "--print-default-data-file", "reference.docx"],
            check=True,
        )
        doc = Document(str(default))

    _serif_everywhere(doc)
    _body(doc)
    _headings(doc)
    _cc_styles(doc)
    _page(doc)
    doc.save(str(OUT))
    print(f"wrote {OUT}")


def _serif_everywhere(doc) -> None:
    """Replace the theme fonts (Calibri/Cambria by theme) with one named serif, except code."""
    styles = doc.styles.element
    for fonts in styles.iter(qn("w:rFonts")):
        if fonts.get(qn("w:ascii")) == "Consolas":  # Pandoc's code styles keep their mono font
            continue
        for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            fonts.attrib.pop(qn(attr), None)
        for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            fonts.set(qn(attr), SERIF)


def _body(doc) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = SERIF
    normal.font.size = Pt(BODY_PT)
    normal.font.color.rgb = INK
    fmt = normal.paragraph_format
    fmt.space_after = Pt(6)
    fmt.line_spacing = 1.15
    for name in ("Body Text", "First Paragraph"):
        style = doc.styles[name]
        style.paragraph_format.space_before = Pt(0)
        style.paragraph_format.space_after = Pt(6)


def _headings(doc) -> None:
    for style_id, (size, bold, before, after) in HEADINGS.items():
        style = _by_id(doc, style_id)
        style.font.size = Pt(size)
        style.font.bold = bold
        style.font.italic = False
        style.font.color.rgb = MUTED if style_id == "Subtitle" else INK
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)


def _cc_styles(doc) -> None:
    question = _paragraph_style(doc, "CC Question")
    question.paragraph_format.space_before = Pt(12)
    question.paragraph_format.space_after = Pt(4)
    question.paragraph_format.keep_with_next = True

    answer_style = _paragraph_style(doc, "CC Answer Style")
    answer_style.font.size = Pt(9.5)
    answer_style.font.italic = True
    answer_style.font.color.rgb = MUTED
    answer_style.paragraph_format.left_indent = Cm(0.75)
    answer_style.paragraph_format.space_before = Pt(4)
    answer_style.paragraph_format.space_after = Pt(2)
    answer_style.paragraph_format.keep_with_next = True

    answer = _paragraph_style(doc, "CC Answer")
    answer.paragraph_format.left_indent = Cm(0.75)
    answer.paragraph_format.space_after = Pt(4)


def _paragraph_style(doc, name: str) -> ParagraphStyle:
    style = doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
    style.base_style = doc.styles["Normal"]
    style.quick_style = True
    return style


def _page(doc) -> None:
    """A4, 2.5 cm margins. Pandoc copies the reference's last `sectPr` into every export."""
    body = doc.element.body
    if body.find(qn("w:sectPr")) is None:
        body.append(OxmlElement("w:sectPr"))
    section = doc.sections[-1]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    for side in ("top_margin", "bottom_margin", "left_margin", "right_margin"):
        setattr(section, side, Cm(2.5))
    section.header_distance = section.footer_distance = Cm(1.25)


def _by_id(doc, style_id: str):
    return next(s for s in doc.styles if s.style_id == style_id)


if __name__ == "__main__":
    main()
