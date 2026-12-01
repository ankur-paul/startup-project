"""Loads every module in `tests/fixtures/` as a pytest plugin (ASSUMPTIONS.md A18).

Put shared fixtures in their own `tests/fixtures/<area>.py`; don't edit this file.
"""

from pathlib import Path

pytest_plugins = sorted(
    f"tests.fixtures.{path.stem}"
    for path in (Path(__file__).parent / "fixtures").glob("*.py")
    if path.stem != "__init__"
)
