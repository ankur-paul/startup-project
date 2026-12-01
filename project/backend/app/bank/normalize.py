r"""Text normalisation for exact-duplicate detection (PLAN.md §7).

Two Questions are exact duplicates when their normalised texts are identical. Outside `\ce{}` the
text is lowercased, numbering at the start of a line (`Q1.`, `(a)`, `2)`, `iii.`) is removed,
apostrophes go, and other punctuation becomes space (a decimal point stays). Inside `\ce{}` case and
charges matter (`\ce{CO}` is not `\ce{Co}`, `\ce{Na+}` is not `\ce{Na}`), so the contents keep their
case and only lose spacing, braces and Unicode variants of arrows and minus signs.
"""

import re

_CE = "\\ce{"

# One numbering label: Q1. / Q.1 / Question 1: / 1. / 1) / (1) / (a) / a) / a. / (iv) / iv.
# A bare number needs its punctuation, so "10 g of NaOH" keeps its 10.
_LABEL = (
    r"(?:q(?:uestion)?\s*\.?\s*\d+[a-z]?[.:)]?|\d+[a-z]?[.:)]|\(\d+\)"
    r"|\(?[a-z]\)|[a-z]\.|\(?[ivx]+\)|[ivx]+\.)"
)
_NUMBERING = re.compile(rf"^[ \t]*(?:{_LABEL}(?:\s+|$))+", re.MULTILINE | re.IGNORECASE)
# Punctuation becomes space, except a decimal point ("0.1 M").
_PUNCTUATION = re.compile(r"(?!(?<=\d)\.\d)[^\w\s]|_")
_APOSTROPHES = re.compile(r"['’]")  # dropped, not spaced: "Markovnikov's" is "markovnikovs"
_SPACES = re.compile(r"\s+")

_CE_REPLACEMENTS = {"→": "->", "⟶": "->", "⇌": "<=>", "⇄": "<=>", "←": "<-", "−": "-", "–": "-"}


def normalize(text: str) -> str:
    text = _NUMBERING.sub("", text)
    parts: list[str] = []
    for is_ce, chunk in _split_ce(text):
        parts.append(_normalize_ce(chunk) if is_ce else _normalize_plain(chunk))
    return _SPACES.sub(" ", " ".join(parts)).strip()


def _normalize_plain(text: str) -> str:
    return _PUNCTUATION.sub(" ", _APOSTROPHES.sub("", text.lower()))


def _normalize_ce(body: str) -> str:
    for old, new in _CE_REPLACEMENTS.items():
        body = body.replace(old, new)
    return re.sub(r"[\s{}]", "", body)


def _split_ce(text: str) -> list[tuple[bool, str]]:
    r"""(is_ce, chunk) pieces; a `\ce{}` chunk is its contents, with nested braces balanced."""
    pieces: list[tuple[bool, str]] = []
    pos = 0
    while (start := text.find(_CE, pos)) != -1:
        depth, i = 1, start + len(_CE)
        while i < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        if depth:  # unclosed: treat the rest as plain text
            break
        pieces.append((False, text[pos:start]))
        pieces.append((True, text[start + len(_CE) : i - 1]))
        pos = i
    pieces.append((False, text[pos:]))
    return pieces
