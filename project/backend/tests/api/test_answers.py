"""Answer writes and status changes over HTTP (T05). The rules themselves are tested in
`tests/bank/`; these check the routes reach them and answer in the contract shapes.
"""

from datetime import timedelta

from sqlalchemy import update

from app.bank.models import (
    AnswerStyle,
    QuestionOrigin,
    SourceKind,
    VerificationEvent,
    VerificationMethod,
)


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


async def test_draft_is_not_built_yet(auth_client, api_bank):
    question = await _question(api_bank)
    response = await auth_client.post(
        f"/questions/{question.id}/answers", json={"style": "short", "draft": True}
    )
    assert response.status_code == 501
    assert response.json()["error"]["code"] == "not_yet"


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
