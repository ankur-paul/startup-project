import shutil

import pytest

from app.papers.chem import ce_to_pandoc, pandoc_to_ce

# Every case is a single \ce{} expression in the form we write, so the round trip must give it
# back exactly.
TABLE = [
    # formulas
    (r"\ce{H2O}", "H~2~O"),
    (r"\ce{H2SO4}", "H~2~SO~4~"),
    (r"\ce{C6H12O6}", "C~6~H~12~O~6~"),
    (r"\ce{CH3CH2OH}", "CH~3~CH~2~OH"),
    (r"\ce{Fe2O3}", "Fe~2~O~3~"),
    (r"\ce{Ca(OH)2}", "Ca(OH)~2~"),
    (r"\ce{(NH4)2SO4}", "(NH~4~)~2~SO~4~"),
    (r"\ce{Al2(SO4)3}", "Al~2~(SO~4~)~3~"),
    (r"\ce{K4[Fe(CN)6]}", "K~4~[Fe(CN)~6~]"),
    # ions
    (r"\ce{Na+}", "Na^+^"),
    (r"\ce{Cl-}", "Cl^−^"),
    (r"\ce{NH4+}", "NH~4~^+^"),
    (r"\ce{NO3-}", "NO~3~^−^"),
    (r"\ce{SO4^2-}", "SO~4~^2−^"),
    (r"\ce{PO4^3-}", "PO~4~^3−^"),
    (r"\ce{Fe^3+}", "Fe^3+^"),
    (r"\ce{[Cu(NH3)4]^2+}", "[Cu(NH~3~)~4~]^2+^"),
    # coefficients
    (r"\ce{2H2O}", "2H~2~O"),
    (r"\ce{3(NH4)2SO4}", "3(NH~4~)~2~SO~4~"),
    # arrows
    (r"\ce{2H2 + O2 -> 2H2O}", "2H~2~ + O~2~ → 2H~2~O"),
    (r"\ce{N2 + 3H2 <=> 2NH3}", "N~2~ + 3H~2~ ⇌ 2NH~3~"),
    (r"\ce{Cu <- Cu^2+ + 2e-}", "Cu ← Cu^2+^ + 2e^−^"),
    (r"\ce{CH4 + 2O2 -> CO2 + 2H2O}", "CH~4~ + 2O~2~ → CO~2~ + 2H~2~O"),
    (
        r"\ce{MnO4- + 8H+ + 5e- -> Mn^2+ + 4H2O}",
        "MnO~4~^−^ + 8H^+^ + 5e^−^ → Mn^2+^ + 4H~2~O",
    ),
    (r"\ce{CH2=CH2 + H2 -> CH3-CH3}", "CH~2~=CH~2~ + H~2~ → CH~3~-CH~3~"),
    # states
    (r"\ce{Na+(aq) + Cl-(aq)}", "Na^+^(aq) + Cl^−^(aq)"),
    (r"\ce{H2O(l) -> H2O(g)}", "H~2~O(l) → H~2~O(g)"),
    (r"\ce{CaCO3(s) -> CaO(s) + CO2(g)}", "CaCO~3~(s) → CaO(s) + CO~2~(g)"),
    (r"\ce{Zn(s) + CuSO4(aq) -> ZnSO4(aq) + Cu(s)}", "Zn(s) + CuSO~4~(aq) → ZnSO~4~(aq) + Cu(s)"),
    # gas and precipitate
    (r"\ce{Zn + 2HCl -> ZnCl2 + H2 ^}", "Zn + 2HCl → ZnCl~2~ + H~2~ ↑"),
    (r"\ce{Ag+ + Cl- -> AgCl v}", "Ag^+^ + Cl^−^ → AgCl ↓"),
    (r"\ce{BaCl2 + Na2SO4 -> BaSO4 v + 2NaCl}", "BaCl~2~ + Na~2~SO~4~ → BaSO~4~ ↓ + 2NaCl"),
    # arrows with conditions: a Word equation, the condition above the arrow (as in the dev bank)
    (
        r"\ce{CH3COCH3 ->[NaBH4] CH3CH(OH)CH3}",
        r"CH~3~COCH~3~ $\overset{\mathrm{NaBH_{4}}}{\rightarrow}$ CH~3~CH(OH)CH~3~",
    ),
    (
        r"\ce{CH3CH2Br + KOH ->[\Delta] CH2=CH2 + KBr + H2O}",
        r"CH~3~CH~2~Br + KOH $\overset{\Delta}{\rightarrow}$ CH~2~=CH~2~ + KBr + H~2~O",
    ),
    (
        r"\ce{(CH3)3C-Br ->[slow] (CH3)3C+ + Br-}",
        r"(CH~3~)~3~C-Br $\overset{\mathrm{slow}}{\rightarrow}$ (CH~3~)~3~C^+^ + Br^−^",
    ),
    (
        r"\ce{CH3CHO + HCN ->[OH-] CH3CH(OH)CN}",
        r"CH~3~CHO + HCN $\overset{\mathrm{OH^{-}}}{\rightarrow}$ CH~3~CH(OH)CN",
    ),
    (
        r"\ce{CH4 ->[H2O][\Delta] CO2}",
        r"CH~4~ $\underset{\Delta}{\overset{\mathrm{H_{2}O}}{\rightarrow}}$ CO~2~",
    ),
    (r"\ce{CH4 ->[][hot] 2CO2}", r"CH~4~ $\underset{\mathrm{hot}}{\rightarrow}$ 2CO~2~"),
    (
        r"\ce{N2 + 3H2 <=>[Fe] 2NH3}",
        r"N~2~ + 3H~2~ $\overset{\mathrm{Fe}}{\rightleftharpoons}$ 2NH~3~",
    ),
    (
        r"\ce{CH4 ->[H2O, heat] CO2}",
        r"CH~4~ $\overset{\mathrm{H_{2}O,}\ \mathrm{heat}}{\rightarrow}$ CO~2~",
    ),
    (
        r"\ce{CH4 <-[SO4^2-] CO2}",
        r"CH~4~ $\overset{\mathrm{SO_{4}^{2-}}}{\leftarrow}$ CO~2~",
    ),
]


