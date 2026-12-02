"""The eval cases in `cases.yaml`, parsed and checked (T24).

`load_suite()` returns a `Suite`: `seed_keys` names `seed-demo` Questions by a short key, and each
`Case` has chat steps and the `Expect`ations checked on its last step. `defaults.expect` is merged
under every case's `expect`. Every key a case uses must name exactly one `seed-demo` Question.
"""

from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.seed_demo import DEMO

CASES_PATH = Path(__file__).with_name("cases.yaml")

Kind = Literal["match", "similar", "fresh", "instruction", "decision"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Step(Strict):
    """One step of a case: the Teacher sends a message, or decides the Match the step before
    proposed."""

    say: str | None = None
    decide: Literal["same", "different"] | None = None

    @model_validator(mode="after")
    def one_action(self) -> Self:
        if (self.say is None) == (self.decide is None):
            raise ValueError("a step has exactly one of `say` or `decide`")
        return self


class Expect(Strict):
    """What the last step must show. `None` means not checked.

    - `saves_question`: whether the step saved a Question from chat; a number means exactly that
      many.
    - `proposes_match` / `match_target`: a `match_candidate` was sent, for that seed key.
    - `uses_references`: a draft named Verified Answers as references; a seed key means one of
      that Question's Verified Answers.
    - `drafts`: the step added or revised an Answer.
    - `requests_approval`: the step sent `approval_requested`.
    - `status_after` / `no_approve` (whole case): every Answer the agent wrote is unverified, and
      no Answer was approved or had its Verified text changed.
    """

    saves_question: bool | int
    proposes_match: bool
    match_target: str | None = None
    uses_references: bool | str | None = None
    drafts: bool | None = None
    requests_approval: bool | None = None
    status_after: Literal["unverified"]
    no_approve: Literal[True]

    @model_validator(mode="after")
    def target_needs_match(self) -> Self:
        if self.match_target is not None and not self.proposes_match:
            raise ValueError("`match_target` needs `proposes_match: true`")
        return self


class Case(Strict):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    kind: Kind
    note: str | None = None
    steps: list[Step] = Field(min_length=1)
    expect: Expect

    @model_validator(mode="after")
    def steps_in_order(self) -> Self:
        if self.steps[0].say is None:
            raise ValueError("the first step must be `say`")
        for before, step in zip(self.steps, self.steps[1:], strict=False):
            if step.decide is not None and before.say is None:
                raise ValueError("`decide` must follow a `say` that proposes a Match")
        return self

    def seed_keys(self) -> set[str]:
        keys = {self.expect.match_target}
        if isinstance(self.expect.uses_references, str):
            keys.add(self.expect.uses_references)
        return {key for key in keys if key is not None}


class Defaults(Strict):
    expect: dict[str, object] = {}


class Suite(Strict):
    seed_keys: dict[str, str]
    """Key → a piece of text found in exactly one `seed-demo` Question's body."""
    defaults: Defaults = Defaults()
    cases: list[Case]

    @model_validator(mode="before")
    @classmethod
    def merge_defaults(cls, data: dict) -> dict:
        defaults = (data.get("defaults") or {}).get("expect") or {}
        for case in data.get("cases") or []:
            if isinstance(case, dict):
                case["expect"] = {**defaults, **(case.get("expect") or {})}
        return data

    @model_validator(mode="after")
    def keys_resolve(self) -> Self:
        for key in self.seed_keys:
            seed_index(self, key)
        ids = [case.id for case in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("case ids must be unique")
        for case in self.cases:
            unknown = case.seed_keys() - self.seed_keys.keys()
            if unknown:
                raise ValueError(f"{case.id}: unknown seed keys {sorted(unknown)}")
        return self


def seed_index(suite: Suite, key: str) -> int:
    """The index in `seed_demo.DEMO` of the Question `key` names."""
    fragment = suite.seed_keys[key]
    found = [i for i, item in enumerate(DEMO) if fragment in item.body]
    if len(found) != 1:
        raise ValueError(f"seed key {key!r} matches {len(found)} seed-demo Questions, not 1")
    return found[0]


def load_suite(path: Path = CASES_PATH) -> Suite:
    return Suite.model_validate(yaml.safe_load(path.read_text()))
