r"""Chemistry in `\ce{…}` ↔ Pandoc Markdown (PLAN.md §9 step 3, §8 step 2).

`ce_to_pandoc` runs before export: Pandoc turns `H~2~O` and `Na^+^` into real subscript and
superscript runs in Word. `pandoc_to_ce` runs on Import of our own format: it turns the runs Pandoc
reads back from Word into `\ce{}` again.

The syntax follows mhchem, the subset we write:

| `\ce{}`            | Pandoc Markdown      |
|--------------------|----------------------|
| `H2SO4`            | `H~2~SO~4~`          |
| `2H2O`             | `2H~2~O`             |
| `Na+`, `NO3-`      | `Na^+^`, `NO~3~^−^`  |
| `SO4^2-`, `Fe^3+`  | `SO~4~^2−^`, `Fe^3+^`|
| `->`, `<=>`, `<-`  | `→`, `⇌`, `←`        |
| ` ^ `, ` v `       | ` ↑ `, ` ↓ `         |
| `(aq)` `(s)` `(l)` `(g)` | unchanged      |

A `\ce{}` with no subscript, charge or arrow (`\ce{NaCl}`) comes back from Word as plain `NaCl`:
nothing in the text says it was chemistry.
"""

import re

STATES = ("(aq)", "(s)", "(l)", "(g)")

# \ce{} token → Pandoc text. Whole whitespace-separated tokens only, as in mhchem.
_OPERATORS = {"->": "→", "<=>": "⇌", "<-": "←", "+": "+", "^": "↑", "v": "↓"}
_REVERSE_OPERATORS = {"→": "->", "⇌": "<=>", "←": "<-", "+": "+"}
_REVERSE_MARKS = {"↑": "^", "↓": "v"}

# Pandoc uses U+2212 for a minus in a charge; Word may hand back either.
_MINUS = "−"

ELEMENTS = frozenset(
    """H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge
    As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu
    Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu
    Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og D T""".split()
)


# --- shared scanning ------------------------------------------------------------------------------


def _math_end(text: str, i: int) -> int | None:
    """If `text[i]` opens `$…$` or `$$…$$` maths, the index just past its close; otherwise None."""
    if text[i] != "$" or (i > 0 and text[i - 1] == "\\"):
        return None
    fence = "$$" if text.startswith("$$", i) else "$"
    j = i + len(fence)
    while True:
        j = text.find(fence, j)
        if j == -1:
            return None
        if text[j - 1] != "\\":
            return j + len(fence)
        j += 1


def _brace_end(text: str, open_at: int) -> int | None:
    """Index of the `}` that closes the `{` at `open_at`, counting nested braces."""
    depth = 0
    for j in range(open_at, len(text)):
        c = text[j]
        if c == "\\":
            continue
        if c == "{" and text[j - 1] != "\\":
            depth += 1
        elif c == "}" and text[j - 1] != "\\":
            depth -= 1
            if depth == 0:
                return j
    return None


def _state_at(text: str, i: int) -> str | None:
    return next((s for s in STATES if text.startswith(s, i)), None)


# --- \ce{} → Pandoc -------------------------------------------------------------------------------

_CE_CHARGE = re.compile(r"\d*[+-]")


def ce_to_pandoc(md: str) -> str:
    r"""Rewrite every `\ce{…}` in `md` as Pandoc Markdown.

    `$…$` maths and all other text stay as they are.
    """
    out: list[str] = []
    i = 0
    while i < len(md):
        math_end = _math_end(md, i)
        if math_end is not None:
            out.append(md[i:math_end])
            i = math_end
            continue
        if md.startswith("\\ce{", i):
            close = _brace_end(md, i + 3)
            if close is not None:
                out.append(_ce_body_to_pandoc(md[i + 4 : close]))
                i = close + 1
                continue
        out.append(md[i])
        i += 1
    return "".join(out)


def _ce_body_to_pandoc(body: str) -> str:
    # Keep the original spacing between tokens.
    return "".join(
        part if part.isspace() or not part else _OPERATORS.get(part) or _species_to_pandoc(part)
        for part in re.split(r"(\s+)", body)
    )


def _species_to_pandoc(token: str) -> str:
    if token in STATES:
        return token
    out: list[str] = []
    i = 0
    # A leading coefficient stays full size: 2H2O → 2H~2~O.
    while i < len(token) and token[i].isdigit():
        out.append(token[i])
        i += 1
    # True right after a letter or a closing bracket: digits there are subscripts.
    after_atom = False
    while i < len(token):
        c = token[i]
        if c.isdigit():
            j = i
            while j < len(token) and token[j].isdigit():
                j += 1
            out.append(f"~{token[i:j]}~" if after_atom else token[i:j])
            i = j
            continue
        if c == "(" and (state := _state_at(token, i)):
            out.append(state)
            i += len(state)
            after_atom = False
            continue
        if c == "^":
            charge, i = _read_charge(token, i + 1)
            if charge is None:
                out.append("\\^")
                after_atom = False
                continue
            out.append(f"^{charge.replace('-', _MINUS)}^")
            after_atom = False
            continue
        if c in "+-" and (i + 1 == len(token) or _state_at(token, i + 1)):
            # A trailing sign is a charge (Na+, NO3-, Cl-(aq)).
            # A sign inside a formula is a bond (CH3-CH3).
            out.append(f"^{c.replace('-', _MINUS)}^")
            i += 1
            after_atom = False
            continue
        out.append(c)
        after_atom = c.isalpha() or c in ")]"
        i += 1
    return "".join(out)


