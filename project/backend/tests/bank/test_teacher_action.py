"""A `TeacherAction` can only be issued with the key, and agent code never holds the key."""

import dataclasses
import uuid
from pathlib import Path

import pytest

from app.bank.actions import ISSUE_KEY, TeacherAction

APP = Path(__file__).resolve().parents[2] / "app"
# The only modules allowed to mention the key (PLAN.md §3, T05).
KEY_HOLDERS = {APP / "bank" / "actions.py", APP / "auth" / "deps.py"}


def test_built_without_the_key_raises():
    with pytest.raises(TypeError):
        TeacherAction(uuid.uuid4())
    with pytest.raises(TypeError):
        TeacherAction(uuid.uuid4(), object())
    with pytest.raises(TypeError):
        TeacherAction.issue(uuid.uuid4())  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        TeacherAction.issue(uuid.uuid4(), key="ISSUE_KEY")


def test_issued_with_the_key():
    teacher_id = uuid.uuid4()
    action = TeacherAction.issue(teacher_id, key=ISSUE_KEY)
    assert action.teacher_id == teacher_id
    assert action == TeacherAction.issue(teacher_id, key=ISSUE_KEY)


def test_cannot_be_changed_after_issue():
    action = TeacherAction.issue(uuid.uuid4(), key=ISSUE_KEY)
    with pytest.raises(dataclasses.FrozenInstanceError):
        action.teacher_id = uuid.uuid4()  # type: ignore[misc]
    with pytest.raises(TypeError):
        dataclasses.replace(action, teacher_id=uuid.uuid4(), _key=None)


def test_no_agent_module_mentions_the_issue_key():
    banned = ("ISSUE_KEY", "TeacherAction.issue", "checked_import_action")  # A23
    offenders = [
        str(path.relative_to(APP.parent))
        for path in (APP / "agent").rglob("*.py")
        if any(word in path.read_text() for word in banned)
    ]
    assert offenders == []


def test_only_the_auth_dependency_mentions_the_issue_key():
    mentions = {path for path in APP.rglob("*.py") if "ISSUE_KEY" in path.read_text()}
    assert mentions <= KEY_HOLDERS, sorted(
        str(p.relative_to(APP.parent)) for p in mentions - KEY_HOLDERS
    )
