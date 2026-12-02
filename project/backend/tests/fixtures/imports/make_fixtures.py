r"""Write the made-up "other format" Teacher files (ASSUMPTIONS.md A14). T16.

    uv run python tests/fixtures/imports/make_fixtures.py

Three layouts a chemistry Teacher might keep, none of them ours:

- `numbered_with_answers.docx`: chapter headings, numbered Questions, each answer below on an
  "Ans." line; one answer has a picture.
- `table_layout.docx`: a three-column table (Q. No., Question, Answer).
- `worksheet_questions_only.docx`: a worksheet with instructions and Questions, no answers.

Formulas are typed the Word way, with real subscript and superscript runs, so the import has to
turn them into `\ce{}`. `EXPECTED` lists every Question as the Teacher wrote it, with formulas in
`\ce{}`, for the `eval` test.

This directory has no `__init__.py`, so `tests.fixtures.imports` stays the fixture module next to
it.

The `.docx` files are committed; rerun this after changing it.
"""

import re
import struct
import sys
import zlib
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.shared import Inches
from docx.text.paragraph import Paragraph

HERE = Path(__file__).resolve().parent

# Formulas in this script's own markup: `_2` and `_{N}` are subscripts, `^{2−}` a superscript.
_RUN = re.compile(r"(_[0-9]+|_\{[^}]+\}|\^\{[^}]+\})")


def runs(paragraph: Paragraph, text: str, bold: bool = False) -> Paragraph:
    """Add `text` to `paragraph`, `_2` as a subscript run and `^{2+}` as a superscript run."""
    for part in _RUN.split(text):
        if not part:
            continue
        if part.startswith("_"):
            paragraph.add_run(part[1:].strip("{}")).font.subscript = True
        elif part.startswith("^"):
            paragraph.add_run(part[2:-1]).font.superscript = True
        else:
            paragraph.add_run(part).bold = bold
    return paragraph


