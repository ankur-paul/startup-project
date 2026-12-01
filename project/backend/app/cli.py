"""Command line: `python -m app.cli --help`.

Each area has a section below (ASSUMPTIONS.md A18); add commands under your own section only.
"""

import asyncio

import typer

app = typer.Typer(no_args_is_help=True, help="Chemistry Teaching Copilot backend commands.")


@app.callback()
def main() -> None:
    """Chemistry Teaching Copilot backend commands."""


# --- auth ---


async def _save_teacher(email: str, password: str, name: str | None = None) -> None:
    """Create the Teacher when `name` is given, else set the password of the existing one."""
    from sqlalchemy import func, select

    from app.api.auth import normalize_email
    from app.auth.passwords import hash_password
    from app.bank.models import Teacher
    from app.db.session import get_engine, get_sessionmaker

    email = normalize_email(email)
    try:
        async with get_sessionmaker()() as session:
            teacher = await session.scalar(
                select(Teacher).where(func.lower(Teacher.email) == email)
            )
            if name is not None:
                if teacher is not None:
                    raise typer.BadParameter(f"A Teacher with email {email} already exists.")
                teacher = Teacher(email=email, name=name.strip(), password_hash="")
                session.add(teacher)
            elif teacher is None:
                raise typer.BadParameter(f"No Teacher with email {email}.")
            teacher.password_hash = hash_password(password)
            await session.commit()
    finally:
        await get_engine().dispose()


def _check_password(password: str) -> str:
    from app.auth.passwords import password_problem

    if problem := password_problem(password):
        raise typer.BadParameter(problem)
    return password


_PASSWORD = typer.Option(
    ...,
    prompt=True,
    hide_input=True,
    confirmation_prompt=True,
    callback=_check_password,
    help="Prompted for when left out.",
)


@app.command("create-teacher")
def create_teacher(
    email: str = typer.Option(...), name: str = typer.Option(...), password: str = _PASSWORD
) -> None:
    """Create a Teacher who can log in."""
    asyncio.run(_save_teacher(email, password, name))
    typer.echo(f"Created Teacher {email}.")


@app.command("set-password")
def set_password(email: str = typer.Option(...), password: str = _PASSWORD) -> None:
    """Set a Teacher's password, e.g. when it's forgotten."""
    asyncio.run(_save_teacher(email, password))
    typer.echo(f"Password changed for {email}.")


# --- dev ---


@app.command("enqueue-ping")
def enqueue_ping(message: str = "hello") -> None:
    """Queue a `ping` job; the worker then logs `job ping done`."""
    import asyncio

    from app.db.session import get_engine, get_sessionmaker
    from app.jobs.queue import enqueue

    async def _enqueue() -> str:
        try:
            async with get_sessionmaker()() as session:
                job_id = await enqueue(session, "ping", {"message": message})
                await session.commit()
            return str(job_id)
        finally:
            await get_engine().dispose()

    typer.echo(f"queued ping job {asyncio.run(_enqueue())}")


# --- llm ---


if __name__ == "__main__":
    app()
