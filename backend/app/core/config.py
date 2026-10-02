"""
Application configuration.

Centralizes all environment-driven settings behind a single Pydantic
settings object so the rest of the codebase never reads `os.environ`
directly. New pipeline components should extend this class rather than
creating parallel config sources.
"""

from functools import lru_cache
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Strongly-typed application settings, loaded from environment / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- General ---
    app_name: str = "Surag Satellite Intelligence Platform"
    app_version: str = "0.1.0"
    environment: str = Field(default="development")
    debug: bool = Field(default=True)

    # --- API ---
    api_v1_prefix: str = "/api/v1"

    # --- CORS ---
    cors_allow_origins: List[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # --- Database (PostgreSQL) ---
    # Local PostgreSQL with PostGIS and pgvector extensions.
    database_url: str = Field(
        default="postgresql+asyncpg://surag:surag@127.0.0.1:15432/surag_dev",
        description="SQLAlchemy-style async PostgreSQL connection string.",
    )
    database_sync_url: str = Field(
        default="postgresql+psycopg://surag:surag@127.0.0.1:15432/surag_dev",
        description="Sync connection for migrations and request repositories.",
    )

    postgis_enabled: bool = Field(default=True)
    pgvector_enabled: bool = Field(default=True)
    redis_url: str = Field(default="redis://localhost:6379/0")
    celery_broker_url: str = Field(default="redis://localhost:6379/1")
    storage_root: str = Field(default="../storage")
    auto_embed_scenes: bool = Field(default=False)

    # --- Logging ---
    log_level: str = Field(default="INFO")


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (env is read once per process)."""
    return Settings()
