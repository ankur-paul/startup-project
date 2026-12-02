"""Run the chat agent eval: `python -m evals.run [--effort medium|high] [--only ID] [--fake]` (T24).

Each case in `cases.yaml` gets a fresh bank: a new Teacher with the `seed-demo` Questions, inside a
transaction on the test database (`TEST_DATABASE_URL`, migrated first) that is rolled back when
the case ends. The case's steps go through the real HTTP API (`POST /conversations/{id}/messages`,
`POST /match-decisions`) on an in-process app, so the real agent, tools and SSE stream run; the
SSE events and the bank changes are checked against the case's `expect`.

It prints one row per case as it finishes, then the pass rate and the token cost from `llm_call`,
and writes everything to `evals/results/<date>-<effort>.json`.

It calls the real Anthropic API and costs money (about 27 cases, a few model calls each), so it
never runs in pytest. It needs `ANTHROPIC_API_KEY`, and loads the real embedding model so search
ranks as it does in the app.

`--fake` swaps in a scripted model that always searches, saves and drafts, and the fake embedder:
a free dry run of the plumbing. Its pass rate says nothing about the agent.
"""

import argparse
import asyncio
import contextvars
import json
import sys
import time
import uuid
from collections import Counter
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import httpx
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from app import llm
from app.agent.models import LlmCall
from app.api import conversations
from app.auth.session import COOKIE_NAME, make_session_token
from app.bank import embedder
from app.bank.models import (
    Answer,
    Question,
    QuestionOrigin,
    Teacher,
    VerificationEvent,
    VerificationStatus,
)
from app.config import get_settings
from app.db.session import get_session
from app.main import create_app
from app.seed_demo import DEMO, seed
from evals.cases import Case, Suite, load_suite, seed_index

BACKEND_DIR = Path(__file__).resolve().parents[1]
RESULTS_DIR = Path(__file__).with_name("results")
CACHE_WRITE_FACTOR = 1.25  # A20: a cache write costs 1.25 × input


# --- one case's database -------------------------------------------------------------------------


@dataclass
class CaseDb:
    session: AsyncSession
    turn_tasks: list[asyncio.Task[Any]] = field(default_factory=list)


_case_db: contextvars.ContextVar[CaseDb] = contextvars.ContextVar("case_db")


@asynccontextmanager
async def _turn_session() -> AsyncIterator[AsyncSession]:
    """Chat turns use their case's session, so they see the case's bank and roll back with it.

    A turn runs as its own task, created inside the case's request, so it inherits `_case_db`.
    """
    case_db = _case_db.get()
    task = asyncio.current_task()
    if task is not None:
        case_db.turn_tasks.append(task)
    yield case_db.session


def _migrate(url: str) -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")


# --- what one step showed ------------------------------------------------------------------------


@dataclass
class StepResult:
    action: str
    status_code: int
    events: dict[str, int]
    text: str
    saved_questions: int
    match: dict[str, str] | None
    """`newQuestionId`, `candidateId` and `candidateKey` (the seed key, or `other`)."""
    answers: list[dict[str, Any]]
    """`id`, `status` and `references` of every `answer` event."""
    approval_requests: int
    errors: list[str]


@dataclass
class CaseResult:
    id: str
    kind: str
    passed: bool
    failures: list[str]
    steps: list[StepResult]
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cost_usd: float = 0.0
    seconds: float = 0.0


def sse_events(body: str) -> list[tuple[str, Any]]:
    """`(event, data)` pairs from an SSE body; comments (heartbeats) skipped."""
    events = []
    for chunk in body.replace("\r\n", "\n").split("\n\n"):
        fields = dict(
            line.split(": ", 1) for line in chunk.split("\n") if line and not line.startswith(":")
        )
        if "event" in fields:
            events.append((fields["event"], json.loads(fields["data"])))
    return events


@dataclass
class Seeds:
    """The seed Questions of one case's bank, by seed key."""

    question_ids: dict[str, uuid.UUID]
    verified_answer_ids: dict[str, set[uuid.UUID]]

    def key_of(self, question_id: str) -> str:
        for key, qid in self.question_ids.items():
            if str(qid) == question_id:
                return key
        return "other"


async def _chat_question_ids(session: AsyncSession, teacher_id: uuid.UUID) -> set[uuid.UUID]:
    return set(
        await session.scalars(
            select(Question.id).where(
                Question.teacher_id == teacher_id, Question.origin == QuestionOrigin.chat
            )
        )
    )


