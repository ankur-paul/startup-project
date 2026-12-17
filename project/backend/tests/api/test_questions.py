"""`/questions`: list, filters and search, detail, tags, delete (T05, T09)."""

import uuid

from app.bank.models import (
    AnswerStyle,
    QuestionLink,
    QuestionLinkKind,
    QuestionOrigin,
    SourceKind,
    VerificationStatus,
)
from app.papers.models import Paper, PaperItem

SHORT = AnswerStyle.short
MANUAL = QuestionOrigin.manual


async def test_detail_has_answers_links_and_papers(
    auth_client, db_session, teacher, api_bank, api_action
):
    question = await api_bank.create_question(
        r"Write the SN1 hydrolysis of \ce{(CH3)3CBr}.",
        MANUAL,
        chapter="Haloalkanes",
        topics=["SN1"],
    )
    other = await api_bank.create_question("Define SN2.", MANUAL)
    answer = await api_bank.save_answer(api_action, question.id, SHORT, "Two steps.", approve=True)
    paper = Paper(teacher_id=teacher.id, title="Unit test")
    db_session.add(paper)
    await db_session.flush()
    db_session.add_all(
        [
            PaperItem(paper_id=paper.id, position=0, question_id=question.id, style=SHORT),
            QuestionLink(
                question_id=other.id, other_question_id=question.id, kind=QuestionLinkKind.similar
            ),
        ]
    )
    await db_session.flush()

    response = await auth_client.get(f"/questions/{question.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["body"] == r"Write the SN1 hydrolysis of \ce{(CH3)3CBr}."
    assert (body["chapter"], body["topics"]) == ("Haloalkanes", ["SN1"])
    assert body["similarQuestionIds"] == [str(other.id)]
    assert body["usedInPaperIds"] == [str(paper.id)]
    [out] = body["answers"]
    assert out["id"] == str(answer.id)
    assert out["questionId"] == str(question.id)
    assert (out["style"], out["status"], out["source"]) == ("short", "verified", "teacher")
    assert (out["body"], out["version"]) == ("Two steps.", 1)
    assert out["customStyleName"] is None and out["derivedFromAnswerId"] is None
    assert out["webSources"] == []
    # The link is symmetric.
    other_body = (await auth_client.get(f"/questions/{other.id}")).json()
    assert other_body["similarQuestionIds"] == [str(question.id)]


async def test_unknown_question_is_404(auth_client):
    response = await auth_client.get(f"/questions/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_patch_tags_changes_only_what_is_sent(auth_client, api_bank):
    question = await api_bank.create_question(
        "Define a buffer.", MANUAL, chapter="Equilibrium", topics=["buffers"]
    )
    url = f"/questions/{question.id}"

    response = await auth_client.patch(url, json={"topics": ["buffers", "pH"]})
    assert response.status_code == 200
    assert (response.json()["chapter"], response.json()["topics"]) == (
        "Equilibrium",
        ["buffers", "pH"],
    )

    response = await auth_client.patch(url, json={"chapter": "Ionic equilibrium"})
    assert response.json()["chapter"] == "Ionic equilibrium"
    assert response.json()["topics"] == ["buffers", "pH"]

    response = await auth_client.patch(url, json={"chapter": None})
    assert response.json()["chapter"] is None
    assert (await auth_client.get(url)).json()["topics"] == ["buffers", "pH"]


async def test_delete_hides_the_question(auth_client, api_bank):
    question = await api_bank.create_question("Define a catalyst.", MANUAL)
    kept = await api_bank.create_question("Define an inhibitor.", MANUAL)

    response = await auth_client.delete(f"/questions/{question.id}")

    assert response.status_code == 204
    assert (await auth_client.get(f"/questions/{question.id}")).status_code == 404
    assert (await auth_client.delete(f"/questions/{question.id}")).status_code == 404
    listed = [q["id"] for q in (await auth_client.get("/questions")).json()]
    assert listed == [str(kept.id)]


async def test_merged_question_is_hidden(auth_client, db_session, api_bank):
    stored = await api_bank.create_question("Define molarity.", MANUAL)
    alias = await api_bank.create_question("What is molarity?", MANUAL)
    alias.merged_into_id = stored.id
    await db_session.flush()

    assert (await auth_client.get(f"/questions/{alias.id}")).status_code == 404
    assert [q["id"] for q in (await auth_client.get("/questions")).json()] == [str(stored.id)]


async def test_list_is_newest_first_with_filters(auth_client, api_bank, api_agent_bank, api_action):
    sn1 = await api_bank.create_question(
        "Define SN1.", MANUAL, chapter="Haloalkanes", topics=["SN1", "kinetics"]
    )
    aldol = await api_bank.create_question(
        "Define aldol condensation.", MANUAL, chapter="Aldehydes", topics=["aldol"]
    )
    bare = await api_bank.create_question("Define Kc.", MANUAL, chapter="Equilibrium")
    await api_bank.save_answer(api_action, sn1.id, SHORT, "Two steps.", approve=True)
    await api_agent_bank.add_draft_answer(aldol.id, AnswerStyle.detailed, "A draft.", SourceKind.ai)

    async def ids(**params) -> list[str]:
        response = await auth_client.get("/questions", params=params)
        assert response.status_code == 200
        return [q["id"] for q in response.json()]

    assert await ids() == [str(bare.id), str(aldol.id), str(sn1.id)]
    assert await ids(status="verified") == [str(sn1.id)]
    assert await ids(status="unverified") == [str(aldol.id)]
    assert await ids(chapter="Haloalkanes") == [str(sn1.id)]
    assert await ids(topic="kinetics") == [str(sn1.id)]
    assert await ids(style="detailed") == [str(aldol.id)]
    assert await ids(style="detailed", status="verified") == []
    assert await ids(status="none") == [str(bare.id)]  # "Needs an answer"
    assert await ids(status="none", style="detailed") == [str(bare.id), str(sn1.id)]
    assert await ids(status="none", chapter="Haloalkanes") == []
    bad = await auth_client.get("/questions", params={"status": "approved"})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"


async def test_q_searches_best_first_with_filters(auth_client, api_bank, api_action):
    methyl = await api_bank.create_question(
        r"Why does methyl bromide, \ce{CH3Br}, react by SN2?", MANUAL, chapter="Haloalkanes"
    )
    tert = await api_bank.create_question(
        r"Explain why tert-butyl bromide, \ce{(CH3)3CBr}, undergoes SN1 hydrolysis.",
        MANUAL,
        chapter="Haloalkanes",
    )
    await api_bank.create_question("Define aldol condensation.", MANUAL, chapter="Aldehydes")

    async def ids(**params) -> list[str]:
        response = await auth_client.get("/questions", params=params)
        assert response.status_code == 200
        return [q["id"] for q in response.json()]

    assert (await ids(q="t-butyl bromide"))[0] == str(tert.id)
    assert await ids(q="t-butyl bromide", chapter="Aldehydes") == []
    assert await ids(q="SN2") == [str(methyl.id)]
    await api_bank.save_answer(api_action, tert.id, SHORT, "Ionisation first.", approve=True)
    assert await ids(q="bromide", status="verified") == [str(tert.id)]
    assert len(await ids(q="  ")) == 3  # a blank q lists everything
    assert set(await ids(q="bromide", status="none")) == {str(methyl.id)}


async def test_another_teachers_question_is_404(auth_client, teacher_bank):
    question = await teacher_bank.create_question("Define pH.", MANUAL)
    assert (await auth_client.get(f"/questions/{question.id}")).status_code == 404
    assert (await auth_client.get("/questions")).json() == []


async def test_tags_are_the_distinct_chapters_and_topics_sorted_ignoring_case(
    auth_client, api_bank, api_action, teacher_bank
):
    await api_bank.create_question("Define SN1.", MANUAL, chapter="Haloalkanes", topics=["SN1"])
    await api_bank.create_question(
        "Define SN2.", MANUAL, chapter="Haloalkanes", topics=["SN2", "kinetics"]
    )
    await api_bank.create_question("Define aldol.", MANUAL, chapter="Aldehydes", topics=["aldol"])
    await api_bank.create_question("Define Kc.", MANUAL)  # no chapter, no topics
    gone = await api_bank.create_question(
        "Define pH.", MANUAL, chapter="Equilibrium", topics=["pH"]
    )
    await api_bank.delete_question(api_action, gone.id)
    await teacher_bank.create_question("Theirs.", MANUAL, chapter="Theirs", topics=["theirs"])

    response = await auth_client.get("/tags")

    assert response.status_code == 200
    assert response.json() == {
        "chapters": ["Aldehydes", "Haloalkanes"],
        "topics": ["aldol", "kinetics", "SN1", "SN2"],
    }


async def test_tags_when_the_bank_is_empty(auth_client):
    assert (await auth_client.get("/tags")).json() == {"chapters": [], "topics": []}


async def test_list_pages_with_limit_and_offset(auth_client, api_bank):
    made = [await api_bank.create_question(f"Define term {i}.", MANUAL) for i in range(5)]
    newest_first = [str(q.id) for q in reversed(made)]

    async def get(**params):
        return await auth_client.get("/questions", params=params)

    page = await get(limit=2, offset=2)
    assert page.status_code == 200
    assert [q["id"] for q in page.json()] == newest_first[2:4]
    assert [q["id"] for q in (await get(limit=2)).json()] == newest_first[:2]
    assert [q["id"] for q in (await get(limit=100, offset=4)).json()] == newest_first[4:]
    assert [q["id"] for q in (await get(offset=3)).json()] == newest_first[
        3:
    ]  # allowed, not useful
    assert [q["id"] for q in (await get()).json()] == newest_first  # without limit: every one
    for bad in ({"limit": 0}, {"limit": 101}, {"limit": 2, "offset": -1}):
        response = await get(**bad)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"


async def test_search_ignores_limit_and_offset(auth_client, api_bank):
    for i in range(3):
        await api_bank.create_question(f"Why is bromide {i} a good leaving group?", MANUAL)
    response = await auth_client.get("/questions", params={"q": "bromide", "limit": 1, "offset": 2})
    assert response.status_code == 200
    assert len(response.json()) == 3


async def test_no_chapter_lists_questions_without_a_chapter(auth_client, api_bank):
    loose = await api_bank.create_question("Define Kc.", MANUAL)
    await api_bank.create_question("Define SN1.", MANUAL, chapter="Haloalkanes")

    response = await auth_client.get("/questions", params={"no_chapter": "true"})
    assert [q["id"] for q in response.json()] == [str(loose.id)]
    searched = await auth_client.get("/questions", params={"no_chapter": "true", "q": "Define"})
    assert [q["id"] for q in searched.json()] == [str(loose.id)]
    both = await auth_client.get(
        "/questions", params={"no_chapter": "true", "chapter": "Haloalkanes"}
    )
    assert both.status_code == 422
    assert both.json()["error"]["code"] == "validation_error"


async def test_chapters_count_questions_and_what_needs_attention(
    auth_client, db_session, api_bank, api_agent_bank, api_action, teacher_bank
):
    # Haloalkanes: all Verified; Verified + Unverified (needs attention); no Answer (needs it too).
    done = await api_bank.create_question("Define SN1.", MANUAL, chapter="Haloalkanes")
    await api_bank.save_answer(api_action, done.id, SHORT, "Two steps.", approve=True)
    mixed = await api_bank.create_question("Define SN2.", MANUAL, chapter="Haloalkanes")
    await api_bank.save_answer(api_action, mixed.id, SHORT, "One step.", approve=True)
    await api_agent_bank.add_draft_answer(mixed.id, AnswerStyle.detailed, "A draft.", SourceKind.ai)
    await api_bank.create_question("Define E1.", MANUAL, chapter="Haloalkanes")
    # aldehydes (lower case, sorts before Haloalkanes ignoring case): one Used Unreviewed.
    used = await api_bank.create_question("Define aldol.", MANUAL, chapter="aldehydes")
    answer = await api_bank.save_answer(api_action, used.id, SHORT, "Enolate attack.", approve=True)
    answer.status = VerificationStatus.used_unreviewed
    # Electrochemistry: all Verified.
    cell = await api_bank.create_question("Define EMF.", MANUAL, chapter="Electrochemistry")
    await api_bank.save_answer(api_action, cell.id, SHORT, "Potential difference.", approve=True)
    # No chapter.
    await api_bank.create_question("Define Kc.", MANUAL)
    # Not counted: deleted, merged, another Teacher's.
    gone = await api_bank.create_question("Define pH.", MANUAL, chapter="Haloalkanes")
    await api_bank.delete_question(api_action, gone.id)
    alias = await api_bank.create_question("What is SN1?", MANUAL, chapter="Haloalkanes")
    alias.merged_into_id = done.id
    await teacher_bank.create_question("Theirs.", MANUAL, chapter="Haloalkanes")
    await db_session.flush()

    response = await auth_client.get("/chapters")

    assert response.status_code == 200
    assert response.json() == [
        {"chapter": "aldehydes", "questionCount": 1, "toCheckCount": 1},
        {"chapter": "Electrochemistry", "questionCount": 1, "toCheckCount": 0},
        {"chapter": "Haloalkanes", "questionCount": 3, "toCheckCount": 2},
        {"chapter": None, "questionCount": 1, "toCheckCount": 1},
    ]


async def test_chapters_when_the_bank_is_empty(auth_client):
    assert (await auth_client.get("/chapters")).json() == []
