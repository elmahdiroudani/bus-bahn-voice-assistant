"""Departure inquiry: the application-owned state behind the voice agent's tools.

The model interprets what the caller says; this class owns what was offered, what was
confirmed, and what may be answered. Without a departure source, the only possible outcome is
``unavailable``. With the LOCAL TEST DB OpenBoards source, confirmed DB stations get live rail
departures; every failure is reported as ``source_error`` and never turned into data.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol

from bus_bahn_hotline.transit.db_stations import DB_STATIONS
from bus_bahn_hotline.transit.openboards import Departure, DepartureBoard, DepartureSourceError
from bus_bahn_hotline.transit.synthetic_stops import SYNTHETIC_STOPS, Stop, match_stops


class DepartureSource(Protocol):
    async def departures(self, eva: str, now: datetime, *, limit: int = 5) -> DepartureBoard: ...


@dataclass(frozen=True, slots=True)
class SearchResult:
    status: Literal["no_match", "single_match", "ambiguous"]
    candidates: list[Stop] = field(default_factory=list[Stop])


@dataclass(frozen=True, slots=True)
class ConfirmResult:
    status: Literal["confirmed", "not_offered", "needs_readback"]
    stop: Stop | None = None


@dataclass(frozen=True, slots=True)
class DeparturesResult:
    status: Literal[
        "needs_confirmation", "unavailable", "available", "no_departures", "source_error"
    ]
    reason: str | None = None
    stop: Stop | None = None
    departures: list[Departure] = field(default_factory=list[Departure])
    source: str | None = None
    retrieved_at: datetime | None = None


def _now() -> datetime:
    return datetime.now().astimezone()


class DepartureInquiry:
    """Per-session state for one caller. Not shared between sessions or tenants.

    Read-back rule: a stop can only be confirmed in a *later* caller turn than the one in which
    it was offered, so the caller must have heard the read-back and answered it. ``user_turn`` is
    the number of caller messages so far, taken from the conversation history by the voice layer.
    """

    def __init__(
        self,
        tenant_id: uuid.UUID,
        *,
        source: DepartureSource | None = None,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        self._tenant_id = tenant_id
        self._source = source
        self._clock = clock
        self._stops: tuple[Stop, ...] = (
            tuple(
                Stop(stop_id=f"DB:{s.eva}", name=s.name, eva=s.eva)
                for s in DB_STATIONS.get(tenant_id, ())
            )
            if source is not None
            else SYNTHETIC_STOPS.get(tenant_id, ())
        )
        self._offered: dict[str, Stop] = {}
        self._confirmed: Stop | None = None
        self._offered_in_turn = 0

    def search(self, query: str, *, user_turn: int) -> SearchResult:
        """Look up stops; a new search replaces earlier offers and clears any confirmation."""
        candidates = match_stops(self._stops, query)
        self._offered = {stop.stop_id: stop for stop in candidates}
        self._offered_in_turn = user_turn
        self._confirmed = None
        if not candidates:
            return SearchResult(status="no_match")
        status = "single_match" if len(candidates) == 1 else "ambiguous"
        return SearchResult(status=status, candidates=candidates)

    def confirm(self, stop_id: str, *, user_turn: int) -> ConfirmResult:
        """Accept only a stop offered by the latest search, confirmed in a later user turn."""
        stop = self._offered.get(stop_id)
        if stop is None:
            return ConfirmResult(status="not_offered")
        if user_turn <= self._offered_in_turn:
            return ConfirmResult(status="needs_readback")
        self._confirmed = stop
        return ConfirmResult(status="confirmed", stop=stop)

    async def departures(self) -> DeparturesResult:
        stop = self._confirmed
        if stop is None:
            return DeparturesResult(status="needs_confirmation", reason="stop_not_confirmed")
        if stop.eva is None or self._source is None:
            return DeparturesResult(
                status="unavailable", reason="no_authorized_live_source", stop=stop
            )
        try:
            board = await self._source.departures(stop.eva, self._clock())
        except DepartureSourceError as exc:
            return DeparturesResult(status="source_error", reason=exc.kind, stop=stop)
        return DeparturesResult(
            status="available" if board.departures else "no_departures",
            stop=stop,
            departures=board.departures,
            source=board.source,
            retrieved_at=board.retrieved_at,
        )
