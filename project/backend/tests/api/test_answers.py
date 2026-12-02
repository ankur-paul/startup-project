"""Answer writes and status changes over HTTP (T05). The rules themselves are tested in
`tests/bank/`; these check the routes reach them and answer in the contract shapes.
"""

import uuid
from datetime import timedelta

from sqlalchemy import select, update

from app.bank import verification
from app.bank.models import (
    AnswerStyle,
    AnswerVersion,
    QuestionOrigin,
    SourceKind,
    VerificationEvent,
    VerificationMethod,
)
from app.bank.verification import VerificationEventKind
from app.papers.models import Paper, PaperExport

MANUAL = QuestionOrigin.manual


async def _question(api_bank):
    return await api_bank.create_question(
        "Why is SN1 faster for 3° halides?", QuestionOrigin.manual
    )


async def _write(auth_client, question_id, approve, **extra):
    body = {"style": "short", "body": "Carbocation stability.", "approve": approve, **extra}
    response = await auth_client.post(f"/questions/{question_id}/answers", json=body)
    assert response.status_code == 200, response.text
    return response.json()


async def test_write_and_approve_is_verified(auth_client, api_bank):
    question = await _question(api_bank)

    answer = await _write(auth_client, question.id, approve=True)

    assert (answer["status"], answer["source"], answer["version"]) == ("verified", "teacher", 1)
    assert answer["questionId"] == str(question.id)
    assert answer["body"] == "Carbocation stability."
    detail = (await auth_client.get(f"/questions/{question.id}")).json()
    assert [a["id"] for a in detail["answers"]] == [answer["id"]]


async def test_write_unverified_then_approve(auth_client, api_bank):
    question = await _question(api_bank)
    answer = await _write(auth_client, question.id, approve=False)
    assert answer["status"] == "unverified"

    response = await auth_client.post(f"/answers/{answer['id']}/approve")

    assert response.status_code == 200
    assert response.json()["status"] == "verified"


async def test_custom_style_needs_a_name(auth_client, api_bank):
    question = await _question(api_bank)
    body = {"style": "custom", "body": "Board style.", "approve": False}
    response = await auth_client.post(f"/questions/{question.id}/answers", json=body)
    assert response.status_code == 422
    named = await _write(
        auth_client, question.id, approve=False, style="custom", customStyleName="CBSE 3-mark"
    )
    assert (named["style"], named["customStyleName"]) == ("custom", "CBSE 3-mark")


