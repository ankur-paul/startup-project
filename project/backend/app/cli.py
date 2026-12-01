"""Command line: `python -m app.cli --help`.

Each area has a section below (ASSUMPTIONS.md A18); add commands under your own section only.
"""

import typer

app = typer.Typer(no_args_is_help=True, help="Chemistry Teaching Copilot backend commands.")


@app.callback()
def main() -> None:
    """Chemistry Teaching Copilot backend commands."""


# --- auth ---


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
