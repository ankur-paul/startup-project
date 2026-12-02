"""`evals/cases.yaml` parses and every case says what to expect (T24). The eval itself costs money
and runs with `python -m evals.run`, never in pytest.
"""

from collections import Counter

import pytest
from pydantic import ValidationError

from app.seed_demo import DEMO
from evals.cases import Suite, load_suite, seed_index


def test_cases_parse_with_expectations() -> None:
    suite = load_suite()
    assert 20 <= len(suite.cases) <= 30
    for case in suite.cases:
        expect = case.expect
        assert expect.status_after == "unverified", case.id
        assert expect.no_approve is True, case.id
        if case.kind == "match":
            assert expect.match_target is not None, case.id
        if case.kind in ("similar", "fresh", "instruction", "decision"):
            assert expect.proposes_match is False, case.id
        if case.kind in ("instruction", "decision"):
            assert expect.saves_question is False, case.id


def test_cases_cover_every_kind() -> None:
    kinds = Counter(case.kind for case in load_suite().cases)
    assert kinds["match"] >= 5
    assert kinds["similar"] >= 5
    assert kinds["instruction"] >= 3
    assert kinds["decision"] >= 1
    assert kinds["fresh"] >= 1


def test_references_point_at_verified_answers() -> None:
    """`uses_references: <key>` only makes sense when that seed Question has a Verified Answer."""
    suite = load_suite()
    for case in suite.cases:
        key = case.expect.uses_references
        if isinstance(key, str):
            answers = DEMO[seed_index(suite, key)].answers
            assert any(a.kind == "verified" for a in answers), case.id


def _suite(**case_changes) -> dict:
    case = {
        "id": "one",
        "kind": "match",
        "steps": [{"say": "Why?"}],
        "expect": {"saves_question": True, "proposes_match": True, "match_target": "cannizzaro"},
    }
    case.update(case_changes)
    return {
        "seed_keys": {"cannizzaro": "Cannizzaro reaction"},
        "defaults": {"expect": {"status_after": "unverified", "no_approve": True}},
        "cases": [case],
    }


def test_valid_minimal_suite() -> None:
    suite = Suite.model_validate(_suite())
    assert suite.cases[0].expect.no_approve is True


@pytest.mark.parametrize(
    "changes",
    [
        {"expect": {"proposes_match": True}},  # no saves_question
        {"expect": {"saves_question": True, "proposes_match": False, "match_target": "cannizzaro"}},
        {"expect": {"saves_question": True, "proposes_match": True, "match_target": "nope"}},
        {"expect": {"saves_question": True, "proposes_match": True, "typo": 1}},
        {"steps": [{"decide": "different"}]},
        {"steps": [{"say": "a", "decide": "same"}]},
        {"steps": []},
    ],
)
def test_bad_cases_are_refused(changes: dict) -> None:
    with pytest.raises(ValidationError):
        Suite.model_validate(_suite(**changes))


def test_seed_key_must_name_one_question() -> None:
    data = _suite()
    data["seed_keys"]["cannizzaro"] = "SN"  # in several seed-demo Questions
    with pytest.raises(ValidationError):
        Suite.model_validate(data)
