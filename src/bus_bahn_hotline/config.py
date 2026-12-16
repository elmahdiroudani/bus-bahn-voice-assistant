"""Validated, environment-based configuration.

All variables use the ``BBH_`` prefix and may also be read from a local ``.env`` file.
Credentials are typed ``SecretStr`` and validation errors never echo input values.
"""

from functools import lru_cache
from typing import Literal, Self

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import make_url
from sqlalchemy.exc import ArgumentError

ASYNCPG_SCHEME = "postgresql+asyncpg://"

_COMMON_CONFIG = SettingsConfigDict(
    env_prefix="BBH_",
    env_file=".env",
    env_file_encoding="utf-8",
    extra="ignore",
    hide_input_in_errors=True,
)


def _require_asyncpg_url(value: SecretStr) -> SecretStr:
    raw = value.get_secret_value()
    if not raw.startswith(ASYNCPG_SCHEME):
        raise ValueError(f"database URL must start with {ASYNCPG_SCHEME}")
    try:
        url = make_url(raw)
    except ArgumentError:
        url = None
    if url is None or not (url.host and url.username and url.database):
        # Never include the URL itself: it may contain a password.
        raise ValueError("database URL must include host, user and database")
    return value


class Settings(BaseSettings):
    """Runtime settings for the application processes (non-owner database role)."""

    model_config = _COMMON_CONFIG

    app_env: Literal["local", "test", "ci", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    database_url: SecretStr
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_ready_timeout_seconds: float = Field(default=2.0, gt=0, le=30)

    # LiveKit Cloud project, read from the standard LIVEKIT_* names that the agents SDK (worker)
    # also reads, so API and worker always share one set of credentials. All or none must be set.
    livekit_url: str | None = Field(
        default=None, validation_alias=AliasChoices("livekit_url", "LIVEKIT_URL")
    )
    livekit_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("livekit_api_key", "LIVEKIT_API_KEY"),
    )
    livekit_api_secret: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("livekit_api_secret", "LIVEKIT_API_SECRET"),
    )
    voice_agent_name: str = Field(default="bbh-hotline", pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")
    voice_token_ttl_seconds: int = Field(default=600, ge=60, le=3600)

    # LiveKit Inference model IDs (verified against docs.livekit.io on 2026-12-01).
    voice_stt_model: str = "deepgram/flux-general-multi"
    voice_stt_language: str = "de"
    voice_llm_model: str = "google/gemma-4-31b-it"
    voice_tts_model: str = "gradium/default"
    voice_tts_voice: str = "aBNlTApBeOlVKa23"  # Gradium "Lorena", de-DE (documented voice)
    voice_tts_language: str = "de"

    # DB OpenBoards (rail departures). LOCAL TEST ONLY: the licence for public use is not yet
    # confirmed by DB InfraGO (docs/data-sources.md). Off by default; refused in
    # production.
    db_openboards_enabled: bool = False
    db_client_id: SecretStr | None = None
    db_api_key: SecretStr | None = None
    db_openboards_timeout_seconds: float = Field(default=5.0, gt=0, le=20)

    @field_validator("database_url")
    @classmethod
    def _check_database_url(cls, value: SecretStr) -> SecretStr:
        return _require_asyncpg_url(value)

    @field_validator("livekit_url")
    @classmethod
    def _check_livekit_url(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith(("wss://", "ws://")):
            raise ValueError("LiveKit URL must start with wss:// or ws://")
        return value

    @model_validator(mode="after")
    def _check_livekit_complete(self) -> Self:
        values = (self.livekit_url, self.livekit_api_key, self.livekit_api_secret)
        if any(v is not None for v in values) and not all(v is not None for v in values):
            raise ValueError(
                "set all of LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET, or none"
            )
        return self

    @model_validator(mode="after")
    def _check_db_openboards(self) -> Self:
        if not self.db_openboards_enabled:
            return self
        if self.db_client_id is None or self.db_api_key is None:
            raise ValueError("BBH_DB_OPENBOARDS_ENABLED needs BBH_DB_CLIENT_ID and BBH_DB_API_KEY")
        if self.app_env == "production":
            raise ValueError(
                "DB OpenBoards is a local test integration and cannot be enabled in production"
            )
        return self

    @property
    def voice_configured(self) -> bool:
        return self.livekit_url is not None

    @property
    def db_openboards_active(self) -> bool:
        return self.db_openboards_enabled


class MigrationSettings(BaseSettings):
    """Settings for Alembic, which connects as the schema owner role."""

    model_config = _COMMON_CONFIG

    migration_database_url: SecretStr

    @field_validator("migration_database_url")
    @classmethod
    def _check_migration_database_url(cls, value: SecretStr) -> SecretStr:
        return _require_asyncpg_url(value)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]  # values come from the environment
