import json
import uuid

import pytest

from bus_bahn_hotline.tenancy.demo_tenants import DEMO_TENANTS
from bus_bahn_hotline.voice.job import tenant_from_metadata


def test_valid_metadata_resolves_demo_tenant() -> None:
    tenant = DEMO_TENANTS[2]

    assert tenant_from_metadata(json.dumps({"tenant_id": str(tenant.tenant_id)})) == tenant


@pytest.mark.parametrize(
    "metadata",
    [
        "",
        "not json",
        "[]",
        "{}",
        json.dumps({"tenant_id": None}),
        json.dumps({"tenant_id": 42}),
        json.dumps({"tenant_id": "not-a-uuid"}),
        json.dumps({"tenant_id": str(uuid.uuid4())}),
        json.dumps({"tenant": "dsw21"}),
        json.dumps({"tenant_id": str(DEMO_TENANTS[0].tenant_id), "tenant_override": "x"}),
    ],
)
def test_anything_else_is_rejected(metadata: str) -> None:
    assert tenant_from_metadata(metadata) is None