@pytest.mark.parametrize(("ce", "pandoc"), TABLE)
def test_ce_to_pandoc(ce: str, pandoc: str) -> None:
    assert ce_to_pandoc(ce) == pandoc


@pytest.mark.parametrize(("ce", "pandoc"), TABLE)
def test_pandoc_to_ce(ce: str, pandoc: str) -> None:
    assert pandoc_to_ce(pandoc) == ce


@pytest.mark.parametrize(("ce", "pandoc"), TABLE)
def test_round_trip(ce: str, pandoc: str) -> None:
    assert pandoc_to_ce(ce_to_pandoc(ce)) == ce


@pytest.mark.parametrize(
    ("ce", "pandoc"),
    [
        (r"\ce{SO4^{2-}}", "SO~4~^2−^"),  # braced charge, nested braces
        (r"\ce{Fe^{3+}}", "Fe^3+^"),
        (r"\ce{H2O (l)}", "H~2~O (l)"),  # state as its own token
        (r"\ce{NaCl}", "NaCl"),
        (
            r"\ce{CH3CHO + HCN ->[OH^-] CH3CH(OH)CN}",
            r"CH~3~CHO + HCN $\overset{\mathrm{OH^{-}}}{\rightarrow}$ CH~3~CH(OH)CN",
        ),
        (r"\ce{CH4 ->[{dil. HCl}] CO2}", r"CH~4~ $\overset{\text{dil. HCl}}{\rightarrow}$ CO~2~"),
        (r"\ce{O2 ->[$h\nu$] 2O}", r"O~2~ $\overset{h\nu}{\rightarrow}$ 2O"),
        (r"\ce{O2 ->[x]2O}", r"O~2~ $\overset{\mathrm{x}}{\rightarrow}$ 2O"),  # `$` before a digit
        (r"\ce{\Delta H}", "Δ H"),
        (r"\ce{CH3CH2\overset{+}{C}HCH3}", "CH~3~CH~2~C^+^HCH~3~"),  # from the dev bank
        (
            r"\ce{CH3CH2Br + KOH(alc) ->[\Delta] CH2=CH2}",
            r"CH~3~CH~2~Br + KOH(alc) $\overset{\Delta}{\rightarrow}$ CH~2~=CH~2~",
        ),
    ],
)
def test_ce_to_pandoc_other_spellings(ce: str, pandoc: str) -> None:
    assert ce_to_pandoc(ce) == pandoc


