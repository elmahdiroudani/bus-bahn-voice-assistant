"""Departure inquiry rules: clarification, confirmation and the no-invented-departures invariant."""

import re
from datetime import datetime

import pytest

from bus_bahn_hotline.tenancy.demo_tenants import DEMO_TENANTS
from bus_bahn_hotline.transit.inquiry import DepartureInquiry
from bus_bahn_hotline.transit.openboards import (
    Departure,
    DepartureBoard,
    DepartureSourceError,
)
from bus_bahn_hotline.transit.synthetic_stops import SYNTHETIC_STOPS, find_stops

TENANT_A = DEMO_TENANTS[0].tenant_id
TENANT_B = DEMO_TENANTS[1].tenant_id


def test_every_demo_tenant_has_synthetic_stops_with_syn_ids() -> None:
    for tenant in DEMO_TENANTS:
        stops = SYNTHETIC_STOPS[tenant.tenant_id]
        assert stops
        assert all(stop.stop_id.startswith("SYN:") for stop in stops)


def test_stop_ids_are_unique_across_tenants() -> None:
    ids = [stop.stop_id for stops in SYNTHETIC_STOPS.values() for stop in stops]
    assert len(ids) == len(set(ids))


def test_find_stops_is_case_and_umlaut_insensitive() -> None:
    names = [s.name for s in find_stops(TENANT_A, "hauptbahnhof sued")]

    assert names[0] == "Hauptbahnhof Süd"


def test_find_stops_only_returns_own_tenant_stops() -> None:
    own_ids = {s.stop_id for s in SYNTHETIC_STOPS[TENANT_A]}

    assert all(s.stop_id in own_ids for s in find_stops(TENANT_A, "Hauptbahnhof"))


def test_search_ambiguous_name_offers_several_candidates() -> None:
    inquiry = DepartureInquiry(TENANT_A)

    result = inquiry.search("Hauptbahnhof", user_turn=1)

    assert result.status == "ambiguous"
    assert {c.name for c in result.candidates} >= {"Hauptbahnhof", "Hauptbahnhof Süd"}


def test_search_unique_name_is_single_match() -> None:
    result = DepartureInquiry(TENANT_A).search("Universität", user_turn=1)

    assert result.status == "single_match"
    assert [c.name for c in result.candidates] == ["Universität"]


def test_search_gibberish_is_no_match() -> None:
    result = DepartureInquiry(TENANT_A).search("Xylophonweg zweiundzwanzig", user_turn=1)

    assert result.status == "no_match"
    assert result.candidates == []


@pytest.mark.parametrize("query", ["", "   "])
def test_search_blank_is_no_match(query: str) -> None:
    assert DepartureInquiry(TENANT_A).search(query, user_turn=1).status == "no_match"


def test_confirm_offered_stop() -> None:
    inquiry = DepartureInquiry(TENANT_A)
    candidate = inquiry.search("Universität", user_turn=1).candidates[0]

    result = inquiry.confirm(candidate.stop_id, user_turn=2)

    assert result.status == "confirmed"
    assert result.stop == candidate


def test_confirm_rejects_stop_that_was_never_offered() -> None:
    inquiry = DepartureInquiry(TENANT_A)
    inquiry.search("Universität", user_turn=1)
    not_offered = next(s for s in SYNTHETIC_STOPS[TENANT_A] if s.name == "Rathaus")

    assert inquiry.confirm(not_offered.stop_id, user_turn=2).status == "not_offered"


def test_confirm_rejects_other_tenants_stop() -> None:
    inquiry = DepartureInquiry(TENANT_A)
    inquiry.search("Hauptbahnhof", user_turn=1)
    foreign = SYNTHETIC_STOPS[TENANT_B][0]

    result = inquiry.confirm(foreign.stop_id, user_turn=2)

    assert result.status == "not_offered"
    assert result.stop is None


def test_confirm_before_any_search_is_rejected() -> None:
    stop = SYNTHETIC_STOPS[TENANT_A][0]

    assert DepartureInquiry(TENANT_A).confirm(stop.stop_id, user_turn=2).status == "not_offered"


async def test_new_search_clears_previous_confirmation() -> None:
    inquiry = DepartureInquiry(TENANT_A)
    stop = inquiry.search("Universität", user_turn=1).candidates[0]
    assert inquiry.confirm(stop.stop_id, user_turn=2).status == "confirmed"

    inquiry.search("Rathaus", user_turn=3)

    assert (await inquiry.departures()).status == "needs_confirmation"


async def test_departures_before_confirmation_needs_confirmation() -> None:
    inquiry = DepartureInquiry(TENANT_A)
    inquiry.search("Universität", user_turn=1)

    result = await inquiry.departures()

    assert result.status == "needs_confirmation"
    assert result.stop is None