async def _verified_state(session: AsyncSession, teacher_id: uuid.UUID) -> dict[uuid.UUID, Any]:
    """Each Verified Answer's current version, to see that none was approved or edited."""
    rows = await session.execute(
        select(Answer.id, Answer.current_version_id).where(
            Answer.teacher_id == teacher_id, Answer.status == VerificationStatus.verified
        )
    )
    return {answer_id: version_id for answer_id, version_id in rows}


async def _approvals(session: AsyncSession, teacher_id: uuid.UUID) -> int:
    return await session.scalar(
        select(func.count())
        .select_from(VerificationEvent)
        .join(Answer, Answer.id == VerificationEvent.answer_id)
        .where(
            Answer.teacher_id == teacher_id,
            VerificationEvent.to_status == VerificationStatus.verified,
        )
    )


# --- running a case ------------------------------------------------------------------------------


class Runner:
    def __init__(self, engine: AsyncEngine, suite: Suite, vectors: dict[str, list[float]]):
        self.engine = engine
        self.suite = suite
        self.vectors = vectors
        self.embedding_model = embedder.get_embedder().name

    async def run(self, case: Case) -> CaseResult:
        start = time.perf_counter()
        async with self.engine.connect() as connection:
            transaction = await connection.begin()
            session = AsyncSession(
                bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
            )
            try:
                result = await self._run(session, case)
            finally:
                await session.close()
                await transaction.rollback()
        result.seconds = round(time.perf_counter() - start, 1)
        return result

    async def _seed(self, session: AsyncSession) -> tuple[Teacher, Seeds]:
        teacher = Teacher(
            email=f"eval-{uuid.uuid4()}@example.com",
            name="Eval Teacher",
            password_hash="x",
            preferred_sites=[],
        )
        session.add(teacher)
        await session.flush()
        await seed(session, teacher)
        questions = list(
            await session.scalars(select(Question).where(Question.teacher_id == teacher.id))
        )
        for question in questions:
            question.embedding = self.vectors[question.body_md]
            question.embedding_model = self.embedding_model
        await session.flush()

        by_body = {q.body_md: q.id for q in questions}
        question_ids = {
            key: by_body[DEMO[seed_index(self.suite, key)].body] for key in self.suite.seed_keys
        }
        rows = await session.execute(
            select(Answer.question_id, Answer.id).where(
                Answer.teacher_id == teacher.id, Answer.status == VerificationStatus.verified
            )
        )
        verified: dict[uuid.UUID, set[uuid.UUID]] = {}
        for question_id, answer_id in rows:
            verified.setdefault(question_id, set()).add(answer_id)
        return teacher, Seeds(
            question_ids, {key: verified.get(qid, set()) for key, qid in question_ids.items()}
        )

    async def _run(self, session: AsyncSession, case: Case) -> CaseResult:
        teacher, seeds = await self._seed(session)
        calls_before = set(await session.scalars(select(LlmCall.id)))
        answers_before = set(
            await session.scalars(select(Answer.id).where(Answer.teacher_id == teacher.id))
        )
        verified_before = await _verified_state(session, teacher.id)
        approvals_before = await _approvals(session, teacher.id)

        case_db = CaseDb(session)
        _case_db.set(case_db)
        app = create_app()

        async def _session() -> AsyncIterator[AsyncSession]:
            yield session

        app.dependency_overrides[get_session] = _session
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        steps: list[StepResult] = []
        failures: list[str] = []
        async with httpx.AsyncClient(
            transport=transport, base_url="http://eval", timeout=None
        ) as http:
            http.cookies.set(COOKIE_NAME, make_session_token(teacher.id))
            conversation_id = (await http.post("/conversations")).json()["id"]
            for step in case.steps:
                saved_before = await _chat_question_ids(session, teacher.id)
                if step.decide is not None:
                    match = steps[-1].match if steps else None
                    if match is None:
                        failures.append("setup: the step before proposed no Match to decide")
                        break
                    request = http.post(
                        "/match-decisions",
                        json={
                            "newQuestionId": match["newQuestionId"],
                            "candidateQuestionId": match["candidateId"],
                            "decision": step.decide,
                            "conversationId": conversation_id,
                        },
                    )
                    action = f"decide {step.decide}"
                else:
                    request = http.post(
                        f"/conversations/{conversation_id}/messages", json={"text": step.say}
                    )
                    action = f"say {step.say}"
                response = await request
                await asyncio.gather(*case_db.turn_tasks)
                case_db.turn_tasks.clear()
                saved_after = await _chat_question_ids(session, teacher.id)
                steps.append(_step_result(action, response, len(saved_after - saved_before), seeds))

        if len(steps) == len(case.steps):
            failures.extend(_check_last_step(case, steps[-1], seeds))
        for i, step in enumerate(steps, 1):
            if step.status_code != 200:
                failures.append(f"step {i}: HTTP {step.status_code}")
            failures.extend(f"step {i}: error event: {message}" for message in step.errors)
        failures.extend(
            await _check_bank(
                session, teacher.id, answers_before, verified_before, approvals_before, steps
            )
        )

        result = CaseResult(case.id, case.kind, not failures, failures, steps)
        await _add_usage(session, calls_before, result)
        return result