def test_ce_to_pandoc_leaves_text_and_maths_alone() -> None:
    md = r"Find $x^2 + y_2$ when \ce{H2SO4} reacts. $S_N1$ costs \$5."
    assert ce_to_pandoc(md) == r"Find $x^2 + y_2$ when H~2~SO~4~ reacts. $S_N1$ costs \$5."


@pytest.mark.parametrize(
    ("md", "pandoc"),
    [
        # from the dev bank
        (r"Rate $= k[\ce{(CH3)3CBr}]$.", r"Rate $= k[\mathrm{(CH_{3})_{3}CBr}]$."),
        (r"$$\ce{H2O}$$", r"$$\mathrm{H_{2}O}$$"),
        (
            r"$\ce{2H2 + O2 -> 2H2O}$",
            r"$\mathrm{2H_{2}}\ +\ \mathrm{O_{2}}\ \rightarrow\ \mathrm{2H_{2}O}$",
        ),
        (r"$\ce{SO4^2- + Na+(aq)}$", r"$\mathrm{SO_{4}^{2-}}\ +\ \mathrm{Na^{+}(aq)}$"),
        (
            r"$\ce{A ->[\Delta] B v}$",
            r"$\mathrm{A}\ \overset{\Delta}{\rightarrow}\ \mathrm{B}\ \downarrow$",
        ),
    ],
)
def test_ce_inside_maths_becomes_tex(md: str, pandoc: str) -> None:
    assert ce_to_pandoc(md) == pandoc


def test_ce_to_pandoc_several_and_unclosed() -> None:
    assert ce_to_pandoc(r"\ce{H2} and \ce{O2}") == "H~2~ and O~2~"
    assert ce_to_pandoc(r"broken \ce{H2O") == r"broken \ce{H2O"


@pytest.mark.parametrize(
    ("pandoc", "ce"),
    [
        ("Water is H~2~O.", r"Water is \ce{H2O}."),
        # "In" is indium, but it isn't joined to the formula.
        ("In H~2~O, the bond", r"In \ce{H2O}, the bond"),
        (
            "Q1. Balance 2H~2~ + O~2~ → 2H~2~O and explain.",
            r"Q1. Balance \ce{2H2 + O2 -> 2H2O} and explain.",
        ),
        ("NaCl dissolves; Na and Cl are elements.", "NaCl dissolves; Na and Cl are elements."),
        ("C + O is not marked", "C + O is not marked"),
        ("10^3^ J K^−1^ mol^−1^ and cm^3^", "10^3^ J K^−1^ mol^−1^ and cm^3^"),
        ("x~i~ and $x^{2}$ and \\ce{H2O}", "x~i~ and $x^{2}$ and \\ce{H2O}"),
        ("H~2~O-based", r"\ce{H2O}-based"),
    ],
)
def test_pandoc_to_ce_in_text(pandoc: str, ce: str) -> None:
    assert pandoc_to_ce(pandoc) == ce