async def test_write_needs_a_body(auth_client, api_bank):
    question = await _question(api_bank)
    response = await auth_client.post(
        f"/questions/{question.id}/answers", json={"style": "short", "body": "  "}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_answer_on_a_deleted_question_is_404(auth_client, api_bank, api_action):
    question = await _question(api_bank)
    await api_bank.delete_question(api_action, question.id)
    response = await auth_client.post(
        f"/questions/{question.id}/answers", json={"style": "short", "body": "x"}
    )
    assert response.status_code == 404


async def test_edit_and_save_as_unverified_is_a_new_unverified_version(auth_client, api_bank):
    question = await _question(api_bank)
    answer = await _write(auth_client, question.id, approve=True)

    response = await auth_client.put(
        f"/answers/{answer['id']}", json={"body": "Hyperconjugation too.", "approve": False}
    )

    assert response.status_code == 200
    edited = response.json()
    assert (edited["status"], edited["version"]) == ("unverified", 2)
    assert edited["body"] == "Hyperconjugation too."


async def test_edit_and_save_and_approve_is_verified(auth_client, api_bank, api_agent_bank):
    question = await _question(api_bank)
    draft = await api_agent_bank.add_draft_answer(
        question.id, AnswerStyle.short, "AI draft.", SourceKind.ai
    )

    response = await auth_client.put(
        f"/answers/{draft.id}", json={"body": "Checked.", "approve": True}
    )

    assert (response.json()["status"], response.json()["version"]) == ("verified", 2)


async def test_revoke(auth_client, api_bank):
    question = await _question(api_bank)
    answer = await _write(auth_client, question.id, approve=True)

    response = await auth_client.post(f"/answers/{answer['id']}/revoke")

    assert response.status_code == 200
    assert response.json()["status"] == "unverified"
    again = await auth_client.post(f"/answers/{answer['id']}/revoke")
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "bad_transition"


async def test_unapprove_inside_the_window(auth_client, api_bank):
    question = await _question(api_bank)
    answer = await _write(auth_client, question.id, approve=False)
    await auth_client.post(f"/answers/{answer['id']}/approve")

    response = await auth_client.post(f"/answers/{answer['id']}/unapprove")

    assert response.status_code == 200
    assert response.json()["status"] == "unverified"


async def test_unapprove_after_the_window_is_409(auth_client, db_session, api_bank):
    question = await _question(api_bank)
    answer = await _write(auth_client, question.id, approve=False)
    await auth_client.post(f"/answers/{answer['id']}/approve")
    await db_session.execute(
        update(VerificationEvent)
        .where(
            VerificationEvent.answer_id == answer["id"],
            VerificationEvent.method == VerificationMethod.approve,
        )
        .values(created_at=VerificationEvent.created_at - timedelta(minutes=6))
    )

    response = await auth_client.post(f"/answers/{answer['id']}/unapprove")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "undo_expired"


async def test_versions_list_grows(auth_client, api_bank):
    question = await _question(api_bank)
    answer = await _write(auth_client, question.id, approve=True)
    url = f"/answers/{answer['id']}"
    await auth_client.put(url, json={"body": "Second.", "approve": False})
    await auth_client.post(f"{url}/approve")

    response = await auth_client.get(f"{url}/versions")

    assert response.status_code == 200
    versions = response.json()
    assert [v["version"] for v in versions] == [1, 2]
    assert [v["body"] for v in versions] == ["Carbocation stability.", "Second."]
    # Version 1 was Verified when it was replaced; version 2 was saved Unverified, then approved.
    assert [v["status"] for v in versions] == ["verified", "verified"]
    assert {v["author"] for v in versions} == {"teacher"}
    assert all(v["webSources"] == [] and v["createdAt"] for v in versions)


async def test_another_teachers_answer_is_404(auth_client, teacher_bank, bank_action):
    question = await teacher_bank.create_question("Define pH.", QuestionOrigin.manual)
    answer = await teacher_bank.save_answer(
        bank_action, question.id, AnswerStyle.short, "-log[H+].", approve=False
    )
    for path in ("approve", "revoke", "unapprove"):
        response = await auth_client.post(f"/answers/{answer.id}/{path}")
        assert response.status_code == 404, path
    response = await auth_client.put(f"/answers/{answer.id}", json={"body": "x", "approve": True})
    assert response.status_code == 404
    assert (await auth_client.get(f"/answers/{answer.id}/versions")).status_code == 404


# --- delete (T27, A34) ---


async def test_delete_removes_the_answer_its_versions_and_events(auth_client, db_session, api_bank):
    question = await _question(api_bank)
    answer = await _write(auth_client, question.id, approve=True)
    await auth_client.put(f"/answers/{answer['id']}", json={"body": "v2", "approve": False})

    response = await auth_client.delete(f"/answers/{answer['id']}")

    assert response.status_code == 204
    assert response.content == b""
    detail = (await auth_client.get(f"/questions/{question.id}")).json()
    assert detail["answers"] == []
    assert (await auth_client.get(f"/answers/{answer['id']}/versions")).status_code == 404
    for table in (AnswerVersion, VerificationEvent):
        rows = await db_session.scalars(select(table).where(table.answer_id == answer["id"]))
        assert list(rows) == [], table
    # The style is free again.
    again = await _write(auth_client, question.id, approve=False)
    assert again["version"] == 1


async def test_delete_unlinks_derived_answers(auth_client, api_bank, api_agent_bank):
    question = await _question(api_bank)
    other = await api_bank.create_question("Why is SN2 slow for 3° halides?", MANUAL)
    source = await _write(auth_client, question.id, approve=True)
    derived = await api_agent_bank.add_draft_answer(
        other.id,
        AnswerStyle.short,
        "Steric hindrance.",
        SourceKind.ai,
        derived_from_answer_id=uuid.UUID(source["id"]),
    )

    assert (await auth_client.delete(f"/answers/{source['id']}")).status_code == 204

    [kept] = (await auth_client.get(f"/questions/{other.id}")).json()["answers"]
    assert (kept["id"], kept["body"]) == (str(derived.id), "Steric hindrance.")
    assert kept["derivedFromAnswerId"] is None


async def test_a_paper_item_whose_answer_was_deleted_shows_missing(auth_client, api_bank):
    question = await _question(api_bank)
    answer = await _write(auth_client, question.id, approve=True)
    item = {"questionId": str(question.id), "answerStyle": "short"}
    paper = (await auth_client.post("/papers", json={"title": "T", "items": [item]})).json()

    assert (await auth_client.delete(f"/answers/{answer['id']}")).status_code == 204

    [after] = (await auth_client.get(f"/papers/{paper['id']}")).json()["items"]
    assert after["answerId"] is None
    [listed] = (await auth_client.get("/papers")).json()
    assert (listed["missingCount"], listed["verifiedCount"]) == (1, 0)
    check = (await auth_client.get(f"/papers/{paper['id']}/export-check")).json()
    assert [i["questionId"] for i in check["unverified"]] == [str(question.id)]


async def test_an_exported_answer_is_kept(auth_client, db_session, teacher, api_bank):
    question = await _question(api_bank)
    answer = await _write(auth_client, question.id, approve=True)
    paper = Paper(teacher_id=teacher.id, title="Sent")
    db_session.add(paper)
    await db_session.flush()
    db_session.add(
        PaperExport(
            paper_id=paper.id,
            question_paper_path="q.docx",
            answer_key_path="k.docx",
            items=[{"answer_id": answer["id"], "answer_version_id": "x", "status": "verified"}],
        )
    )
    await db_session.flush()

    response = await auth_client.delete(f"/answers/{answer['id']}")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "answer_exported"
    assert len((await auth_client.get(f"/questions/{question.id}")).json()["answers"]) == 1


async def test_a_used_unreviewed_answer_is_kept(auth_client, db_session, api_bank, api_action):
    question = await _question(api_bank)
    answer = await api_bank.save_answer(
        api_action, question.id, AnswerStyle.short, "Sent out.", approve=False
    )
    await verification.apply(db_session, answer, VerificationEventKind.export_unreviewed, None)
    await db_session.flush()

    response = await auth_client.delete(f"/answers/{answer.id}")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "answer_exported"


async def test_deleting_another_teachers_answer_is_404(auth_client, teacher_bank, bank_action):
    question = await teacher_bank.create_question("Define pH.", MANUAL)
    answer = await teacher_bank.save_answer(
        bank_action, question.id, AnswerStyle.short, "-log[H+].", approve=False
    )

    response = await auth_client.delete(f"/answers/{answer.id}")

    assert response.status_code == 404
    assert (await teacher_bank.versions(answer.id))[0].body_md == "-log[H+]."
