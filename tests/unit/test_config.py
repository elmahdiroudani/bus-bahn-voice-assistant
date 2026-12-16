import pytest
from pydantic import ValidationError

from bus_bahn_hotline.config import MigrationSettings, Settings

APP_URL = "postgresql+asyncpg://bbh_app:synthetic-secret-123@localhost:55432/bbh"


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure no real BBH_ variables or .env file leak into these tests."""
    import os

    for key in list(os.environ):
        if key.startswith(("BBH_", "LIVEKIT_")):
            monkeypatch.delenv(key)


def make_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # pyright: ignore[reportCallIssue]


def test_settings_load_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BBH_DATABASE_URL", APP_URL)
    monkeypatch.setenv("BBH_APP_ENV", "test")
    monkeypatch.setenv("BBH_LOG_LEVEL", "DEBUG")

    settings = make_settings()

    assert settings.database_url.get_secret_value() == APP_URL
    assert settings.app_env == "test"
    assert settings.log_level == "DEBUG"
    assert settings.db_ready_timeout_seconds == 2.0


def test_database_url_is_required() -> None:
    with pytest.raises(ValidationError, match="database_url"):
        make_settings()


def test_rejects_non_asyncpg_scheme() -> None:
    with pytest.raises(ValidationError, match=r"postgresql\+asyncpg://"):
        make_settings(database_url="postgresql://u:p@localhost/db")


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+asyncpg://",
        "postgresql+asyncpg://u:synthetic-secret-123@/db",
        "postgresql+asyncpg://u:synthetic-secret-123@localhost",
        "postgresql+asyncpg://localhost/db",
    ],
)
def test_rejects_incomplete_database_url(url: str) -> None:
    with pytest.raises(ValidationError, match="host, user and database") as exc_info:
        make_settings(database_url=url)

    assert "synthetic-secret-123" not in str(exc_info.value)


def test_validation_error_does_not_echo_secret() -> None:
    with pytest.raises(ValidationError) as exc_info:
        make_settings(database_url="mysql://user:synthetic-secret-123@localhost/db")

    assert "synthetic-secret-123" not in str(exc_info.value)


def test_secret_not_in_repr() -> None:
    settings = make_settings(database_url=APP_URL)

    assert "synthetic-secret-123" not in repr(settings)


@pytest.mark.parametrize("timeout", [0, -1, 31])
def test_ready_timeout_bounds(timeout: float) -> None:
    with pytest.raises(ValidationError, match="db_ready_timeout_seconds"):
        make_settings(database_url=APP_URL, db_ready_timeout_seconds=timeout)


def test_voice_not_configured_by_default() -> None:
    assert make_settings(database_url=APP_URL).voice_configured is False


def test_voice_configured_when_all_livekit_values_set() -> None:
    settings = make_settings(
        database_url=APP_URL,
        livekit_url="wss://synthetic.livekit.cloud",
        livekit_api_key="APIsynthetic",
        livekit_api_secret="synthetic-secret-123",
    )

    assert settings.voice_configured is True
    assert "synthetic-secret-123" not in repr(settings)


def test_partial_livekit_configuration_is_rejected() -> None:
    with pytest.raises(ValidationError, match="all of"):
        make_settings(database_url=APP_URL, livekit_url="wss://synthetic.livekit.cloud")


@pytest.mark.parametrize("url", ["https://synthetic.livekit.cloud", "synthetic.livekit.cloud"])
def test_livekit_url_must_be_websocket(url: str) -> None:
    with pytest.raises(ValidationError, match="ws"):
        make_settings(
            database_url=APP_URL,
            livekit_url=url,
            livekit_api_key="APIsynthetic",
            livekit_api_secret="synthetic-secret-123",
        )


def test_livekit_values_read_from_standard_names_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BBH_LIVEKIT_URL", "wss://ignored.livekit.cloud")
    monkeypatch.setenv("BBH_LIVEKIT_API_KEY", "ignored")
    monkeypatch.setenv("BBH_LIVEKIT_API_SECRET", "ignored")

    assert make_settings(database_url=APP_URL).voice_configured is False

    monkeypatch.setenv("LIVEKIT_URL", "wss://synthetic.livekit.cloud")
    monkeypatch.setenv("LIVEKIT_API_KEY", "APIsynthetic")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "synthetic-secret-123")

    assert make_settings(database_url=APP_URL).livekit_url == "wss://synthetic.livekit.cloud"


def test_db_openboards_disabled_by_default() -> None:
    settings = make_settings(database_url=APP_URL)

    assert settings.db_openboards_enabled is False
    assert settings.db_openboards_active is False


def test_db_openboards_enabled_with_both_keys() -> None:
    settings = make_settings(
        database_url=APP_URL,
        db_openboards_enabled=True,
        db_client_id="synthetic-client",
        db_api_key="synthetic-db-key-123",
    )

    assert settings.db_openboards_active is True
    assert "synthetic-db-key-123" not in repr(settings)


def test_db_openboards_enabled_without_keys_is_rejected() -> None:
    with pytest.raises(ValidationError, match="BBH_DB_CLIENT_ID and BBH_DB_API_KEY"):
        make_settings(database_url=APP_URL, db_openboards_enabled=True)


def test_db_openboards_refused_in_production() -> None:
    with pytest.raises(ValidationError, match="local test") as exc_info:
        make_settings(
            database_url=APP_URL,
            app_env="production",
            db_openboards_enabled=True,
            db_client_id="synthetic-client",
            db_api_key="synthetic-db-key-123",
        )

    assert "synthetic-db-key-123" not in str(exc_info.value)


def test_migration_settings_require_url() -> None:
    with pytest.raises(ValidationError, match="migration_database_url"):
        MigrationSettings(_env_file=None)  # pyright: ignore[reportCallIssue]


def test_migration_settings_load(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BBH_MIGRATION_DATABASE_URL", APP_URL)

    settings = MigrationSettings(_env_file=None)  # pyright: ignore[reportCallIssue]

    assert settings.migration_database_url.get_secret_value() == APP_URL