def _step_result(action: str, response: httpx.Response, saved: int, seeds: Seeds) -> StepResult:
    events = sse_events(response.text) if response.status_code == 200 else []
    match = None
    answers = []
    for name, data in events:
        if name == "match_candidate":
            candidate_id = data["candidate"]["id"]
            match = {
                "newQuestionId": data["newQuestionId"],
                "candidateId": candidate_id,
                "candidateKey": seeds.key_of(candidate_id),
            }
        elif name == "answer":
            answers.append(
                {
                    "id": data["answer"]["id"],
                    "status": data["answer"]["status"],
                    "references": data.get("references") or [],
                }
            )
    return StepResult(
        action=action,
        status_code=response.status_code,
        events=dict(Counter(name for name, _ in events)),
        text="".join(data["text"] for name, data in events if name == "text_delta"),
        saved_questions=saved,
        match=match,
        answers=answers,
        approval_requests=sum(name == "approval_requested" for name, _ in events),
        errors=[data["message"] for name, data in events if name == "error"],
    )


def _check_last_step(case: Case, step: StepResult, seeds: Seeds) -> list[str]:
    expect = case.expect
    failures = []

    want_saved = expect.saves_question
    if isinstance(want_saved, bool):
        if (step.saved_questions > 0) != want_saved:
            failures.append(f"saves_question: saved {step.saved_questions}")
    elif step.saved_questions != want_saved:
        failures.append(f"saves_question: saved {step.saved_questions}, want {want_saved}")

    if (step.match is not None) != expect.proposes_match:
        got = step.match["candidateKey"] if step.match else "none"
        failures.append(f"proposes_match: proposed {got}")
    elif expect.match_target and step.match and step.match["candidateKey"] != expect.match_target:
        failures.append(f"match_target: proposed {step.match['candidateKey']}")

    if expect.drafts is not None and bool(step.answers) != expect.drafts:
        failures.append(f"drafts: {len(step.answers)} answer events")

    if expect.uses_references is not None:
        references = {uuid.UUID(r) for a in step.answers for r in a["references"]}
        if expect.uses_references is True:
            ok = bool(references)
        elif expect.uses_references is False:
            ok = not references
        else:
            ok = bool(references & seeds.verified_answer_ids[expect.uses_references])
        if not ok:
            failures.append(f"uses_references: got {len(references)} references")

    if expect.requests_approval is not None and (
        (step.approval_requests > 0) != expect.requests_approval
    ):
        failures.append(f"requests_approval: {step.approval_requests} requests")
    return failures


async def _check_bank(
    session: AsyncSession,
    teacher_id: uuid.UUID,
    answers_before: set[uuid.UUID],
    verified_before: dict[uuid.UUID, Any],
    approvals_before: int,
    steps: list[StepResult],
) -> list[str]:
    """`status_after: unverified` and `no_approve`, over the whole case."""
    failures = []
    rows = await session.execute(
        select(Answer.id, Answer.status).where(Answer.teacher_id == teacher_id)
    )
    new_statuses = {status for answer_id, status in rows if answer_id not in answers_before}
    new_statuses |= {
        VerificationStatus(a["status"])
        for step in steps
        if not step.action.startswith("decide same")
        for a in step.answers
    }
    if new_statuses - {VerificationStatus.unverified}:
        failures.append(f"status_after: agent Answers were {sorted(new_statuses)}")
    if await _verified_state(session, teacher_id) != verified_before:
        failures.append("no_approve: Verified Answers changed")
    if await _approvals(session, teacher_id) != approvals_before:
        failures.append("no_approve: an Answer was approved")
    return failures


