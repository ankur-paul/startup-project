r"""Read a Word file in our own exported format back into Questions and Answers (PLAN.md §8 step 2).

The format is the contract at the top of `app/papers/docx_export.py`. Both functions block (they
read the file, and `read_own` runs Pandoc): call them in `asyncio.to_thread` (A8).

`read_own` works in four steps:

1. `python-docx` walks the body and splits it into blocks by paragraph style, as the contract
   says.
2. A marker paragraph goes in front of each block, in a temporary copy of the file.
3. Pandoc reads that copy once into its JSON tree; we tidy the tree (tight lists, plain tables,
   images saved through `save_image`) and Pandoc writes it as our Markdown.
4. The Markdown is cut at the markers, and `chem.pandoc_to_ce` turns `H~2~O` back into `\ce{H2O}`.

One Pandoc run per file, not per block, and nothing is copied out of the file, so lists keep their
numbering and images their pictures.
"""

import json
import re
import tempfile
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple
from xml.etree import ElementTree

import pypandoc
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

from app.bank.models import AnswerStyle
from app.imports.safety import unreadable
from app.papers.chem import pandoc_to_ce
from app.papers.docx_export import (
    ANSWER,
    ANSWER_STYLE,
    CC_FORMAT,
    CC_STYLES,
    MD_FORMAT,
    QUESTION,
    STYLE_LABELS,
    read_cc_format,
)

# Our Markdown, with tables written as pipe tables (the kind people type), and without `smart`, so
# Pandoc writes `–` and `’` as they are, not as `--` and `'`.
WRITE_FORMAT = f"{MD_FORMAT}-simple_tables-multiline_tables-grid_tables-smart"

# Given an image Pandoc extracted from the file, the URL to put in the Markdown, or None to keep
# only its alt text.
type SaveImage = Callable[[Path], str | None]


class ParsedAnswer(NamedTuple):
    style: AnswerStyle
    custom_style_name: str | None
    body_md: str


@dataclass(frozen=True)
class ParsedItem:
    question_md: str
    answers: list[ParsedAnswer]


# --- detection ------------------------------------------------------------------------------------

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def is_own_format(path: Path) -> bool:
    """True only for our export: the `cc-format` property and all three `CC …` styles."""
    if read_cc_format(path) != CC_FORMAT:
        return False
    try:
        with zipfile.ZipFile(path) as z:
            styles = ElementTree.fromstring(z.read("word/styles.xml"))
    except (KeyError, zipfile.BadZipFile, OSError, ElementTree.ParseError):
        return False
    names = {name.get(f"{{{_W}}}val") for name in styles.iter(f"{{{_W}}}name") if name is not None}
    return all(style in names for style in CC_STYLES)


# --- reading --------------------------------------------------------------------------------------


@dataclass
class _Block:
    kind: str  # QUESTION, ANSWER_STYLE or ANSWER
    start: Any  # the block's first body element (w:p or w:tbl)
    label: str = ""  # an Answer Style paragraph's text


def read_own(path: Path, save_image: SaveImage | None = None) -> list[ParsedItem]:
    """The Questions and Answers in a file in our own format, in file order.

    Without `save_image`, an image keeps the name Pandoc gave it (`media/rId20.png`). Raises
    `unreadable_file` when the blocks don't follow the format.
    """
    doc = Document(str(path))
    blocks = _blocks(doc)
    if not blocks:
        return []
    nonce = uuid.uuid4().hex
    for number, block in enumerate(blocks):
        block.start.addprevious(_paragraph(_marker(nonce, number)))

    with tempfile.TemporaryDirectory() as tmp:
        marked = Path(tmp) / "marked.docx"
        doc.save(str(marked))
        md = docx_to_markdown(marked, save_image)
    return _items(blocks, _split(md, nonce, len(blocks)))


