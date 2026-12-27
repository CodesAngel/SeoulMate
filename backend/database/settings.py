from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[1]


class DatabaseSettings(BaseSettings):
    """Server-only database and Supabase settings."""

    database_url: str
    supabase_url: str
    supabase_publishable_key: str
    supabase_secret_key: str
    frontend_url: str = "http://localhost:3000"

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("database_url", mode="before")
    @classmethod
    def use_psycopg_driver(cls, value: object) -> object:
        if isinstance(value, str) and value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+psycopg://", 1)
        return value


@lru_cache(maxsize=1)
def get_database_settings() -> DatabaseSettings:
    return DatabaseSettings()


def storage_url(bucket: str, object_key: str | None) -> str | None:
    """Public Supabase Storage URL for an object key, or None when there is no key."""
    if not object_key:
        return None
    base = get_database_settings().supabase_url.rstrip("/")
    return f"{base}/storage/v1/object/public/{bucket}/{quote(object_key, safe='/')}"