async def test_departures_after_confirmation_are_unavailable_never_data() -> None:
    inquiry = DepartureInquiry(TENANT_A)
    stop = inquiry.search("Universität", user_turn=1).candidates[0]
    inquiry.confirm(stop.stop_id, user_turn=2)

    result = await inquiry.departures()

    assert result.status == "unavailable"
    assert result.reason == "no_authorized_live_source"
    assert result.stop == stop
    assert result.departures == []
    assert result.source is None
    assert not re.search(r"\d{1,2}:\d{2}", repr(result))


async def test_confirm_in_same_turn_as_offer_needs_readback() -> None:
    inquiry = DepartureInquiry(TENANT_A)
    stop = inquiry.search("Universität", user_turn=1).candidates[0]

    result = inquiry.confirm(stop.stop_id, user_turn=1)

    assert result.status == "needs_readback"
    assert result.stop is None
    assert (await inquiry.departures()).status == "needs_confirmation"


def test_confirm_in_later_user_turn_is_accepted() -> None:
    inquiry = DepartureInquiry(TENANT_A)
    stop = inquiry.search("Universität", user_turn=1).candidates[0]

    assert inquiry.confirm(stop.stop_id, user_turn=2).status == "confirmed"


# --- DB OpenBoards local test source -------------------------------------------------------

NOW = datetime.fromisoformat("2026-12-01T21:30:00+01:00")


class FakeSource:
    """In-memory DepartureSource with synthetic departures."""

    def __init__(self, departures: list[Departure] | None = None, error: str | None = None) -> None:
        self.calls: list[str] = []
        self._departures = departures or []
        self._error = error

    async def departures(self, eva: str, now: datetime, *, limit: int = 5) -> DepartureBoard:
        self.calls.append(eva)
        if self._error is not None:
            raise DepartureSourceError(self._error)  # type: ignore[arg-type]
        return DepartureBoard(
            station_name="Synthetic",
            departures=self._departures,
            source="SyntheticSource",
            retrieved_at=now,
        )


SYNTHETIC_DEPARTURE = Departure(
    line="RE99",
    destination="Musterdorf",
    planned=datetime.fromisoformat("2026-12-01T21:38:00+01:00"),
    expected=datetime.fromisoformat("2026-12-01T21:41:00+01:00"),
    platform="4",
    cancelled=False,
)


def db_inquiry(source: FakeSource) -> DepartureInquiry:
    return DepartureInquiry(TENANT_A, source=source, clock=lambda: NOW)


@pytest.mark.parametrize(
    "query", ["Bochum Hauptbahnhof", "Bochum Hbf", "bochum", "Hauptbahnhof Bochum"]
)
def test_with_db_source_search_finds_db_station(query: str) -> None:
    result = db_inquiry(FakeSource()).search(query, user_turn=1)

    assert result.candidates[0].name == "Bochum Hauptbahnhof"
    assert result.candidates[0].stop_id == "DB:8000041"


def test_with_db_source_synthetic_stops_are_not_offered() -> None:
    result = db_inquiry(FakeSource()).search("Universität", user_turn=1)

    assert result.status == "no_match"


async def test_db_station_departures_are_available_with_source() -> None:
    source = FakeSource([SYNTHETIC_DEPARTURE])
    inquiry = db_inquiry(source)
    stop = inquiry.search("Bochum Hbf", user_turn=1).candidates[0]
    inquiry.confirm(stop.stop_id, user_turn=2)

    result = await inquiry.departures()

    assert result.status == "available"
    assert result.departures == [SYNTHETIC_DEPARTURE]
    assert result.source == "SyntheticSource"
    assert result.retrieved_at == NOW
    assert source.calls == ["8000041"]


async def test_db_source_not_called_before_confirmation() -> None:
    source = FakeSource([SYNTHETIC_DEPARTURE])
    inquiry = db_inquiry(source)
    inquiry.search("Bochum Hbf", user_turn=1)

    assert (await inquiry.departures()).status == "needs_confirmation"
    assert source.calls == []


async def test_empty_board_is_no_departures() -> None:
    inquiry = db_inquiry(FakeSource([]))
    inquiry.confirm(inquiry.search("Bochum Hbf", user_turn=1).candidates[0].stop_id, user_turn=2)

    result = await inquiry.departures()

    assert result.status == "no_departures"
    assert result.departures == []


async def test_source_error_is_reported_never_data() -> None:
    inquiry = db_inquiry(FakeSource(error="timeout"))
    inquiry.confirm(inquiry.search("Bochum Hbf", user_turn=1).candidates[0].stop_id, user_turn=2)

    result = await inquiry.departures()

    assert result.status == "source_error"
    assert result.reason == "timeout"
    assert result.departures == []


async def test_without_source_db_station_ids_are_unknown() -> None:
    inquiry = DepartureInquiry(TENANT_A)

    candidates = inquiry.search("Bochum Hbf", user_turn=1).candidates

    assert all(c.stop_id.startswith("SYN:") and c.eva is None for c in candidates)
