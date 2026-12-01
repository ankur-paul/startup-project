"""Papers CRUD, reorder and the export check over HTTP (T11)."""

import uuid

import pytest

from app.bank.models import AnswerStyle, QuestionOrigin, Teacher
from app.papers.models import Paper


@pytest.fixture
async def bank(api_bank, api_action):
    """Three Questions: a Verified short Answer, an Unverified short Answer, and no Answer."""

    async def question(body, approve=None):
        q = await api_bank.create_question(body, QuestionOrigin.manual)
        if approve is not None:
            await api_bank.save_answer(api_action, q.id, AnswerStyle.short, "Answer.", approve)
        return q

    return {
        "verified": await question("Why is SN1 faster for 3° halides?", approve=True),
        "unverified": await question("Name the product of \\ce{CH3Br + KOH(aq)}.", approve=False),
        "bare": await question("What is the Finkelstein reaction?"),
    }


def _item(question, style="short", **extra):
    return {"questionId": str(question.id), "answerStyle": style, **extra}


async def _create(auth_client, items, title="Haloalkanes test"):
    response = await auth_client.post("/papers", json={"title": title, "items": items})
    assert response.status_code == 200, response.text
    return response.json()


def _questions(paper):
    return [item["questionId"] for item in paper["items"]]


async def test_create_and_get(auth_client, bank):
    items = [_item(bank["verified"]), _item(bank["unverified"]), _item(bank["bare"])]

    paper = await _create(auth_client, items)

    assert paper["title"] == "Haloalkanes test"
    assert _questions(paper) == [i["questionId"] for i in items]
    assert paper["items"][0]["answerId"] is not None
    assert paper["items"][2]["answerId"] is None  # no Answer in that style
    fetched = (await auth_client.get(f"/papers/{paper['id']}")).json()
    assert fetched == paper


async def test_create_with_no_items(auth_client):
    paper = await _create(auth_client, [])
    assert paper["items"] == []


async def test_list_has_counts(auth_client, bank):
    items = [_item(bank["verified"]), _item(bank["unverified"]), _item(bank["bare"])]
    paper = await _create(auth_client, items)
    await _create(auth_client, [], title="Empty")

    listed = (await auth_client.get("/papers")).json()

    row = next(p for p in listed if p["id"] == paper["id"])
    assert row["title"] == "Haloalkanes test"
    counts = ("questionCount", "verifiedCount", "unverifiedCount", "missingCount")
    assert [row[c] for c in counts] == [3, 1, 1, 1]
    empty = next(p for p in listed if p["title"] == "Empty")
    assert [empty[c] for c in counts] == [0, 0, 0, 0]


async def test_reorder_and_rename_with_put(auth_client, bank):
    paper = await _create(auth_client, [_item(bank["verified"]), _item(bank["unverified"])])
    new_order = [_item(bank["unverified"]), _item(bank["bare"]), _item(bank["verified"])]

    response = await auth_client.put(
        f"/papers/{paper['id']}", json={"title": "Unit test 2", "items": new_order}
    )

    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["title"] == "Unit test 2"
    assert _questions(updated) == [i["questionId"] for i in new_order]
    assert updated["updatedAt"] >= paper["updatedAt"]
    assert (await auth_client.get(f"/papers/{paper['id']}")).json() == updated


async def test_put_can_remove_items(auth_client, bank):
    paper = await _create(auth_client, [_item(bank["verified"]), _item(bank["bare"])])
    response = await auth_client.put(
        f"/papers/{paper['id']}", json={"title": paper["title"], "items": [_item(bank["bare"])]}
    )
    assert _questions(response.json()) == [str(bank["bare"].id)]


async def test_delete(auth_client, bank):
    paper = await _create(auth_client, [_item(bank["verified"])])

    response = await auth_client.delete(f"/papers/{paper['id']}")

    assert response.status_code == 204
    assert (await auth_client.get(f"/papers/{paper['id']}")).status_code == 404
    assert paper["id"] not in [p["id"] for p in (await auth_client.get("/papers")).json()]


async def test_same_question_twice_is_refused(auth_client, bank):
    items = [_item(bank["verified"]), _item(bank["verified"], style="detailed")]
    response = await auth_client.post("/papers", json={"title": "T", "items": items})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "duplicate_item"

    paper = await _create(auth_client, [_item(bank["verified"])])
    response = await auth_client.put(f"/papers/{paper['id']}", json={"title": "T", "items": items})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "duplicate_item"