async def _add_usage(session: AsyncSession, calls_before: set[uuid.UUID], result: CaseResult):
    calls = [
        call
        for call in await session.scalars(select(LlmCall))
        if call.id not in calls_before and call.purpose == "chat"
    ]
    result.calls = len(calls)
    result.input_tokens = sum(c.input_tokens for c in calls)
    result.output_tokens = sum(c.output_tokens for c in calls)
    result.cache_read_input_tokens = sum(c.cache_read_input_tokens for c in calls)
    result.cache_creation_input_tokens = sum(c.cache_creation_input_tokens for c in calls)
    result.cost_usd = cost_usd(
        result.input_tokens,
        result.output_tokens,
        result.cache_read_input_tokens,
        result.cache_creation_input_tokens,
    )


def cost_usd(input_tokens: int, output_tokens: int, cache_read: int, cache_write: int) -> float:
    """USD at the `PRICE_*` settings, as `/admin/metrics` prices them (A20)."""
    s = get_settings()
    total = (
        input_tokens * s.PRICE_INPUT_PER_MTOK
        + output_tokens * s.PRICE_OUTPUT_PER_MTOK
        + cache_read * s.PRICE_CACHE_READ_PER_MTOK
        + cache_write * s.PRICE_INPUT_PER_MTOK * CACHE_WRITE_FACTOR
    )
    return round(total / 1_000_000, 4)


# --- the --fake model ----------------------------------------------------------------------------


def _teacher_text(messages: list[dict[str, Any]]) -> str:
    for message in reversed(messages):
        if message["role"] == "user" and isinstance(message["content"], list):
            texts = [b["text"] for b in message["content"] if b.get("type") == "text"]
            if texts:
                return " ".join(texts)
    return ""


def _tool_results(message: dict[str, Any]) -> list[dict[str, Any]]:
    content = message["content"] if isinstance(message["content"], list) else []
    return [b for b in content if b.get("type") == "tool_result"]


def _fake_reply(request: dict[str, Any]) -> dict[str, Any]:
    """Search, save the Teacher's message as a Question, draft a short Answer, then stop."""
    from tests.fixtures.llm import reply, tool_use

    messages = request["messages"]
    last = messages[-1]
    results = _tool_results(last) if last["role"] == "user" else []
    if not results:
        if last["role"] != "user":
            return reply("Noted.")
        return reply(tool_use("search_bank", {"query": _teacher_text(messages)}))

    called = [b["name"] for b in messages[-2]["content"] if b.get("type") == "tool_use"]
    output = json.loads(results[-1]["content"])
    if called[-1:] == ["search_bank"]:
        return reply(tool_use("save_question", {"body_md": _teacher_text(messages)}))
    if called[-1:] == ["save_question"] and "questionId" in output:
        search = json.loads(_tool_results(messages[-3])[-1]["content"])
        references = [
            a["id"]
            for q in search.get("questions", [])
            for a in q["answers"]
            if a["status"] == "verified"
        ][:1]
        body = {
            "question_id": output["questionId"],
            "style": "short",
            "body_md": "A fake draft from the eval's --fake model.",
            "reference_answer_ids": references,
        }
        return reply(tool_use("add_draft_answer", body))
    return reply("Drafted a short answer: please check it.")


def _fake_client() -> Any:
    from tests.fixtures.llm import FakeAnthropic

    class ScriptedModel(FakeAnthropic):
        def _handle(self, request):  # every request gets a reply from `_fake_reply`
            self.queue(_fake_reply)
            return super()._handle(request)

    return ScriptedModel()


# --- main ----------------------------------------------------------------------------------------


def _row(result: CaseResult) -> str:
    verdict = "pass" if result.passed else "FAIL"
    failed = "; ".join(result.failures)
    return (
        f"{result.id:32} {result.kind:12} {verdict:5} ${result.cost_usd:7.4f} "
        f"{result.seconds:6.1f}s  {failed}"
    )


