import importlib.util
import uuid
from pathlib import Path

from bus_bahn_hotline.tenancy.demo_tenants import (
    DEMO_TENANTS,
    get_demo_tenant,
    get_demo_tenant_by_id,
)


def test_three_demo_tenants_with_expected_slugs() -> None:
    assert [t.slug for t in DEMO_TENANTS] == ["bogestra", "dsw21", "ruhrbahn"]


def test_demo_tenant_ids_are_unique() -> None:
    assert len({t.tenant_id for t in DEMO_TENANTS}) == len(DEMO_TENANTS)


def test_display_names_mark_demo() -> None:
    assert all("(Demo)" in t.display_name for t in DEMO_TENANTS)


def test_lookup_by_slug() -> None:
    tenant = get_demo_tenant("dsw21")

    assert tenant is not None
    assert tenant.slug == "dsw21"


def test_unknown_slug_returns_none() -> None:
    assert get_demo_tenant("vrr") is None
    assert get_demo_tenant("") is None


def test_seed_migration_matches_code() -> None:
    path = Path(__file__).resolve().parents[2] / "migrations" / "versions" / "0002_demo_tenants.py"
    spec = importlib.util.spec_from_file_location("migration_0002", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    seeded: tuple[tuple[str, str, str], ...] = module.DEMO_TENANTS
    assert seeded == tuple((str(t.tenant_id), t.slug, t.display_name) for t in DEMO_TENANTS)


def test_lookup_by_id() -> None:
    first = DEMO_TENANTS[0]

    assert get_demo_tenant_by_id(first.tenant_id) == first
    assert get_demo_tenant_by_id(uuid.uuid4()) is None
