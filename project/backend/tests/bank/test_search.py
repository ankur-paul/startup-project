"""Bank search (T09): keyword and trigram legs fused with RRF; filters; hidden Questions."""

import uuid

import pytest

from app.bank import search
from app.bank.models import AnswerStyle, Question, QuestionOrigin, Teacher, VerificationStatus
from app.bank.normalize import normalize
from app.bank.search import RRF_K, Candidate, QuestionFilters, fuse
from app.bank.service import AgentBank, TeacherBank

MANUAL = QuestionOrigin.manual
HALO = "Haloalkanes"

BANK = {
    "tert": r"Explain why tert-butyl bromide, \ce{(CH3)3CBr}, undergoes SN1 hydrolysis faster "
    r"than methyl bromide, \ce{CH3Br}.",
    "ethyl": r"Write the mechanism of the SN2 reaction of \ce{CH3CH2Br} with aqueous \ce{OH-}.",
    "order": r"Arrange in increasing order of SN2 reactivity: \ce{CH3Br}, \ce{(CH3)2CHBr}, "
    r"\ce{(CH3)3CBr}.",
    "butane": "What is the major product when 2-bromobutane is heated with alcoholic KOH?",
    "cannizzaro": "What is the Cannizzaro reaction? Give the equation for methanal.",
    "aldol": r"Write the aldol condensation of ethanal, \ce{CH3CHO}, in dilute \ce{NaOH}.",
}


@pytest.fixture
async def bank(teacher_bank: TeacherBank) -> dict[str, Question]:
    chapters = {"cannizzaro": "Aldehydes", "aldol": "Aldehydes"}
    return {
        key: await teacher_bank.create_question(body, MANUAL, chapter=chapters.get(key, HALO))
        for key, body in BANK.items()
    }


def _keys(bank: dict[str, Question], questions: list[Question]) -> list[str]:
    by_id = {q.id: key for key, q in bank.items()}
    return [by_id[q.id] for q in questions]


async def test_t_butyl_finds_tert_butyl_first(bank, teacher_bank, agent_bank):
    for searcher in (teacher_bank, agent_bank):
        found = await searcher.search("t-butyl bromide")
        assert _keys(bank, found)[0] == "tert"


async def test_formula_finds_ethyl_bromide_first(bank, teacher_bank):
    found = await teacher_bank.search(r"\ce{CH3CH2Br}")
    assert _keys(bank, found)[0] == "ethyl"


async def test_formula_without_ce_finds_ethyl_bromide_too(bank, teacher_bank):
    found = await teacher_bank.search("CH3CH2Br")
    assert _keys(bank, found)[0] == "ethyl"


async def test_keyword_query(bank, db_session, bank_teacher):
    candidates = await search.search(db_session, bank_teacher.id, "Cannizzaro methanal")
    assert candidates[0].question_id == bank["cannizzaro"].id
    assert candidates[0].legs["keyword"] == 1


async def test_unrelated_query_finds_nothing(bank, teacher_bank):
    assert await teacher_bank.search("Nernst equation for a galvanic cell") == []


async def test_blank_query_finds_nothing(bank, teacher_bank):
    assert await teacher_bank.search("   ") == []


async def test_limit(bank, teacher_bank):
    assert set(_keys(bank, await teacher_bank.search("SN2"))) == {"ethyl", "order"}
    assert len(await teacher_bank.search("SN2", limit=1)) == 1


async def test_filters_combine_with_q(bank, teacher_bank, bank_action):
    in_aldehydes = await teacher_bank.search(
        r"\ce{CH3CHO} aldol", filters=QuestionFilters(chapter="Aldehydes")
    )
    assert "aldol" in _keys(bank, in_aldehydes)
    in_halo = await teacher_bank.search(r"\ce{CH3CHO} aldol", filters=QuestionFilters(chapter=HALO))
    assert "aldol" not in _keys(bank, in_halo)

    await teacher_bank.save_answer(
        bank_action, bank["ethyl"].id, AnswerStyle.short, "One step.", approve=True
    )
    verified = QuestionFilters(status=VerificationStatus.verified)
    assert _keys(bank, await teacher_bank.search("SN2", filters=verified)) == ["ethyl"]


async def test_deleted_and_merged_never_appear(bank, teacher_bank, agent_bank, bank_action):
    await teacher_bank.delete_question(bank_action, bank["tert"].id)
    bank["order"].merged_into_id = bank["ethyl"].id
    await teacher_bank.session.flush()
    for searcher in (teacher_bank, agent_bank):
        assert "tert" not in _keys(bank, await searcher.search("t-butyl bromide"))
        assert _keys(bank, await searcher.search("SN2")) == ["ethyl"]


async def test_only_the_teachers_own_questions(bank, db_session):
    other = Teacher(email=f"{uuid.uuid4()}@example.com", password_hash="x", name="Other")
    db_session.add(other)
    await db_session.flush()
    assert await AgentBank(db_session, other.id).search("t-butyl bromide") == []


def test_rrf_on_a_hand_built_example():
    a, b, c, d = (uuid.uuid4() for _ in range(4))
    legs = {"keyword": [a, b, c], "trigram": [c, a], "vector": [d]}
    fused = fuse(legs, limit=3)
    # a: 1/61 + 1/62 > c: 1/63 + 1/61 > d: 1/61 > b: 1/62 (cut by the limit)
    assert [x.question_id for x in fused] == [a, c, d]
    assert fused[0] == Candidate(a, 1 / (RRF_K + 1) + 1 / (RRF_K + 2), {"keyword": 1, "trigram": 2})
    assert fused[1].legs == {"keyword": 3, "trigram": 1}
    assert fused[2].legs == {"vector": 1}


def test_rrf_agreement_beats_one_top_rank():
    a, b = uuid.uuid4(), uuid.uuid4()
    fused = fuse({"keyword": [a, b], "trigram": [b]}, limit=8)
    assert [x.question_id for x in fused] == [b, a]


async def test_vector_leg_is_empty_until_t10(bank, db_session, bank_teacher):
    candidates = await search.search(db_session, bank_teacher.id, "t-butyl bromide")
    assert all("vector" not in c.legs for c in candidates)


async def test_trigram_similarity(bank, db_session):
    tert = bank["tert"]
    assert await search.trigram_similarity(db_session, tert.id, tert.normalized_text) == 1.0
    reworded = normalize(BANK["tert"].replace("tert-butyl", "t-butyl"))
    assert 0.6 < await search.trigram_similarity(db_session, tert.id, reworded) < 1.0
    unrelated = normalize(BANK["cannizzaro"])
    assert await search.trigram_similarity(db_session, tert.id, unrelated) < 0.2