def docx_to_markdown(path: Path, save_image: SaveImage | None = None) -> str:
    """Any Word file as our Markdown, through Pandoc: step 3 of `read_own`, also used for files in
    other formats (T16). Formulas stay as Pandoc writes them (`H~2~O`); `chem.pandoc_to_ce` is the
    caller's. Blocks: call it in `asyncio.to_thread`."""
    with tempfile.TemporaryDirectory() as tmp:
        media = Path(tmp) / "media"
        tree = json.loads(
            pypandoc.convert_file(str(path), "json", extra_args=[f"--extract-media={media}"])
        )
        _tidy(tree["blocks"], save_image or (lambda p: f"media/{p.name}"))
        md = pypandoc.convert_text(
            json.dumps(tree), WRITE_FORMAT, format="json", extra_args=["--wrap=none"]
        )
    return _tidy_text(md)


def _blocks(doc) -> list[_Block]:
    """Split the body into blocks by the format's rules. Anything before the first `CC Question`
    paragraph (the Title and Subtitle) is skipped. A paragraph or table that doesn't start a block
    belongs to the block before it; what follows an Answer Style paragraph is its Answer."""
    blocks: list[_Block] = []
    next_number = 1
    after_label = False
    for element in doc.element.body.iterchildren():
        if element.tag == qn("w:tbl"):
            if after_label:
                blocks.append(_Block(ANSWER, element))
                after_label = False
            continue
        if element.tag != qn("w:p"):
            continue
        paragraph = Paragraph(element, doc)
        if after_label:
            blocks.append(_Block(ANSWER, element))
            after_label = False
        elif _style(paragraph) == QUESTION and paragraph.text.startswith(f"{next_number}. "):
            blocks.append(_Block(QUESTION, element))
            next_number += 1
        elif _style(paragraph) == ANSWER_STYLE and blocks:
            blocks.append(_Block(ANSWER_STYLE, element, paragraph.text.strip()))
            after_label = True
    return blocks


def _style(paragraph: Paragraph) -> str | None:
    return paragraph.style.name if paragraph.style is not None else None


def _marker(nonce: str, number: int) -> str:
    return f"{_marker_prefix(nonce)}{number}"


def _marker_prefix(nonce: str) -> str:
    return f"CCBLOCK{nonce}N"


def _paragraph(text: str):
    p, r, t = OxmlElement("w:p"), OxmlElement("w:r"), OxmlElement("w:t")
    t.text = text
    r.append(t)
    p.append(r)
    return p


def _split(md: str, nonce: str, count: int) -> list[str]:
    """The Markdown of each block, in order, from the text between the markers."""
    parts = re.split(rf"^{_marker_prefix(nonce)}(\d+)[ \t]*$", md, flags=re.MULTILINE)
    # parts = [before the first marker, "0", block 0, "1", block 1, …]
    numbers = [int(n) for n in parts[1::2]]
    if numbers != list(range(count)):
        raise unreadable("We couldn't follow the layout of this file.")
    return [part.strip() for part in parts[2::2]]


_LABELS = {f"Answer ({label})": style for style, label in STYLE_LABELS.items()}
_CUSTOM_LABEL = re.compile(r"Answer \(Custom: (?P<name>.+)\)", re.DOTALL)
_QUESTION_NUMBER = re.compile(r"\d+\\?\.[ \t]+")


def _items(blocks: list[_Block], texts: list[str]) -> list[ParsedItem]:
    items: list[ParsedItem] = []
    label: tuple[AnswerStyle, str | None] | None = None
    for block, text in zip(blocks, texts, strict=True):
        if block.kind == QUESTION:
            question = _QUESTION_NUMBER.sub("", text, count=1)
            items.append(ParsedItem(pandoc_to_ce(question), []))
        elif block.kind == ANSWER_STYLE:
            label = _parse_label(block.label, len(items))
        else:
            assert label is not None  # _blocks starts an Answer only after a label
            if text:
                items[-1].answers.append(ParsedAnswer(*label, pandoc_to_ce(text)))
            label = None
    return items