@pytest.mark.parametrize(
    ("pandoc", "ce"),
    [
        # What Pandoc reads back from the Word equation of an arrow with conditions.
        (r"CH~4~ $\overset{NaBH_{4}}{\rightarrow}$ CO~2~", r"\ce{CH4 ->[NaBH4] CO2}"),
        (
            r"CH~4~ $\underset{\Delta}{\overset{H_{2}O}{\rightarrow}}$ CO~2~",
            r"\ce{CH4 ->[H2O][\Delta] CO2}",
        ),
        (r"CH~4~ $\underset{hot}{\rightarrow}$ CO~2~", r"\ce{CH4 ->[][hot] CO2}"),
        (r"CH~4~ $\overset{SO_{4}^{2 -}}{\leftarrow}$ CO~2~", r"\ce{CH4 <-[SO4^2-] CO2}"),
        (r"CH~4~ $\overset{H_{2}O,\ heat}{\rightarrow}$ CO~2~", r"\ce{CH4 ->[H2O, heat] CO2}"),
        (r"CH~4~ $\overset{\text{dil. HCl}}{\rightarrow}$ CO~2~", r"\ce{CH4 ->[dil. HCl] CO2}"),
        (r"N~2~ $\overset{\Delta H}{\rightleftharpoons}$ O~2~", r"\ce{N2 <=>[\Delta H] O2}"),
        (
            r"H~2~ $\overset{\left\lbrack Cu\left( NH_{3} \right)_{4} \right\rbrack^{2 +}}"
            r"{\rightarrow}$ O~2~",
            r"\ce{H2 ->[[Cu(NH3)4]^2+] O2}",
        ),
        # Other maths between species stays maths.
        (r"H~2~ $x^{2}$ O~2~", r"\ce{H2} $x^{2}$ \ce{O2}"),
        (r"H~2~ $\overset{a}{b}$ O~2~", r"\ce{H2} $\overset{a}{b}$ \ce{O2}"),
    ],
)
def test_pandoc_to_ce_reads_arrows_with_conditions(pandoc: str, ce: str) -> None:
    assert pandoc_to_ce(pandoc) == ce


def test_pandoc_to_ce_reads_pandoc_escapes_and_line_wraps() -> None:
    # What Pandoc writes when it reads a .docx back: escaped brackets, and long lines wrapped.
    assert pandoc_to_ce("and \\[Cu(NH~3~)~4~\\]^2+^ here") == r"and \ce{[Cu(NH3)4]^2+} here"
    assert pandoc_to_ce("Zn + 2HCl →\nZnCl~2~ + H~2~ ↑") == "\\ce{Zn + 2HCl ->\nZnCl2 + H2 ^}"
    assert pandoc_to_ce("H~2~O\n\nO~2~") == "\\ce{H2O}\n\n\\ce{O2}"


needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="Pandoc isn't installed")


@needs_pandoc
def test_docx_has_real_subscripts(tmp_path) -> None:
    import docx
    import pypandoc

    path = tmp_path / "chem.docx"
    pypandoc.convert_text(
        ce_to_pandoc(r"Burn it: \ce{CH4 + 2O2 -> CO2 + 2H2O}, then \ce{SO4^2-}."),
        "docx",
        format="markdown",
        outputfile=str(path),
    )
    runs = [run for p in docx.Document(str(path)).paragraphs for run in p.runs]
    assert any(run.font.subscript and run.text == "4" for run in runs)
    assert any(run.font.superscript and run.text == "2−" for run in runs)


@needs_pandoc
def test_round_trip_through_docx(tmp_path) -> None:
    import pypandoc

    path = tmp_path / "chem.docx"
    md = "\n\n".join(ce for ce, _ in TABLE)
    pypandoc.convert_text(ce_to_pandoc(md), "docx", format="markdown", outputfile=str(path))
    back = pypandoc.convert_file(str(path), "markdown", extra_args=["--wrap=none"]).strip()
    assert pandoc_to_ce(back).split("\n\n") == [ce for ce, _ in TABLE]
