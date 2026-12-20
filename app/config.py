from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="SNAPGRADE_", extra="ignore")

    # PostgreSQL in docker-compose; SQLite is only a fallback for running without Docker.
    database_url: str = "sqlite:///./snapgrade.db"
    # Empty: scans are graded in-process after the upload returns (no Redis needed).
    redis_url: str = ""
    queue_name: str = "snapgrade"

    secret_key: str = "change-me-in-production"
    token_minutes: int = 60 * 12
    # Prototype: anyone may register as teacher or tutor. Set false for a real deployment.
    open_staff_registration: bool = True

    storage_dir: Path = Path("./storage")
    scan_dpi: int = 200
    max_upload_mb: int = 200
    # Answers read with a confidence below this go to the review queue.
    review_threshold: float = 0.5

    cors_origins: list[str] = []
    # The frontend branch's static site (HTML/, CSS/, JS/, MEDIA/), served under /app.
    frontend_dir: Path = Path("./Frontend")


@lru_cache
def get_settings() -> Settings:
    return Settings()