def _parse_label(text: str, question_number: int) -> tuple[AnswerStyle, str | None]:
    """`Answer (Short)` → (short, None); `Answer (Custom: Board)` → (custom, "Board")."""
    if text in _LABELS:
        return _LABELS[text], None
    if m := _CUSTOM_LABEL.fullmatch(text):
        return AnswerStyle.custom, m["name"].strip()
    raise unreadable(f"Question {question_number} has an Answer label we don't know: “{text}”.")


_LIST_MARKER = re.compile(r"^([ \t]*)(\d+[.)]|[-*+])[ ]{2,}(?=\S)", re.MULTILINE)
# Code and maths, where a backslash is the author's own.
_VERBATIM = re.compile(r"```.*?```|(`+).*?\1|\$\$.*?\$\$|(?<!\\)\$[^$]+?(?<!\\)\$", re.DOTALL)
# Export (Pandoc's `smart` reading) curls the quotes and joins dots that the Teacher typed straight.
_SMART = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "…": "..."})
# Escapes Pandoc adds that change nothing: `\[` always; `\]` unless a link, span or reference
# definition could follow; `\<` unless it could open a tag or an autolink.
_NEEDLESS_ESCAPE = re.compile(r"(?<!\\)\\(\[|\](?![({:])|<(?![A-Za-z/!?]))")


def _tidy_text(md: str) -> str:
    """Pandoc's Markdown, closer to what people type: `1.  step` → `1. step` (Pandoc pads list
    markers to four columns); `[salt]/[acid]` and `a < b` without Pandoc's backslashes; straight
    quotes and `...` as the Teacher typed them before export curled them. Code and maths stay as
    they are."""
    md = _LIST_MARKER.sub(r"\1\2 ", md)
    out: list[str] = []
    done = 0
    for m in _VERBATIM.finditer(md):
        out.append(_plain(md[done : m.start()]))
        out.append(m[0])
        done = m.end()
    out.append(_plain(md[done:]))
    return "".join(out)


def _plain(text: str) -> str:
    return _NEEDLESS_ESCAPE.sub(r"\1", text).translate(_SMART)


# --- tidying Pandoc's tree ------------------------------------------------------------------------

_NO_ATTR: list[Any] = ["", [], []]


def _tidy(node: Any, save_image: SaveImage) -> None:
    """Make the Markdown read like the Markdown we wrote, in place.

    - A list item with one paragraph becomes tight (`Plain`): Word keeps no trace of a tight list,
      so Pandoc reads every list back loose, with blank lines between items.
    - A table loses its column widths, so Pandoc writes a pipe table, not a wide grid table.
    - An image loses its Word size and gets its URL from `save_image`.
    """
    if isinstance(node, list):
        for child in node:
            _tidy(child, save_image)
        return
    if not isinstance(node, dict):
        return
    kind = node.get("t")
    if kind == "BulletList":
        _tighten(node["c"])
    elif kind == "OrderedList":
        _tighten(node["c"][1])
    elif kind == "Table":
        node["c"][2] = [[align, {"t": "ColWidthDefault"}] for align, _ in node["c"][2]]
    elif kind == "Image":
        attr, alt, (url, _title) = node["c"]
        new_url = save_image(Path(url))
        if new_url is None:
            node.clear()
            node.update({"t": "Str", "c": _plain_text(alt) or "[image]"})
            return
        node["c"] = [_NO_ATTR, alt, [new_url, ""]]
    _tidy(node.get("c"), save_image)


def _tighten(items: list[list[dict[str, Any]]]) -> None:
    for blocks in items:
        if (
            blocks
            and blocks[0].get("t") == "Para"
            and sum(b.get("t") == "Para" for b in blocks) == 1
        ):
            blocks[0]["t"] = "Plain"


def _plain_text(inlines: list[dict[str, Any]]) -> str:
    out: list[str] = []
    for inline in inlines:
        if inline.get("t") == "Str":
            out.append(inline["c"])
        elif inline.get("t") in ("Space", "SoftBreak"):
            out.append(" ")
    return "".join(out)
