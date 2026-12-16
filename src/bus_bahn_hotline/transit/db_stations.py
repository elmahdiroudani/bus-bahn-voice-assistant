"""DB main stations per demo tenant, for the LOCAL TEST OpenBoards integration.

Each EVA number was confirmed against the OpenBoards API on 2026-12-01 (the response's
``stopPlaces`` name matched). Only DB rail stations: OpenBoards covers heavy rail only, so
BOGESTRA/DSW21/Ruhrbahn trams and buses are not included.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass

from bus_bahn_hotline.tenancy.demo_tenants import get_demo_tenant


@dataclass(frozen=True, slots=True)
class DbStation:
    eva: str
    name: str


def _tenant_id(slug: str) -> uuid.UUID:
    tenant = get_demo_tenant(slug)
    if tenant is None:  # pragma: no cover - guarded by tests
        raise LookupError(slug)
    return tenant.tenant_id


DB_STATIONS: Mapping[uuid.UUID, tuple[DbStation, ...]] = {
    _tenant_id("bogestra"): (
        DbStation("8000041", "Bochum Hauptbahnhof"),
        DbStation("8000118", "Gelsenkirchen Hauptbahnhof"),
    ),
    _tenant_id("dsw21"): (DbStation("8000080", "Dortmund Hauptbahnhof"),),
    _tenant_id("ruhrbahn"): (
        DbStation("8000098", "Essen Hauptbahnhof"),
        DbStation("8000259", "Mülheim (Ruhr) Hauptbahnhof"),
    ),
}
