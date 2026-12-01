"""Every setting the backend reads, from the environment or a `.env` file (ASSUMPTIONS.md A18).

Add new settings here only; tickets read them with `get_settings()`.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- database ---
    DATABASE_URL: str = "postgresql+asyncpg://copilot:copilot@localhost:5432/copilot"
    TEST_DATABASE_URL: str = "postgresql+asyncpg://copilot:copilot@localhost:5432/copilot_test"

    # --- model (A3) ---
    ANTHROPIC_API_KEY: str | None = None
    MODEL: str = "claude-opus-5-5"
    EFFORT: str = "medium"
    WEB_SEARCH_MAX_USES: int = 5
    # USD per million tokens for MODEL, used by the llm_call cost log (Anthropic pricing, 2026-12).
    PRICE_INPUT_PER_MTOK: float = 4.00
    PRICE_OUTPUT_PER_MTOK: float = 20.00
    PRICE_CACHE_READ_PER_MTOK: float = 0.20

    # --- auth and HTTP ---
    SESSION_SECRET: str = "dev-only-secret-change-me"
    COOKIE_SECURE: bool = True
    ALLOWED_ORIGINS: list[str] = ["http://localhost:5173", "http://localhost:8000"]
    ADMIN_TOKEN: str | None = None  # A11

    # --- files (A5) ---
    STORAGE_DIR: Path = Path("storage")
    MAX_UPLOAD_MB: int = 20
    MAX_UNZIPPED_MB: int = 100
    FRONTEND_DIST: Path | None = None

    # --- bank ---
    UNDO_WINDOW_SECONDS: int = 300  # A4
    NEAR_DUP_TRIGRAM: float = 0.6  # A13
    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"  # A1

    # --- chat ---
    CONVERSATION_MAX_MESSAGES: int = 200  # A12

    # --- export ---
    CENTRE_NAME: str = "Chemistry Classes"


@lru_cache
def get_settings() -> Settings:
    return Settings()
