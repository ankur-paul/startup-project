r"""A Paper as Markdown, then as Word (`.docx`) or HTML (PLAN.md §9 steps 2–4). T13.

`build_markdown` writes one document, the Question Paper or the Answer Key; `render_docx` runs
Pandoc with our template (`template/reference.docx`) and post-processes the file with
`python-docx`; `render_html` gives the Preview the same content as HTML. All three are blocking:
call them in `asyncio.to_thread` (A8).

## Our own format (the contract the own-format reader, T14, relies on)

- The file has the custom document property `cc-format` = `1` (`read_cc_format`).
- Before the first `CC …` paragraph come the Title (the Paper title) and the Subtitle
  ("Question Paper" or "Answer Key"). Ignore them.
- Every body paragraph after that carries one of three paragraph styles, in blocks:

  | Style             | Holds                                                               |
  |-------------------|---------------------------------------------------------------------|
  | `CC Question`     | A Question. Its first paragraph starts with its number, `N. `       |
  | `CC Answer Style` | Answer Key only. One paragraph: `Answer (<label>)` with a label     |
  |                   | from `STYLE_LABELS`, or `Answer (Custom: <name>)`                   |
  | `CC Answer`       | Answer Key only. The Answer, right after its Answer Style paragraph |

  A Question starts at a `CC Question` paragraph that begins with the next number (1, 2, 3, …)
  and runs to the paragraph before the next block. In the Answer Key each Question is followed by
  its Answer Style and Answer; a Question with no Answer in its style has neither. Paragraphs keep
  Word's own list numbering (a `numPr`): a numbered step is a `CC Answer` paragraph with
  numbering, not `1.` text. A table belongs to the block of the paragraph before it.
- Inline formatting is Pandoc's: subscripts and superscripts are runs with `vertAlign`, `$…$` maths
  is a Word equation, images are embedded pictures.
"""

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from xml.etree import ElementTree

import pypandoc
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.text.paragraph import Paragraph

from app.bank.models import AnswerStyle
from app.config import get_settings
from app.papers.chem import ce_to_pandoc
from app.storage import storage_path

REFERENCE_DOCX = Path(__file__).parent / "template" / "reference.docx"
CC_FORMAT = "1"

QUESTION, ANSWER_STYLE, ANSWER = "CC Question", "CC Answer Style", "CC Answer"
CC_STYLES = (QUESTION, ANSWER_STYLE, ANSWER)

STYLE_LABELS = {
    AnswerStyle.short: "Short",
    AnswerStyle.detailed: "Detailed",
    AnswerStyle.step_by_step: "Step by step",
    AnswerStyle.with_mechanism: "With mechanism",
}

SUBTITLES = {"questions": "Question Paper", "answer_key": "Answer Key"}

# Our Markdown: Pandoc's, without raw HTML or raw LaTeX, so text from a draft can't inject markup
# into the preview, and a stray `\alpha` outside `$…$` shows up instead of vanishing. No implicit
# figures: an image alone in a paragraph would get its alt text as a caption paragraph, which the
# own-format reader would take for Answer text.
MD_FORMAT = "markdown-raw_html-raw_attribute-raw_tex-implicit_figures"

type Kind = Literal["questions", "answer_key"]


@dataclass(frozen=True)
class ExportItem:
    """One Paper item, with the text to print. `answer_md` is None when there's no Answer."""

    question_md: str
    style: AnswerStyle
    custom_style_name: str | None
    answer_md: str | None


# --- Markdown -------------------------------------------------------------------------------------


def build_markdown(items: list[ExportItem], kind: Kind, *, local_images: bool = True) -> str:
    """The Question Paper (`questions`) or the Answer Key (`answer_key`) as Pandoc Markdown.

    `\\ce{}` becomes Pandoc sub/superscripts. With `local_images` (for Word), uploaded images
    (`/files/uploads/x.png`) point at the file on disk and any other image becomes a plain link, so
    Pandoc never fetches a URL; without it (for the Preview) links stay as they are.
    """
    blocks: list[str] = []
    for number, item in enumerate(items, start=1):
        question = f"{number}\\. {item.question_md.strip()}"
        blocks.append(_div(QUESTION, question))
        if kind == "answer_key" and item.answer_md is not None:
            blocks.append(_div(ANSWER_STYLE, style_label(item.style, item.custom_style_name)))
            blocks.append(_div(ANSWER, item.answer_md.strip()))
    md = ce_to_pandoc("\n\n".join(blocks) + "\n")
    return _local_images(md) if local_images else md


def style_label(style: AnswerStyle, custom_style_name: str | None) -> str:
    """`Answer (Short)`, or `Answer (Custom: <name>)` for a Custom style."""
    if style == AnswerStyle.custom:
        return f"Answer (Custom: {custom_style_name})"
    return f"Answer ({STYLE_LABELS[style]})"


