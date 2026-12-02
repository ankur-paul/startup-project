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
| `->`, `<=>`, `<-`, `<->` | `→`, `⇌`, `←`, `↔` |
| `->[NaBH4]`        | `$\overset{\mathrm{NaBH_{4}}}{\rightarrow}$` |
| `->[a][b]`         | `$\underset{\mathrm{b}}{\overset{\mathrm{a}}{\rightarrow}}$` |
| ` ^ `, ` v `       | ` ↑ `, ` ↓ `         |
| `(aq)` `(s)` `(l)` `(g)` | unchanged      |
| `\Delta`, `\overset{+}{C}` | `Δ`, `C^+^` |

An arrow with conditions becomes TeX maths, which Pandoc writes as a Word equation (the condition
above the arrow, the second one below) and as MathML in the Preview. Pandoc reads that equation
back from Word as `$\overset{NaBH_{4}}{\rightarrow}$`, and `pandoc_to_ce` turns it into the arrow
again. A `\ce{}` inside `$…$` (`$k[\ce{(CH3)3CBr}]$`) becomes TeX (`\mathrm{(CH_{3})_{3}CBr}`);
that one comes back from Word as plain maths.

A `\ce{}` with no subscript, charge or arrow (`\ce{NaCl}`) comes back from Word as plain `NaCl`:
nothing in the text says it was chemistry.
"""

import re
from collections.abc import Callable

STATES = ("(aq)", "(s)", "(l)", "(g)")

# \ce{} token → Pandoc text. Whole whitespace-separated tokens only, as in mhchem.
_OPERATORS = {"->": "→", "<=>": "⇌", "<-": "←", "<->": "↔", "+": "+", "^": "↑", "v": "↓"}
_REVERSE_OPERATORS = {"→": "->", "⇌": "<=>", "←": "<-", "↔": "<->", "+": "+"}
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

# An arrow token, with up to two `[…]` conditions straight after it: `->[above][below]`.
_ARROW = re.compile(r"<=>|<->|->|<-")
_TEX_ARROWS = {
    "->": r"\rightarrow",
    "<-": r"\leftarrow",
    "<=>": r"\rightleftharpoons",
    "<->": r"\leftrightarrow",
}

# The Greek letters a `\ce{}` may use outside maths (`\ce{\Delta H}`), as text for Pandoc.
_GREEK = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "Delta": "Δ", "lambda": "λ",
    "mu": "μ", "nu": "ν", "pi": "π", "sigma": "σ",
}  # fmt: skip
_MACRO = re.compile(r"\\([A-Za-z]+)")


def ce_to_pandoc(md: str) -> str:
    r"""Rewrite every `\ce{…}` in `md` as Pandoc Markdown.

    A `\ce{}` inside `$…$` maths becomes TeX (`\mathrm{H_{2}O}`), so Pandoc can turn the maths into
    a Word equation; the rest of the maths, and all other text, stay as they are.
    """
    out: list[str] = []
    i = 0
    while i < len(md):
        math_end = _math_end(md, i)
        if math_end is not None:
            out.append(_ce_in_math_to_tex(md[i:math_end]))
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


def _ce_in_math_to_tex(math: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(math):
        if math.startswith("\\ce{", i) and (close := _brace_end(math, i + 3)) is not None:
            out.append(_ce_body_to_tex(math[i + 4 : close]))
            i = close + 1
            continue
        out.append(math[i])
        i += 1
    return "".join(out)


type _Token = tuple[str, str, list[str]]  # (kind: space | arrow | word, text, arrow conditions)


def _ce_tokens(body: str) -> list[_Token]:
    """Whitespace, arrows with their conditions, and words (species, `+`, `^`, `v`, states)."""
    tokens: list[_Token] = []
    i = 0
    while i < len(body):
        if body[i].isspace():
            j = i
            while j < len(body) and body[j].isspace():
                j += 1
            tokens.append(("space", body[i:j], []))
            i = j
            continue
        if m := _ARROW.match(body, i):
            j, conditions = m.end(), []
            while len(conditions) < 2 and j < len(body) and body[j] == "[":
                close = _bracket_end(body, j)
                if close is None:
                    break
                conditions.append(body[j + 1 : close])
                j = close + 1
            if j == len(body) or body[j].isspace() or conditions:
                tokens.append(("arrow", m.group(), conditions))
                i = j
                continue
        j = i
        while j < len(body) and not body[j].isspace():
            j += 1
        tokens.append(("word", body[i:j], []))
        i = j
    return tokens


def _bracket_end(text: str, open_at: int) -> int | None:
    """Index of the `]` that closes the `[` at `open_at`, counting nested `[]` and `{}`."""
    depth = 0
    for j in range(open_at, len(text)):
        if text[j] in "[{":
            depth += 1
        elif text[j] in "]}":
            depth -= 1
            if depth == 0:
                return j if text[j] == "]" else None
    return None


def _ce_body_to_pandoc(body: str) -> str:
    out: list[str] = []
    tokens = _ce_tokens(body)
    for k, (kind, text, conditions) in enumerate(tokens):
        if kind == "space":
            out.append(text)  # keep the original spacing between tokens
        elif kind == "arrow" and any(conditions):
            # An arrow with its conditions above and below it, as a Word equation. A closing `$`
            # right before a digit isn't one, so `->[x]2H2O` gets a space.
            out.append(f"${_arrow_to_tex(text, conditions)}$")
            if k + 1 < len(tokens) and tokens[k + 1][1][:1].isdigit():
                out.append(" ")
        elif kind == "arrow":
            out.append(_OPERATORS[text])
        else:
            out.append(_OPERATORS.get(text) or _species_to_pandoc(text))
    return "".join(out)


def _ce_body_to_tex(body: str) -> str:
    r"""A `\ce{}` body as TeX maths: `2H2 + O2 -> 2H2O` → `\mathrm{2H_{2}}\ +\ …`."""
    out: list[str] = []
    for kind, text, conditions in _ce_tokens(body):
        if kind == "space":
            out.append(r"\ ")
        elif kind == "arrow":
            out.append(_arrow_to_tex(text, conditions))
        else:
            out.append(_TEX_OPERATORS.get(text) or _species_to_tex(text))
    return "".join(out)


_TEX_OPERATORS = {"+": "+", "^": r"\uparrow", "v": r"\downarrow"}


def _arrow_to_tex(arrow: str, conditions: list[str]) -> str:
    r"""`->[NaBH4][b]` → `\underset{\mathrm{b}}{\overset{\mathrm{NaBH_{4}}}{\rightarrow}}`."""
    tex = _TEX_ARROWS[arrow]
    above, below = (conditions + ["", ""])[:2]
    if above:
        tex = rf"\overset{{{_condition_to_tex(above)}}}{{{tex}}}"
    if below:
        tex = rf"\underset{{{_condition_to_tex(below)}}}{{{tex}}}"
    return tex


def _condition_to_tex(condition: str) -> str:
    """An arrow condition is `\\ce{}` text too (`NaBH4`, `OH-`, `\\Delta`); `$…$` in it is maths
    and `{…}` is plain text (`{dil. HCl}`)."""
    out: list[str] = []
    i = 0
    while i < len(condition):
        math_end = _math_end(condition, i)
        if math_end is not None and not condition.startswith("$$", i):
            out.append(condition[i + 1 : math_end - 1])
            i = math_end
            continue
        if _group_start(condition, i) and (close := _brace_end(condition, i)) is not None:
            out.append(r"\text{" + condition[i + 1 : close] + "}")
            i = close + 1
            continue
        j = i + 1
        while j < len(condition) and condition[j] != "$" and not _group_start(condition, j):
            j += 1
        out.append(_ce_body_to_tex(condition[i:j]))
        i = j
    return "".join(out)


def _group_start(text: str, i: int) -> bool:
    """A `{` that starts a word (`{dil. HCl}`), not an argument (`\\overset{+}{C}`)."""
    return text[i] == "{" and (i == 0 or text[i - 1].isspace())


def _species_to_pandoc(token: str) -> str:
    return _species(token, _pandoc_sub, _pandoc_sup, _pandoc_macro, "\\^")


def _species_to_tex(token: str) -> str:
    if token in STATES:
        return rf"\mathrm{{{token}}}"
    if _MACRO.fullmatch(token):
        return token  # \Delta
    text = _species(token, lambda n: f"_{{{n}}}", lambda c: f"^{{{c}}}", _tex_macro, r"\wedge")
    return rf"\mathrm{{{_tex_escape(text)}}}"


def _pandoc_sub(digits: str) -> str:
    return f"~{digits}~"


def _pandoc_sup(charge: str) -> str:
    return f"^{charge.replace('-', _MINUS)}^"


def _pandoc_macro(token: str, i: int) -> tuple[str, int]:
    r"""A TeX command inside a `\ce{}` outside maths: `\Delta` → `Δ`, `\overset{+}{C}` → `C^+^`.
    Anything else stays as written."""
    m = _MACRO.match(token, i)
    if m is None:
        return "\\", i + 1
    if m.group(1) in _GREEK:
        return _GREEK[m.group(1)], m.end()
    if m.group(1) == "overset" and (args := _brace_args(token, m.end(), 2)) is not None:
        (above, base), end = args
        return base + _pandoc_sup(above), end
    return m.group(), m.end()


def _tex_macro(token: str, i: int) -> tuple[str, int]:
    """In TeX a command and its `{…}` arguments are copied as written."""
    m = _MACRO.match(token, i)
    if m is None:
        return "\\", i + 1
    end = m.end()
    while end < len(token) and token[end] == "{" and (close := _brace_end(token, end)):
        end = close + 1
    return token[i:end], end


def _brace_args(text: str, i: int, count: int) -> tuple[list[str], int] | None:
    args = []
    for _ in range(count):
        if i >= len(text) or text[i] != "{" or (close := _brace_end(text, i)) is None:
            return None
        args.append(text[i + 1 : close])
        i = close + 1
    return args, i


_TEX_SPECIAL = re.compile(r"(?<!\\)([%#&$])")


def _tex_escape(text: str) -> str:
    return _TEX_SPECIAL.sub(r"\\\1", text)


def _species(
    token: str,
    sub: Callable[[str], str],
    sup: Callable[[str], str],
    macro: Callable[[str, int], tuple[str, int]],
    caret: str,
) -> str:
    """One species, with subscripts, charges and TeX commands written by `sub`, `sup`, `macro`."""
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
            out.append(sub(token[i:j]) if after_atom else token[i:j])
            i = j
            continue
        if c == "\\":
            text, i = macro(token, i)
            out.append(text)
            after_atom = False
            continue
        if c == "(" and (state := _state_at(token, i)):
            out.append(state)
            i += len(state)
            after_atom = False
            continue
        if c == "^":
            charge, i = _read_charge(token, i + 1)
            if charge is None:
                out.append(caret)
                after_atom = False
                continue
            out.append(sup(charge))
            after_atom = False
            continue
        if c in "+-" and (i + 1 == len(token) or _state_at(token, i + 1)):
            # A trailing sign is a charge (Na+, NO3-, Cl-(aq)).
            # A sign inside a formula is a bond (CH3-CH3).
            out.append(sup(c))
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
        op = _read_operator(text, j)
        ws2 = _WS.match(text, op[1]) if op else None
        nxt = _read_species(text, ws2.end()) if op and ws2 else None
        if op is None or ws2 is None or nxt is None:
            break
        pieces += [ws.group(), op[0], ws2.group(), nxt[1]]
        end = nxt[0]
        chemical = chemical or nxt[2] or op[0] != "+"
    return end, pieces, chemical


def _read_operator(text: str, i: int) -> tuple[str, int] | None:
    """`+`, an arrow, or an arrow with conditions written as maths. Returns (`\\ce{}`, end)."""
    if i < len(text) and text[i] in _REVERSE_OPERATORS:
        return _REVERSE_OPERATORS[text[i]], i + 1
    math_end = _math_end(text, i) if i < len(text) else None
    if math_end is None or text.startswith("$$", i):
        return None
    arrow = _tex_arrow_to_ce(text[i + 1 : math_end - 1])
    return (arrow, math_end) if arrow else None


_TEX_TO_ARROW = {tex: arrow for arrow, tex in _TEX_ARROWS.items()}


def _tex_arrow_to_ce(tex: str) -> str | None:
    r"""`\underset{b}{\overset{NaBH_{4}}{\rightarrow}}`, as Pandoc reads it back from Word, →
    `->[NaBH4][b]`. None if the maths isn't an arrow."""
    above = below = ""
    tex = tex.strip()
    for command in (r"\underset", r"\overset"):
        args = _brace_args(tex, len(command), 2) if tex.startswith(command) else None
        if args is None:
            continue
        (condition, inner), end = args
        if tex[end:].strip():
            return None
        if command == r"\underset":
            below = condition
        else:
            above = condition
        tex = inner.strip()
    arrow = _TEX_TO_ARROW.get(tex)
    if arrow is None:
        return None
    if below:
        return f"{arrow}[{_tex_to_ce(above)}][{_tex_to_ce(below)}]"
    return f"{arrow}[{_tex_to_ce(above)}]" if above else arrow


