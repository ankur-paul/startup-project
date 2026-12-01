from pathlib import Path

import pytest

from app.config import get_settings
from app.storage import file_url, storage_path


@pytest.fixture
def storage_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(get_settings(), "STORAGE_DIR", tmp_path)
    return tmp_path


@pytest.mark.parametrize("name", ["../x", "a/b", "..", "", "a\\b"])
def test_storage_path_rejects_unsafe_names(storage_dir: Path, name: str) -> None:
    with pytest.raises(ValueError):
        storage_path("uploads", name)


def test_storage_path_rejects_unsafe_area(storage_dir: Path) -> None:
    with pytest.raises(ValueError):
        storage_path("../etc", "x.png")


def test_storage_path_creates_area(storage_dir: Path) -> None:
    path = storage_path("uploads", "a.png")
    assert path == storage_dir / "uploads" / "a.png"
    assert path.parent.is_dir()


def test_file_url() -> None:
    assert file_url("exports", "paper.docx") == "/files/exports/paper.docx"
