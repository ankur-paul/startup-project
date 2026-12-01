"""The verification state machine (PLAN.md §5, ADR 0001).

`apply` is the only code that writes `answer.status`. It checks the move against the §5 table, needs
a `TeacherAction` for every event the Teacher makes, and logs a `verification_event` for each call,
including the ones that leave the status as it was (an Agent revision, Save as Unverified on a Used
Unreviewed Answer), so the log shows who touched every version.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bank.actions import TeacherAction
from app.bank.models import (
    Answer,
    AnswerVersion,
    VerificationActor,
    VerificationEvent,
    VerificationMethod,
    VerificationStatus,
)
from app.config import get_settings
from app.errors import AppError

# The schema's `verification_method` enum holds exactly these kinds (T02).
VerificationEventKind = VerificationMethod

K = VerificationEventKind
V = VerificationStatus.verified
U = VerificationStatus.unverified
UU = VerificationStatus.used_unreviewed
NEW = None  # the Answer is being created

# kind → {from status: to status}. A move missing here is refused. `undo` goes back to the status
# before the Approve, so its target comes from the log (see `_undo_target`).
TRANSITIONS: dict[VerificationEventKind, dict[VerificationStatus | None, VerificationStatus]] = {
    K.ai_draft: {NEW: U},
    K.save_and_approve: {NEW: V, U: V, V: V, UU: V},
    # unverified → unverified isn't a §5 row: the Teacher editing a draft without approving it.
    K.save_unverified: {NEW: U, U: U, V: U, UU: UU},
    K.import_checked: {NEW: V},
    K.import_unchecked: {NEW: U},
    K.approve: {U: V, UU: V},
    K.revoke: {V: U},
    K.undo: {V: V},  # placeholder: the real target is the status before the Approve
    K.export_unreviewed: {U: UU},
    K.agent_revise: {U: U},
}

TEACHER_KINDS = frozenset(
    {K.save_and_approve, K.save_unverified, K.import_checked, K.approve, K.revoke, K.undo}
)


async def apply(
    session: AsyncSession,
    answer: Answer,
    kind: VerificationEventKind,
    actor: TeacherAction | None,
    version: AnswerVersion | None = None,
) -> None:
    """Move `answer` to the status `kind` leads to and log it. `version` is the version the event is
    about (defaults to the Answer's current one). Raises `AppError(409, "bad_transition")` for a
    move §5 doesn't allow.
    """
    if kind in TEACHER_KINDS:
        if not isinstance(actor, TeacherAction):
            raise AppError(403, "forbidden", "Only the Teacher can do that.")
        if actor.teacher_id != answer.teacher_id:
            raise AppError(403, "forbidden", "You can't change that Answer.")

    from_status = answer.status
    allowed = TRANSITIONS[kind]
    if from_status not in allowed:
        raise AppError(409, "bad_transition", _refusal(kind, from_status))
    to_status = await _undo_target(session, answer) if kind == K.undo else allowed[from_status]

    answer.status = to_status
    session.add(
        VerificationEvent(
            answer_id=answer.id,
            from_status=from_status,
            to_status=to_status,
            method=kind,
            actor=VerificationActor.teacher if kind in TEACHER_KINDS else VerificationActor.system,
            answer_version_id=version.id if version is not None else answer.current_version_id,
            # Set here: now() is fixed within a transaction, and undo needs the order.
            created_at=datetime.now(UTC),
        )
    )


async def _undo_target(session: AsyncSession, answer: Answer) -> VerificationStatus:
    """The status before the Approve, if the latest event is an Approve inside the window (A4)."""
    latest = await session.scalar(
        select(VerificationEvent)
        .where(VerificationEvent.answer_id == answer.id)
        .order_by(VerificationEvent.created_at.desc())
        .limit(1)
    )
    window = timedelta(seconds=get_settings().UNDO_WINDOW_SECONDS)
    if (
        latest is None
        or latest.method != K.approve
        or latest.from_status is None
        or latest.created_at < datetime.now(UTC) - window
    ):
        raise AppError(409, "undo_expired", "This Approve can no longer be undone.")
    return latest.from_status


def _refusal(kind: VerificationEventKind, from_status: VerificationStatus | None) -> str:
    where = (
        "a new Answer" if from_status is None else f"a {from_status.value.replace('_', ' ')} Answer"
    )
    return f"Can't {kind.value.replace('_', ' ')} {where}."