def _div(style: str, body: str) -> str:
    return f'::: {{custom-style="{style}"}}\n{body}\n:::'


_IMAGE = re.compile(r"!\[(?P<alt>[^\]]*)\]\(\s*<?(?P<url>[^)\s>]+)>?(?P<title>\s+\"[^\"]*\")?\s*\)")
_UPLOAD = "/files/uploads/"


def _local_images(md: str) -> str:
    def swap(m: re.Match[str]) -> str:
        url = m["url"]
        if url.startswith(_UPLOAD):
            try:
                path = storage_path("uploads", url.removeprefix(_UPLOAD))
            except ValueError:
                path = None
            if path is not None:
                return f"![{m['alt']}](<{path}>{m['title'] or ''})"
        return f"[{m['alt'] or url}](<{url}>)"

    return _IMAGE.sub(swap, md)


# --- Word -----------------------------------------------------------------------------------------


def render_docx(md: str, out_path: Path, paper_title: str, kind: Kind) -> None:
    """Pandoc `md → docx` with our template, then apply the `CC …` styles, header and footer."""
    pypandoc.convert_text(
        md,
        "docx",
        format=MD_FORMAT,
        outputfile=str(out_path),
        extra_args=[
            f"--reference-doc={REFERENCE_DOCX}",
            "--metadata",
            f"title={paper_title}",
            "--metadata",
            f"subtitle={SUBTITLES[kind]}",
            "--metadata",
            f"cc-format={CC_FORMAT}",
        ],
    )
    doc = Document(str(out_path))
    _apply_cc_styles(doc)
    _header_footer(doc, paper_title)
    doc.save(str(out_path))


def read_cc_format(path: Path) -> str | None:
    """The `cc-format` custom property of a `.docx`, or None (not ours, or not a Word file)."""
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("docProps/custom.xml")
    except (KeyError, zipfile.BadZipFile, OSError):
        return None
    ns = {"cp": "http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"}
    for prop in ElementTree.fromstring(xml).findall("cp:property", ns):
        if prop.get("name") == "cc-format":
            return "".join(prop.itertext()).strip()
    return None


def _apply_cc_styles(doc) -> None:
    """Give every body paragraph after the first `CC …` one the style of the block it's in.

    Pandoc styles a div's plain paragraphs with its custom style but gives list items `Compact` and
    headings their own styles, and Word keeps no trace of where a div ended. So a paragraph takes
    the style of the `CC …` paragraph before it, except that the Answer Style block is always one
    paragraph: what follows it is the Answer, even when the Answer starts with a list.
    """
    styles = {name: doc.styles[name] for name in CC_STYLES}
    current = None
    for paragraph in doc.paragraphs:
        name = paragraph.style.name if paragraph.style is not None else None
        if name in styles:
            current = styles[ANSWER] if name == ANSWER_STYLE else styles[name]
        elif current is not None:
            paragraph.style = current


def _header_footer(doc, paper_title: str) -> None:
    section = doc.sections[-1]
    text_width = section.page_width - section.left_margin - section.right_margin

    header = section.header.paragraphs[0]
    header.paragraph_format.tab_stops.add_tab_stop(text_width, WD_TAB_ALIGNMENT.RIGHT)
    centre = header.add_run(get_settings().CENTRE_NAME)
    centre.bold = True
    header.add_run("\t" + paper_title)
    _small(header)
    _bottom_border(header)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run("Page ")
    _field(footer, "PAGE")
    footer.add_run(" of ")
    _field(footer, "NUMPAGES")
    _small(footer)


SMALL = Pt(9)


def _small(paragraph: Paragraph) -> None:
    for run in paragraph.runs:
        run.font.size = SMALL


def _bottom_border(paragraph: Paragraph) -> None:
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for key, value in {"w:val": "single", "w:sz": "4", "w:space": "4", "w:color": "999999"}.items():
        bottom.set(qn(key), value)
    borders.append(bottom)
    paragraph._p.get_or_add_pPr().append(borders)


def _field(paragraph: Paragraph, instruction: str) -> None:
    """A Word field (`PAGE`, `NUMPAGES`), with `1` shown until Word updates it."""
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), instruction)
    run = OxmlElement("w:r")
    props = OxmlElement("w:rPr")
    size = OxmlElement("w:sz")
    size.set(qn("w:val"), str(int(SMALL.pt * 2)))  # half-points
    props.append(size)
    run.append(props)
    text = OxmlElement("w:t")
    text.text = "1"
    run.append(text)
    field.append(run)
    paragraph._p.append(field)


# --- HTML -----------------------------------------------------------------------------------------


def render_html(md: str) -> str:
    """An HTML fragment for the Preview. Maths is MathML; each block is a `<div
    data-custom-style="CC …">`, so the frontend can style it like the Word file."""
    return pypandoc.convert_text(md, "html", format=MD_FORMAT, extra_args=["--mathml"])
