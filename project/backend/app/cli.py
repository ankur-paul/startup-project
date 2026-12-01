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


# --- dev ---


# --- llm ---


@app.command("llm-ping")
def llm_ping() -> None:
    """One tiny real model call: prints the reply and its token counts, and logs it to llm_call."""
    from app import llm
    from app.db.session import get_sessionmaker

    async def run() -> None:
        async with get_sessionmaker()() as session:
            message = await llm.create(
                session,
                "llm-ping",
                max_tokens=1024,
                output_config={"effort": "low"},
                messages=[{"role": "user", "content": "Reply with OK"}],
            )
            await session.commit()
        reply = "".join(b.text for b in message.content if b.type == "text")
        u = message.usage
        typer.echo(reply)
        typer.echo(
            f"model={message.model} input={u.input_tokens} output={u.output_tokens} "
            f"cache_read={u.cache_read_input_tokens or 0} "
            f"cache_creation={u.cache_creation_input_tokens or 0} stop={message.stop_reason}"
        )

    asyncio.run(run())


if __name__ == "__main__":
    app()