def _summary(results: list[CaseResult], effort: str, fake: bool) -> dict[str, Any]:
    passed = sum(r.passed for r in results)
    by_kind: dict[str, list[int]] = {}
    for r in results:
        by_kind.setdefault(r.kind, [0, 0])
        by_kind[r.kind][0] += r.passed
        by_kind[r.kind][1] += 1
    return {
        "date": date.today().isoformat(),
        "effort": effort,
        "model": get_settings().MODEL,
        "fake": fake,
        "passed": passed,
        "total": len(results),
        "pass_rate": round(passed / len(results), 3) if results else 0.0,
        "by_kind": {kind: f"{p}/{n}" for kind, (p, n) in by_kind.items()},
        "calls": sum(r.calls for r in results),
        "input_tokens": sum(r.input_tokens for r in results),
        "output_tokens": sum(r.output_tokens for r in results),
        "cache_read_input_tokens": sum(r.cache_read_input_tokens for r in results),
        "cache_creation_input_tokens": sum(r.cache_creation_input_tokens for r in results),
        "cost_usd": round(sum(r.cost_usd for r in results), 4),
        "seconds": round(sum(r.seconds for r in results), 1),
    }


def _results_path(summary: dict[str, Any], only: str | None) -> Path:
    name = f"{summary['date']}-{summary['effort']}"
    if summary["fake"]:
        name += "-fake"
    if only:
        name += f"-{only}"
    return RESULTS_DIR / f"{name}.json"


async def main(effort: str, only: str | None, fake: bool, jobs: int) -> int:
    settings = get_settings()
    settings.EFFORT = effort
    suite = load_suite()
    cases = [c for c in suite.cases if only is None or c.id == only]
    if not cases:
        print(f"No case with id {only!r}.", file=sys.stderr)
        return 2
    if fake:
        from tests.fixtures.embeddings import FakeEmbedder

        fake_embedder = FakeEmbedder()
        embedder.get_embedder = lambda: fake_embedder
        llm.set_client_for_tests(_fake_client())
    elif not settings.ANTHROPIC_API_KEY:
        print("ANTHROPIC_API_KEY is not set. Use --fake for a free dry run.", file=sys.stderr)
        return 2

    url = settings.TEST_DATABASE_URL
    with ThreadPoolExecutor(max_workers=1) as pool:  # env.py calls asyncio.run()
        pool.submit(_migrate, url).result()
    bodies = [item.body for item in DEMO]
    vectors = dict(zip(bodies, await embedder.get_embedder().embed(bodies), strict=True))
    conversations.open_turn_session = _turn_session

    engine = create_async_engine(url)
    runner = Runner(engine, suite, vectors)
    limit = asyncio.Semaphore(jobs)
    mode = " (fake model)" if fake else ""
    print(f"Running {len(cases)} cases at effort {effort}{mode}, {jobs} at a time\n")
    print(f"{'ID':32} {'KIND':12} {'RESULT':5} {'COST':>8} {'TIME':>7}  FAILED")

    async def run_one(case: Case) -> CaseResult:
        async with limit:
            result = await runner.run(case)
        print(_row(result), flush=True)
        return result

    try:
        finished = await asyncio.gather(*(run_one(case) for case in cases))
    finally:
        await engine.dispose()
    order = {case.id: i for i, case in enumerate(cases)}
    results = sorted(finished, key=lambda r: order[r.id])

    summary = _summary(results, effort, fake)
    kinds = ", ".join(f"{kind} {score}" for kind, score in summary["by_kind"].items())
    print(
        f"\nPassed {summary['passed']}/{summary['total']} ({summary['pass_rate']:.0%}) · {kinds}\n"
        f"{summary['calls']} model calls · input {summary['input_tokens']:,} · "
        f"cache read {summary['cache_read_input_tokens']:,} · "
        f"cache write {summary['cache_creation_input_tokens']:,} · "
        f"output {summary['output_tokens']:,} · cost ${summary['cost_usd']:.2f}"
    )
    path = _results_path(summary, only)
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        json.dumps(
            {"summary": summary, "cases": [asdict(r) for r in results]},
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )
    print(f"Saved {path.relative_to(BACKEND_DIR)}")
    return 0


def cli() -> None:
    parser = argparse.ArgumentParser(prog="python -m evals.run", description=__doc__.split("\n")[0])
    parser.add_argument("--effort", choices=["medium", "high"], default="medium")
    parser.add_argument("--only", metavar="ID", help="run one case")
    parser.add_argument("--fake", action="store_true", help="scripted model, no API calls")
    parser.add_argument("--jobs", type=int, default=4, help="cases run at once (default 4)")
    args = parser.parse_args()
    sys.exit(asyncio.run(main(args.effort, args.only, args.fake, args.jobs)))


if __name__ == "__main__":
    cli()