_TEX_GROUPS = [
    (re.compile(r"_\{(\d+)\}"), r"\1"),
    (re.compile(r"\^\{(\d*)([+\-−])\}"), lambda m: f"^{m[1]}{m[2]}" if m[1] else m[2]),
    (re.compile(r"\\mathrm\{([^{}]*)\}"), r"\1"),
]
_TEX_BRACKETS = {r"\left\lbrack": "[", r"\right\rbrack": "]", r"\left(": "(", r"\right)": ")"}


def _tex_to_ce(tex: str) -> str:
    r"""An arrow condition in TeX, back to `\ce{}` text: `SO_{4}^{2 -}` → `SO4^2-`.

    Plain spaces mean nothing in TeX maths; `\ ` is a real one.
    """
    for command, bracket in _TEX_BRACKETS.items():
        tex = tex.replace(command, bracket)
    texts: list[str] = []

    def keep(m: re.Match[str]) -> str:
        texts.append(m[1])
        return f"\x00{len(texts) - 1}\x00"

    tex = re.sub(r"\\text\{([^{}]*)\}", keep, tex)  # spaces in \text{} are real
    tex = tex.replace("\\ ", "\x01")
    tex = re.sub(r"(\\[A-Za-z]+)\s+(?=[A-Za-z])", "\\1\x01", tex)  # `\Delta H` keeps its space
    tex = re.sub(r"\s+", "", tex).replace("\x01", " ").replace(_MINUS, "-")
    tex = re.sub(r"\x00(\d+)\x00", lambda m: texts[int(m[1])], tex)
    changed = True
    while changed:
        before = tex
        for pattern, repl in _TEX_GROUPS:
            tex = pattern.sub(repl, tex)
        changed = tex != before
    return tex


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
