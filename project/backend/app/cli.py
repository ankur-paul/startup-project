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


# --- llm ---


if __name__ == "__main__":
    app()
