r"""Normalisation for exact-duplicate detection (PLAN.md §7)."""

from difflib import SequenceMatcher

import pytest
from sqlalchemy import select

from app.bank.models import Question, QuestionOrigin
from app.bank.normalize import normalize


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Q1. (a) Define an SN1 reaction.", "define an sn1 reaction"),
        ("Q.2 Define an SN1 reaction", "define an sn1 reaction"),
        ("Question 3: Define an SN1 reaction", "define an sn1 reaction"),
        ("4) (iv) Define an SN1 reaction!", "define an sn1 reaction"),
        ("(a) Why?\n(b) How?", "why how"),
        ("Define   an\n\tSN1   reaction", "define an sn1 reaction"),
        ("10 g of NaOH is dissolved", "10 g of naoh is dissolved"),
        ("Find the pH of 0.1 M HCl.", "find the ph of 0.1 m hcl"),
        (r"Balance \ce{2H2 + O2 -> 2H2O}.", "balance 2H2+O2->2H2O"),
        (r"\ce{SO4^{2-}}", "SO4^2-"),
    ],
)
def test_cases(raw, expected):
    assert normalize(raw) == expected


def test_numbering_and_spacing_dont_make_a_new_question():
    assert normalize("Q1. (a) Explain Markovnikov's rule.") == normalize(
        "explain markovnikovs rule"
    )


def test_chemistry_spacing_and_unicode_are_standardised():
    assert normalize(r"\ce{N2 + 3H2 <=> 2NH3}") == normalize(r"\ce{N2+3H2 ⇌ 2NH3}")
    assert normalize(r"\ce{SO4^{2-}}") == normalize(r"\ce{SO4^2−}")


def test_different_compounds_are_not_exact_duplicates():
    assert normalize(r"Name \ce{CO}.") != normalize(r"Name \ce{Co}.")
    assert normalize(r"Name \ce{Na+}.") != normalize(r"Name \ce{Na}.")
    assert normalize(r"Name \ce{CH3CH2Br}.") != normalize(r"Name \ce{CH3CH2Cl}.")


def test_tert_butyl_and_t_butyl_are_near_but_not_exact():
    a = normalize("Give the product of tert-butyl bromide with water.")
    b = normalize("Give the product of t-butyl bromide with water.")
    assert a != b
    assert SequenceMatcher(None, a, b).ratio() > 0.9


async def test_saved_on_create(db_session, teacher_bank, agent_bank):
    imported = await teacher_bank.create_question("Q1. Define \\ce{H2O}.", QuestionOrigin.import_)
    chat = await agent_bank.save_question("(a) Define  \\ce{H2 O}")
    for question in (imported, chat):
        stored = await db_session.scalar(
            select(Question.normalized_text).where(Question.id == question.id)
        )
        assert stored == "define H2O"