def png(width: int = 40, height: int = 20) -> bytes:
    """A real (blue) PNG, standing in for a structure drawing."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    rows = b"".join(b"\x00" + b"\x00\x40\xff" * width for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


# --- numbered_with_answers.docx -------------------------------------------------------------------

NUMBERED = [
    (
        "Chapter 10: Haloalkanes and Haloarenes",
        [
            (
                "Why is the C–X bond in haloalkanes polar?",
                "Halogen is more electronegative than carbon, so the shared pair is pulled "
                "towards the halogen and carbon gets a partial positive charge.",
            ),
            (
                "Write the product when CH_3CH_2Br reacts with aqueous KOH.",
                "Ethanol, CH_3CH_2OH, is formed by nucleophilic substitution (S_{N}2).",
            ),
            (
                "Draw the structure of tert-butyl bromide.",
                None,  # the answer is the picture
            ),
            (
                "Which is more reactive towards S_{N}1 reaction: (CH_3)_3CBr or CH_3Br? "
                "Give reason.",
                "(CH_3)_3CBr, because it forms a stable 3° carbocation.",
            ),
        ],
    ),
    (
        "Chapter 4: Chemical Kinetics",
        [
            (
                "Define order of a reaction.",
                "The sum of the powers of the concentration terms in the rate law.",
            ),
            (
                "For 2N_2O_5 → 4NO_2 + O_2, write the rate of reaction in terms of O_2.",
                "Rate = d[O_2]/dt",
            ),
        ],
    ),
]


def numbered_with_answers(path: Path) -> None:
    doc = Document()
    doc.add_heading("Class 12 Chemistry: Important Questions", level=0)
    number = 1
    for chapter, questions in NUMBERED:
        doc.add_heading(chapter, level=1)
        for question, answer in questions:
            runs(doc.add_paragraph(), f"{number}. {question}")
            p = doc.add_paragraph()
            p.add_run("Ans. ").bold = True
            if answer is None:
                p.add_run("See the structure below.")
                doc.add_picture(BytesIO(png()), width=Inches(1.5))
            else:
                runs(p, answer)
            number += 1
    doc.save(str(path))


# --- table_layout.docx ----------------------------------------------------------------------------

TABLE = [
    (
        "What is the oxidation state of Mn in KMnO_4?",
        "+7",
    ),
    (
        "Name the gas evolved when Zn reacts with dilute H_2SO_4.",
        "Hydrogen gas (H_2).",
    ),
    (
        "Write the formula of the sulphate ion.",
        "SO_4^{2−}",
    ),
    (
        "What is the hybridisation of carbon in CH_4?",
        "sp^{3}",
    ),
]


def table_layout(path: Path) -> None:
    doc = Document()
    doc.add_heading("Unit Test 2: Redox and Bonding", level=1)
    doc.add_paragraph("Short answer questions. 1 mark each.")
    table = doc.add_table(rows=1, cols=3)
    table.style = "Table Grid"
    for cell, title in zip(table.rows[0].cells, ("Q. No.", "Question", "Answer"), strict=True):
        cell.text = ""
        cell.paragraphs[0].add_run(title).bold = True
    for number, (question, answer) in enumerate(TABLE, start=1):
        cells = table.add_row().cells
        cells[0].text = str(number)
        runs(cells[1].paragraphs[0], question)
        runs(cells[2].paragraphs[0], answer)
    doc.save(str(path))


# --- worksheet_questions_only.docx ----------------------------------------------------------------

WORKSHEET = [
    "State Hess's law of constant heat summation.",
    "Calculate the number of moles in 9 g of H_2O.",
    "Balance the equation: Fe + O_2 → Fe_2O_3",
    "Why does NH_4^{+} ion have a tetrahedral shape?",
    "Give two differences between σ and π bonds.",
]


def worksheet_questions_only(path: Path) -> None:
    doc = Document()
    doc.add_heading("Worksheet 3: Revision", level=1)
    doc.add_paragraph("Name: ____________    Class: XI-B    Date: ________")
    doc.add_paragraph("Instructions: Answer all questions in your notebook. Show your working.")
    for number, question in enumerate(WORKSHEET, start=1):
        p = doc.add_paragraph()
        p.add_run(f"Q{number}. ").bold = True
        runs(p, question)
        doc.add_paragraph("")
    doc.add_paragraph("*** End of worksheet ***")
    doc.save(str(path))


# --- what the eval expects ------------------------------------------------------------------------

FILES = {
    "numbered_with_answers.docx": numbered_with_answers,
    "table_layout.docx": table_layout,
    "worksheet_questions_only.docx": worksheet_questions_only,
}

# Every Question in each file, in file order, as the Teacher wrote it, formulas in `\ce{}`.
# The eval compares these after `normalize`, so spacing and case don't count; wording does.
EXPECTED: dict[str, list[str]] = {
    "numbered_with_answers.docx": [
        "Why is the C–X bond in haloalkanes polar?",
        r"Write the product when \ce{CH3CH2Br} reacts with aqueous KOH.",
        "Draw the structure of tert-butyl bromide.",
        r"Which is more reactive towards S~N~1 reaction: \ce{(CH3)3CBr} or \ce{CH3Br}? "
        "Give reason.",
        "Define order of a reaction.",
        r"For \ce{2N2O5 -> 4NO2 + O2}, write the rate of reaction in terms of \ce{O2}.",
    ],
    "table_layout.docx": [
        r"What is the oxidation state of Mn in \ce{KMnO4}?",
        r"Name the gas evolved when Zn reacts with dilute \ce{H2SO4}.",
        "Write the formula of the sulphate ion.",
        r"What is the hybridisation of carbon in \ce{CH4}?",
    ],
    "worksheet_questions_only.docx": [
        "State Hess's law of constant heat summation.",
        r"Calculate the number of moles in 9 g of \ce{H2O}.",
        r"Balance the equation: \ce{Fe + O2 -> Fe2O3}",
        r"Why does \ce{NH4+} ion have a tetrahedral shape?",
        "Give two differences between σ and π bonds.",
    ],
}


def main(out: Path = HERE) -> None:
    for name, write in FILES.items():
        write(out / name)
        print(out / name)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
