"""Integration fixtures: a throwaway ``bbh_test`` database migrated to head.

Requires the Compose database (``docker compose up -d --wait db``) and the
``BBH_TEST_*`` variables from ``.env``. Missing configuration fails loudly instead of skipping.
"""

import asyncio
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

TEST_DATABASE = "bbh_test"
APP_ROLE = "bbh_app"
REPO_ROOT = Path(__file__).resolve().parents[2]


class IntegrationSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="BBH_TEST_", env_file=REPO_ROOT / ".env", extra="ignore"
    )

    admin_database_url: SecretStr
    app_db_password: SecretStr


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "tests/integration" in item.path.as_posix():
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def integration_settings() -> IntegrationSettings:
    try:
        return IntegrationSettings()  # pyright: ignore[reportCallIssue]
    except ValidationError:
        pytest.fail(
            "Integration tests need BBH_TEST_ADMIN_DATABASE_URL and BBH_TEST_APP_DB_PASSWORD "
            "(see .env.example). Run unit tests only with: pytest -m 'not integration'",
            pytrace=False,
        )


@pytest.fixture(scope="session")
def owner_url(integration_settings: IntegrationSettings) -> URL:
    admin = make_url(integration_settings.admin_database_url.get_secret_value())
    return admin.set(database=TEST_DATABASE)


@pytest.fixture(scope="session")
def app_url(integration_settings: IntegrationSettings, owner_url: URL) -> URL:
    return owner_url.set(
        username=APP_ROLE, password=integration_settings.app_db_password.get_secret_value()
    )


def alembic_config(url: URL) -> Config:
    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.attributes["database_url"] = url.render_as_string(hide_password=False)
    return config


async def _admin_execute(admin_url: URL, *statements: str) -> None:
    engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            for statement in statements:
                await conn.execute(text(statement))
    finally:
        await engine.dispose()


def recreate_database(admin_url: URL, name: str) -> None:
    """Drop and create an empty database that only the app role may additionally connect to."""
    asyncio.run(
        _admin_execute(
            admin_url,
            f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)',
            f'CREATE DATABASE "{name}"',
            f'REVOKE ALL ON DATABASE "{name}" FROM PUBLIC',
            f'GRANT CONNECT ON DATABASE "{name}" TO {APP_ROLE}',
        )
    )


def drop_database(admin_url: URL, name: str) -> None:
    asyncio.run(_admin_execute(admin_url, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


@pytest.fixture(scope="session")
def admin_url(integration_settings: IntegrationSettings) -> URL:
    return make_url(integration_settings.admin_database_url.get_secret_value())


@pytest.fixture(scope="session")
def migrated_database(admin_url: URL, owner_url: URL) -> URL:
    """Fresh database, migrated to head once per test session. Tests must not alter its schema."""
    recreate_database(admin_url, TEST_DATABASE)
    command.upgrade(alembic_config(owner_url), "head")
    return owner_url


@pytest.fixture
def scratch_database(admin_url: URL, owner_url: URL) -> Iterator[URL]:
    """An empty, separate database for tests that change the schema (e.g. downgrades)."""
    name = f"{TEST_DATABASE}_scratch"
    recreate_database(admin_url, name)
    yield owner_url.set(database=name)
    drop_database(admin_url, name)


@pytest.fixture
async def owner_engine(migrated_database: URL) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(migrated_database)
    yield engine
    await engine.dispose()


@pytest.fixture
async def app_engine(migrated_database: URL, app_url: URL) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(app_url)
    yield engine
    await engine.dispose()
