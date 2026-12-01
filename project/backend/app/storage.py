"""Files on the storage volume (ASSUMPTIONS.md A5).

`STORAGE_DIR` holds one folder per area (`uploads/`, `exports/`, `imports/`). Files are served at
`GET /files/{area}/{name}`.
"""

from pathlib import Path

from app.config import get_settings


def _check_part(kind: str, value: str) -> None:
    if not value or "/" in value or "\\" in value or ".." in value or "\x00" in value:
        raise ValueError(f"Bad storage {kind}: {value!r}")


def storage_path(area: str, name: str) -> Path:
    """Where file `name` in `area` lives. Creates the area folder. Rejects `/`, `\\` and `..`."""
    _check_part("area", area)
    _check_part("name", name)
    folder = Path(get_settings().STORAGE_DIR) / area
    folder.mkdir(parents=True, exist_ok=True)
    return folder / name


def file_url(area: str, name: str) -> str:
    _check_part("area", area)
    _check_part("name", name)
    return f"/files/{area}/{name}"