def _read_charge(token: str, i: int) -> tuple[str | None, int]:
    """Read a charge after `^`: `2-`, `+`, or braced `{2-}`. Returns (charge, index after it)."""
    if i < len(token) and token[i] == "{":
        close = _brace_end(token, i)
        if close is not None:
            return token[i + 1 : close], close + 1
        return None, i
    m = _CE_CHARGE.match(token, i)
    if m:
        return m.group(), m.end()
    return None, i


# --- Pandoc → \ce{} -------------------------------------------------------------------------------

_COEFFICIENT = re.compile(r"\d+")
_WS = re.compile(r"[ \t]+(?:\n[ \t]*)?|\n[ \t]*")  # spaces, or one line wrap; never a blank line
_SUB = re.compile(r"~(\d+)~")
_SUP = re.compile(r"\^([^\s^]+)\^")
_CHARGE = re.compile(rf"(\d*)([+\-{_MINUS}])")


def pandoc_to_ce(md: str) -> str:
    r"""Wrap each chemical-looking run of Pandoc Markdown (`2H~2~ + O~2~ → 2H~2~O`) in one `\ce{}`.

    A run is species joined by `+` or an arrow, with states and `↑`/`↓` after them. It's chemistry
    only if it has a subscript, a charge or an arrow somewhere; `NaCl` alone, or `In` in a sentence,
    stays plain text.
    `$…$` maths and text already in `\ce{}` are left alone.
    """
    out: list[str] = []
    i = 0
    while i < len(md):
        math_end = _math_end(md, i)
        if math_end is not None:
            out.append(md[i:math_end])
            i = math_end
            continue
        if md.startswith("\\ce{", i) and (close := _brace_end(md, i + 3)) is not None:
            out.append(md[i : close + 1])
            i = close + 1
            continue
        if _at_word_start(md, i) and (run := _read_run(md, i)) is not None:
            end, pieces, chemical = run
            out.append("\\ce{" + "".join(pieces) + "}" if chemical else md[i:end])
            i = end
            continue
        out.append(md[i])
        i += 1
    return "".join(out)


def _at_word_start(text: str, i: int) -> bool:
    return i == 0 or not (text[i - 1].isalnum() or text[i - 1] in "~^\\")


def _read_run(text: str, i: int) -> tuple[int, list[str], bool] | None:
    """Read species (op species)* from `i`. Returns (end, `\\ce{}` pieces, chemical?) or None."""
    first = _read_species(text, i)
    if first is None:
        return None
    end, ce, chemical = first
    pieces = [ce]
    while True:
        ws = _WS.match(text, end)
        if ws is None:
            break
        j = ws.end()
        # A state or a gas/precipitate mark after the species: `H~2~O (l)`, `H~2~ ↑`.
        if state := _state_at(text, j):
            pieces += [ws.group(), state]
            end = j + len(state)
            continue
        if j < len(text) and text[j] in _REVERSE_MARKS and _at_word_end(text, j + 1):
            pieces += [ws.group(), _REVERSE_MARKS[text[j]]]
            end, chemical = j + 1, True
            continue
        # An operator, then another species.
        op = text[j] if j < len(text) else ""
        ws2 = _WS.match(text, j + 1) if op in _REVERSE_OPERATORS else None
        nxt = _read_species(text, ws2.end()) if ws2 else None
        if nxt is None:
            break
        pieces += [ws.group(), _REVERSE_OPERATORS[op], ws2.group(), nxt[1]]
        end = nxt[0]
        chemical = chemical or nxt[2] or op != "+"
    return end, pieces, chemical


def _at_word_end(text: str, i: int) -> bool:
    return i >= len(text) or not (text[i].isalnum() or text[i] in "~^")


def _read_species(text: str, i: int) -> tuple[int, str, bool] | None:
    """Read one species in Pandoc Markdown.

    Returns (end, `\\ce{}` text, has a subscript or charge?), or None.
    """
    out: list[str] = []
    marked = False
    m = _COEFFICIENT.match(text, i)
    if m:
        out.append(m.group())
        i = m.end()
    start = i
    depth = 0
    after_atom = False
    while i < len(text):
        c = text[i]
        if c.isupper():
            symbol = text[i : i + 2] if text[i : i + 2] in ELEMENTS else text[i]
            if symbol not in ELEMENTS:
                return None
            out.append(symbol)
            i += len(symbol)
            after_atom = True
            continue
        if c == "e" and i == start and _SUP.match(text, i + 1):  # an electron, e^−^
            out.append("e")
            i += 1
            after_atom = True
            continue
        if after_atom and (sub := _SUB.match(text, i)):
            out.append(sub.group(1))
            i = sub.end()
            marked = True
            continue
        if after_atom and (sup := _SUP.match(text, i)):
            charge = _CHARGE.fullmatch(sup.group(1))
            if charge is None:
                return None
            digits, sign = charge.group(1), charge.group(2).replace(_MINUS, "-")
            out.append(f"^{digits}{sign}" if digits else sign)
            i = sup.end()
            marked = True
            after_atom = False
            continue
        if state := _state_at(text, i):
            if i == start or depth:
                return None
            out.append(state)
            i += len(state)
            break
        if c in "([" or text.startswith("\\[", i):
            out.append("[" if c == "\\" else c)
            i += 2 if c == "\\" else 1
            depth += 1
            after_atom = False
            continue
        if (c in ")]" or text.startswith("\\]", i)) and depth:
            out.append("]" if c == "\\" else c)
            i += 2 if c == "\\" else 1
            depth -= 1
            after_atom = True
            continue
        if c in "-=" and after_atom and re.match(r"[A-Z(]", text[i + 1 : i + 2]):
            out.append(c)  # a bond: CH~3~-CH~3~, CH~2~=CH~2~
            i += 1
            after_atom = False
            continue
        break
    if i == start or depth or not _at_word_end(text, i):
        return None
    return i, "".join(out), marked
