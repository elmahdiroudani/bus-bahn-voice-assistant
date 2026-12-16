"""OpenBoards client: request shape, tolerant parsing, explicit errors.

All fixture data is synthetic (invented lines, stations and times) in the response *shape*
observed from the real API on 2026-12-01. No real DB response is stored in the repository.
"""

import json
from datetime import datetime
from typing import Any

import httpx2
import pytest

from bus_bahn_hotline.tenancy.demo_tenants import DEMO_TENANTS
from bus_bahn_hotline.transit.db_stations import DB_STATIONS
from bus_bahn_hotline.transit.openboards import (
    OPENBOARDS_SOURCE,
    DepartureSourceError,
    OpenBoardsClient,
)

NOW = datetime.fromisoformat("2026-12-01T21:30:00+01:00")
STATION = "9900001"  # synthetic
NEARBY = "990000"  # synthetic nearby bus stop


def departure(
    *,
    eva: str = STATION,
    line: str = "RE99",
    label: str = "Synthetic Express",
    destination: str = "9900002",
    time: str = "2026-12-01T21:41:00+01:00",
    time_schedule: str = "2026-12-01T21:38:00+01:00",
    time_type: str = "PREVIEW",
    platform: str | None = "4",
    cancelled: bool | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "departureId": "synthetic",
        "evaNumber": eva,
        "time": time,
        "timeSchedule": time_schedule,
        "timeType": time_type,
        "transport": {
            "type": "REGIONAL_TRAIN",
            "category": "RE",
            "label": label,
            "line": {"name": line},
            "direction": {"stopPlaces": [{"evaNumber": destination}]},
            "unknownFutureField": {"ignored": True},
        },
        "messages": [],
    }
    if platform is not None:
        item["platform"] = {"name": platform}
        item["platformSchedule"] = {"name": platform}
    if cancelled is not None:
        item["cancelled"] = cancelled
    return item


def payload(*departures: dict[str, Any]) -> dict[str, Any]:
    return {
        "departures": list(departures),
        "stopPlaces": [
            {
                "evaNumber": STATION,
                "localizedNames": [{"language": "deu", "name": "Teststadt Hbf"}],
            },
            {"evaNumber": "9900002", "localizedNames": [{"language": "deu", "name": "Musterdorf"}]},
            {
                "evaNumber": "9900003",
                "localizedNames": [{"language": "deu", "name": "Beispielheim"}],
            },
        ],
        "meta": {"consideredStopPlaces": [STATION, NEARBY]},
    }


def client_for(handler: Any) -> OpenBoardsClient:
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    return OpenBoardsClient(client_id="synthetic-client", api_key="synthetic-key", http=http)


def respond(body: dict[str, Any], status: int = 200) -> Any:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, json=body)

    return handler


def test_every_demo_tenant_has_verified_db_stations() -> None:
    evas = [s.eva for stations in DB_STATIONS.values() for s in stations]

    assert all(DB_STATIONS[t.tenant_id] for t in DEMO_TENANTS)
    assert len(evas) == len(set(evas))
    assert all(eva.isdigit() and len(eva) == 7 for eva in evas)


async def test_request_shape_and_headers() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=payload())

    await client_for(handler).departures(STATION, NOW)

    [request] = seen
    assert request.method == "POST"
    assert str(request.url) == (
        "https://apis.deutschebahn.com/db-api-marketplace/apis/open-boards/v1/departures"
    )
    assert request.headers["DB-Client-Id"] == "synthetic-client"
    assert request.headers["DB-Api-Key"] == "synthetic-key"
    body = json.loads(request.content)
    assert body["stopPlaceOrStation"] == {"evaNumbers": [STATION]}
    assert body["timeWindow"] == {"timeStart": "2026-12-01T21:30:00+01:00"}


async def test_parses_departures_with_destination_names_and_source() -> None:
    board = await client_for(respond(payload(departure()))).departures(STATION, NOW)

    [dep] = board.departures
    assert dep.line == "RE99"
    assert dep.destination == "Musterdorf"
    assert dep.planned.isoformat() == "2026-12-01T21:38:00+01:00"
    assert dep.expected is not None
    assert dep.expected.isoformat() == "2026-12-01T21:41:00+01:00"
    assert dep.platform == "4"
    assert dep.cancelled is False
    assert board.source == OPENBOARDS_SOURCE
    assert board.station_name == "Teststadt Hbf"
    assert board.retrieved_at == NOW


async def test_only_departures_at_the_requested_station_are_kept() -> None:
    board = await client_for(
        respond(payload(departure(), departure(eva=NEARBY, line="Bus 999")))
    ).departures(STATION, NOW)

    assert [d.line for d in board.departures] == ["RE99"]


async def test_sorted_by_expected_time_and_limited() -> None:
    deps = [departure(line=f"RE{n}", time=f"2026-12-01T21:{50 - n}:00+01:00") for n in range(1, 9)]

    board = await client_for(respond(payload(*deps))).departures(STATION, NOW, limit=3)

    assert [d.line for d in board.departures] == ["RE8", "RE7", "RE6"]


async def test_scheduled_only_has_no_expected_time() -> None:
    board = await client_for(respond(payload(departure(time_type="SCHEDULE")))).departures(
        STATION, NOW
    )

    assert board.departures[0].expected is None


async def test_unknown_time_type_is_not_presented_as_forecast() -> None:
    board = await client_for(respond(payload(departure(time_type="SOMETHING_NEW")))).departures(
        STATION, NOW
    )

    assert board.departures[0].expected is None


async def test_cancelled_flag_and_missing_platform() -> None:
    board = await client_for(respond(payload(departure(cancelled=True, platform=None)))).departures(
        STATION, NOW
    )

    [dep] = board.departures
    assert dep.cancelled is True
    assert dep.platform is None


async def test_unknown_destination_id_falls_back_to_none() -> None:
    board = await client_for(respond(payload(departure(destination="9909999")))).departures(
        STATION, NOW
    )

    assert board.departures[0].destination is None


@pytest.mark.parametrize(
    ("status", "kind"),
    [(401, "not_authorized"), (403, "not_authorized"), (429, "rate_limited"), (500, "http_error")],
)
async def test_http_errors_raise_explicit_source_error(status: int, kind: str) -> None:
    with pytest.raises(DepartureSourceError) as exc_info:
        await client_for(respond({"httpMessage": "nope"}, status)).departures(STATION, NOW)

    assert exc_info.value.kind == kind
    assert "synthetic-key" not in str(exc_info.value)


async def test_timeout_raises_source_error() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("synthetic timeout", request=request)

    with pytest.raises(DepartureSourceError) as exc_info:
        await client_for(handler).departures(STATION, NOW)

    assert exc_info.value.kind == "timeout"


@pytest.mark.parametrize(
    "body",
    [
        {"unexpected": True},
        {"departures": [{"evaNumber": STATION}], "stopPlaces": []},
        {"departures": "not a list", "stopPlaces": []},
    ],
)
async def test_malformed_response_raises_source_error(body: dict[str, Any]) -> None:
    with pytest.raises(DepartureSourceError) as exc_info:
        await client_for(respond(body)).departures(STATION, NOW)

    assert exc_info.value.kind == "invalid_response"


async def test_non_json_response_raises_source_error() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, text="<html>maintenance</html>")

    with pytest.raises(DepartureSourceError) as exc_info:
        await client_for(handler).departures(STATION, NOW)

    assert exc_info.value.kind == "invalid_response"
