"""Synthetic stop directory for the demo.

These are NOT real stop records: IDs are prefixed ``SYN:`` and the set is deliberately small,
with ambiguous names ("Hauptbahnhof" / "Hauptbahnhof Süd") to exercise clarification. Real stops
need licensed reference data first (see docs/data-sources.md).
"""

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher

from bus_bahn_hotline.tenancy.demo_tenants import DEMO_TENANTS


@dataclass(frozen=True, slots=True)
class Stop:
    stop_id: str
    name: str
    eva: str | None = None  # set only for DB stations (local OpenBoards test)


_STOP_NAMES = (
    "Hauptbahnhof",
    "Hauptbahnhof Süd",
    "Rathaus",
    "Universität",
    "Musterplatz",
    "Am Lindenhof",
)

SYNTHETIC_STOPS: Mapping[uuid.UUID, tuple[Stop, ...]] = {
    tenant.tenant_id: tuple(
        Stop(stop_id=f"SYN:{tenant.slug}:{index:03d}", name=name)
        for index, name in enumerate(_STOP_NAMES, start=1)
    )
    for tenant in DEMO_TENANTS
}

_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_FUZZY_THRESHOLD = 0.75


_ABBREVIATIONS = {"hbf": "hauptbahnhof"}


def normalize(text: str) -> str:
    """Lower-case, transliterate umlauts, expand "Hbf" and collapse punctuation/whitespace."""
    words = _NON_ALNUM.sub(" ", text.lower().translate(_UMLAUTS)).split()
    return " ".join(_ABBREVIATIONS.get(word, word) for word in words)


def _score(query: str, name: str) -> float:
    if query == name:
        return 1.0
    if sorted(query.split()) == sorted(name.split()):
        return 0.95  # same words, other order ("Hauptbahnhof Bochum")
    if name.startswith(query + " ") or query in name.split():
        return 0.9
    ratio = SequenceMatcher(None, query, name).ratio()
    return ratio if ratio >= _FUZZY_THRESHOLD else 0.0


def match_stops(stops: Sequence[Stop], query: str, limit: int = 3) -> list[Stop]:
    """Return the best-matching stops from ``stops``, best first."""
    normalized = normalize(query)
    if not normalized:
        return []
    scored = [
        (score, stop) for stop in stops if (score := _score(normalized, normalize(stop.name))) > 0
    ]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [stop for _, stop in scored[:limit]]


def find_stops(tenant_id: uuid.UUID, query: str, limit: int = 3) -> list[Stop]:
    """Return the tenant's best-matching synthetic stops. Never other tenants' stops."""
    return match_stops(SYNTHETIC_STOPS.get(tenant_id, ()), query, limit)
