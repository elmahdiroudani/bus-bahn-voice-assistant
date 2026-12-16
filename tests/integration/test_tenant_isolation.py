"""Row-level security for the tenant registry, exercised as the non-owner application role."""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from bus_bahn_hotline.db.models import Tenant
from bus_bahn_hotline.db.tenancy import set_tenant_context

APP_ROLE = "bbh_app"


@dataclass(frozen=True)
class TwoTenants:
    a: uuid.UUID
    b: uuid.UUID


@pytest.fixture
async def two_tenants(owner_engine: AsyncEngine) -> AsyncIterator[TwoTenants]:
    """Two synthetic tenants, inserted and removed by the owner role."""
    tenants = TwoTenants(a=uuid.uuid4(), b=uuid.uuid4())
    async with AsyncSession(owner_engine) as session, session.begin():
        session.add_all(
            [
                Tenant(id=tenants.a, slug=f"test-{tenants.a.hex[:12]}", display_name="Tenant A"),
                Tenant(id=tenants.b, slug=f"test-{tenants.b.hex[:12]}", display_name="Tenant B"),
            ]
        )
    yield tenants
    async with AsyncSession(owner_engine) as session, session.begin():
        await session.execute(delete(Tenant).where(Tenant.id.in_([tenants.a, tenants.b])))


async def test_app_role_is_not_superuser_and_cannot_bypass_rls(app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as conn:
        row = (
            await conn.execute(
                text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
            )
        ).one()

    assert row.rolsuper is False
    assert row.rolbypassrls is False


async def test_app_role_does_not_own_tenants_table(app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as conn:
        owner = (
            await conn.execute(text("SELECT tableowner FROM pg_tables WHERE tablename = 'tenants'"))
        ).scalar_one()

    assert owner != APP_ROLE


async def test_rls_is_enabled_on_tenants(owner_engine: AsyncEngine) -> None:
    async with owner_engine.connect() as conn:
        enabled = (
            await conn.execute(
                text("SELECT relrowsecurity FROM pg_class WHERE relname = 'tenants'")
            )
        ).scalar_one()

    assert enabled is True


async def test_without_tenant_context_app_role_sees_no_tenants(
    app_engine: AsyncEngine, two_tenants: TwoTenants
) -> None:
    async with AsyncSession(app_engine) as session:
        ids = (await session.scalars(select(Tenant.id))).all()

    assert ids == []


@pytest.mark.parametrize("which", ["a", "b"])
async def test_tenant_context_exposes_only_own_tenant(
    app_engine: AsyncEngine, two_tenants: TwoTenants, which: str
) -> None:
    own = getattr(two_tenants, which)
    async with AsyncSession(app_engine) as session, session.begin():
        await set_tenant_context(session, own)
        ids = (await session.scalars(select(Tenant.id))).all()

    assert ids == [own]


async def test_explicit_filter_for_other_tenant_returns_nothing(
    app_engine: AsyncEngine, two_tenants: TwoTenants
) -> None:
    async with AsyncSession(app_engine) as session, session.begin():
        await set_tenant_context(session, two_tenants.a)
        rows = (await session.scalars(select(Tenant).where(Tenant.id == two_tenants.b))).all()

    assert rows == []


async def test_tenant_context_is_transaction_local(
    app_engine: AsyncEngine, two_tenants: TwoTenants
) -> None:
    async with AsyncSession(app_engine) as session:
        async with session.begin():
            await set_tenant_context(session, two_tenants.a)
            assert (await session.scalars(select(Tenant.id))).all() == [two_tenants.a]
        # Same session, new transaction: the context must be gone.
        async with session.begin():
            assert (await session.scalars(select(Tenant.id))).all() == []


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO tenants (slug, display_name) VALUES ('test-intruder', 'Intruder')",
        "UPDATE tenants SET display_name = 'changed'",
        "DELETE FROM tenants",
    ],
)
async def test_app_role_cannot_modify_tenants(
    app_engine: AsyncEngine, two_tenants: TwoTenants, statement: str
) -> None:
    async with AsyncSession(app_engine) as session:
        await set_tenant_context(session, two_tenants.a)
        with pytest.raises(DBAPIError, match="permission denied"):
            await session.execute(text(statement))
        await session.rollback()


async def test_tenant_slug_format_is_enforced(owner_engine: AsyncEngine) -> None:
    async with AsyncSession(owner_engine) as session:
        with pytest.raises(IntegrityError):
            async with session.begin():
                session.add(Tenant(slug="Not A Slug", display_name="Synthetic"))
