"""The real model on the made-up Teacher files (T16). It costs money, so it's marked `eval` and left
out of the default run:

    ANTHROPIC_API_KEY=… pytest -m eval tests/imports/test_extract_eval.py

When the Teacher's real files arrive, add them next to the generated ones, with their Questions in
`EXPECTED` (`tests/fixtures/imports/make_fixtures.py`), and rerun this.
"""

import asyncio
import importlib.util
from pathlib import Path

import pytest

from app.bank.normalize import normalize
from app.imports.extract import ExtractedItem, extract, split_chunks
from app.imports.own_format import docx_to_markdown
from app.papers.chem import pandoc_to_ce

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "imports"


def _expected() -> dict[str, list[str]]:
    # The fixtures directory isn't a package (see make_fixtures.py), so load the module by path.
    spec = importlib.util.spec_from_file_location("make_fixtures", FIXTURES / "make_fixtures.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.EXPECTED


EXPECTED = _expected()


@pytest.mark.eval
@pytest.mark.parametrize("name", sorted(EXPECTED))
async def test_real_extraction_finds_every_question_with_its_wording(db_session, name):
    md = pandoc_to_ce(await asyncio.to_thread(docx_to_markdown, FIXTURES / name))

    items: list[ExtractedItem] = []
    for chunk in split_chunks(md):
        items.extend((await extract(db_session, chunk)).items)

    # `normalize` forgives case, spacing and numbering, not a changed word.
    assert [normalize(item.question_md) for item in items] == [normalize(q) for q in EXPECTED[name]]
    if name == "worksheet_questions_only.docx":
        assert all(item.answer_md is None for item in items)
    else:
        assert all(item.answer_md for item in items)
