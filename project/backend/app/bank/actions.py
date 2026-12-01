"""Proof that the Teacher asked for something (ADR 0001, PLAN.md §3 "Main design rule").

Every `TeacherBank` write takes a `TeacherAction`, and `verification.apply` needs one for every
event the Teacher makes. It can only be built with `TeacherAction.issue(teacher_id, key=ISSUE_KEY)`.

`ISSUE_KEY` is private to this module: only `app/auth/deps.py` (the authenticated HTTP dependency)
and tests import it. Agent code never does; `tests/bank/test_teacher_action.py` scans the source to
keep it so.
"""

from dataclasses import dataclass, field
from uuid import UUID

ISSUE_KEY = object()


@dataclass(frozen=True)
class TeacherAction:
    teacher_id: UUID
    _key: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._key is not ISSUE_KEY:
            raise TypeError(
                "A TeacherAction comes only from TeacherAction.issue(..., key=ISSUE_KEY)"
            )

    @classmethod
    def issue(cls, teacher_id: UUID, *, key: object) -> "TeacherAction":
        return cls(teacher_id, key)