async def test_unknown_or_deleted_question_is_404(auth_client, bank, api_bank, api_action):
    response = await auth_client.post(
        "/papers",
        json={"title": "T", "items": [{"questionId": str(uuid.uuid4()), "answerStyle": "short"}]},
    )
    assert response.status_code == 404

    await api_bank.delete_question(api_action, bank["bare"].id)
    response = await auth_client.post(
        "/papers", json={"title": "T", "items": [_item(bank["bare"])]}
    )
    assert response.status_code == 404


async def test_a_question_deleted_later_can_stay_in_the_paper(
    auth_client, bank, api_bank, api_action
):
    """Reordering mustn't fail because one of the Paper's Questions left the bank."""
    paper = await _create(auth_client, [_item(bank["bare"]), _item(bank["verified"])])
    await api_bank.delete_question(api_action, bank["bare"].id)

    response = await auth_client.put(
        f"/papers/{paper['id']}",
        json={"title": "T", "items": [_item(bank["verified"]), _item(bank["bare"])]},
    )

    assert response.status_code == 200, response.text


async def test_custom_style_needs_a_name(auth_client, bank):
    response = await auth_client.post(
        "/papers", json={"title": "T", "items": [_item(bank["verified"], style="custom")]}
    )
    assert response.status_code == 422

    paper = await _create(
        auth_client, [_item(bank["verified"], style="custom", customStyleName="CBSE 3-mark")]
    )
    assert paper["items"][0]["customStyleName"] == "CBSE 3-mark"


async def test_blank_title_is_refused(auth_client):
    response = await auth_client.post("/papers", json={"title": "  ", "items": []})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_another_teachers_paper_is_404(auth_client, db_session):
    other = Teacher(email=f"{uuid.uuid4()}@example.com", password_hash="x", name="Other")
    db_session.add(other)
    await db_session.flush()
    paper = Paper(teacher_id=other.id, title="Theirs")
    db_session.add(paper)
    await db_session.flush()

    assert (await auth_client.get(f"/papers/{paper.id}")).status_code == 404
    assert str(paper.id) not in [p["id"] for p in (await auth_client.get("/papers")).json()]


# --- export check ---


async def _export_check(auth_client, paper):
    response = await auth_client.get(f"/papers/{paper['id']}/export-check")
    assert response.status_code == 200, response.text
    return response.json()["unverified"]


async def test_export_check_lists_unverified_and_missing(auth_client, bank):
    paper = await _create(
        auth_client,
        [
            # Verified in short, but the Paper asks for detailed, which has no Answer.
            _item(bank["verified"], style="detailed"),
            _item(bank["unverified"]),
            _item(bank["bare"]),
        ],
    )

    listed = await _export_check(auth_client, paper)

    assert [(i["questionId"], i["answerStyle"]) for i in listed] == [
        (str(bank["verified"].id), "detailed"),
        (str(bank["unverified"].id), "short"),
        (str(bank["bare"].id), "short"),
    ]
    assert listed[0]["answerId"] is None
    assert listed[1]["answerId"] is not None


async def test_export_check_is_empty_when_all_verified(auth_client, bank):
    paper = await _create(auth_client, [_item(bank["verified"])])
    assert await _export_check(auth_client, paper) == []


async def test_revoke_after_adding_shows_in_export_check(auth_client, bank):
    """The Answer is looked up by style at call time, so a later Revoke counts (§4)."""
    paper = await _create(auth_client, [_item(bank["verified"])])
    assert await _export_check(auth_client, paper) == []

    answer_id = paper["items"][0]["answerId"]
    assert (await auth_client.post(f"/answers/{answer_id}/revoke")).status_code == 200

    listed = await _export_check(auth_client, paper)
    assert [i["answerId"] for i in listed] == [answer_id]


async def test_an_answer_written_later_is_picked_up(auth_client, bank):
    paper = await _create(auth_client, [_item(bank["bare"])])

    response = await auth_client.post(
        f"/questions/{bank['bare'].id}/answers",
        json={"style": "short", "body": "Halide exchange in acetone.", "approve": True},
    )

    assert response.status_code == 200
    assert await _export_check(auth_client, paper) == []
    fetched = (await auth_client.get(f"/papers/{paper['id']}")).json()
    assert fetched["items"][0]["answerId"] == response.json()["id"]


async def test_export_check_on_unknown_paper_is_404(auth_client):
    response = await auth_client.get(f"/papers/{uuid.uuid4()}/export-check")
    assert response.status_code == 404
