"""Client for the DB OpenBoards departures API. LOCAL TEST ONLY (see docs/data-sources.md).

Request and response shape were verified with real calls on 2026-12-01; the OpenAPI document
was not available, so parsing is tolerant of unknown fields and strict about the fields we use.
Every failure becomes a ``DepartureSourceError`` with a coarse ``kind`` and never carries
credentials. Nothing is cached: each call fetches live data.
"""

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import httpx2
from pydantic import BaseModel, ConfigDict, Field, ValidationError

logger = logging.getLogger(__name__)

OPENBOARDS_URL = "https://apis.deutschebahn.com/db-api-marketplace/apis/open-boards/v1/departures"
OPENBOARDS_SOURCE = "Deutsche Bahn, OpenBoards (Testzugang)"
_FORECAST_TIME_TYPES = frozenset({"PREVIEW", "REAL"})

ErrorKind = Literal["not_authorized", "rate_limited", "http_error", "timeout", "invalid_response"]


class DepartureSourceError(Exception):
    def __init__(self, kind: ErrorKind) -> None:
        super().__init__(f"OpenBoards request failed: {kind}")
        self.kind: ErrorKind = kind


@dataclass(frozen=True, slots=True)
class Departure:
    line: str
    destination: str | None
    planned: datetime
    expected: datetime | None
    platform: str | None
    cancelled: bool


@dataclass(frozen=True, slots=True)
class DepartureBoard:
    station_name: str | None
    departures: list[Departure]
    source: str
    retrieved_at: datetime


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class _Name(_Model):
    name: str


class _EvaRef(_Model):
    eva_number: str = Field(alias="evaNumber")


class _Direction(_Model):
    stop_places: list[_EvaRef] = Field(default_factory=list[_EvaRef], alias="stopPlaces")


class _Transport(_Model):
    line: _Name | None = None
    label: str | None = None
    category: str | None = None
    direction: _Direction | None = None


class _Departure(_Model):
    eva_number: str = Field(alias="evaNumber")
    time: datetime
    time_schedule: datetime = Field(alias="timeSchedule")
    time_type: str = Field(alias="timeType")
    platform: _Name | None = None
    cancelled: bool = False
    transport: _Transport


class _StopPlace(_Model):
    eva_number: str = Field(alias="evaNumber")
    localized_names: list[_Name] = Field(alias="localizedNames")


class _Response(_Model):
    departures: list[_Departure]
    stop_places: list[_StopPlace] = Field(alias="stopPlaces")


def _line_of(transport: _Transport) -> str:
    if transport.line is not None and transport.line.name:
        return transport.line.name
    return transport.category or transport.label or "Zug"


class OpenBoardsClient:
    def __init__(
        self,
        *,
        client_id: str,
        api_key: str,
        http: httpx2.AsyncClient,
        timeout_seconds: float = 5.0,
    ) -> None:
        self._headers = {
            "DB-Client-Id": client_id,
            "DB-Api-Key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        self._http = http
        self._timeout = timeout_seconds

    async def departures(self, eva: str, now: datetime, *, limit: int = 5) -> DepartureBoard:
        """Next departures at exactly this station (nearby stop places are dropped)."""
        body = {
            "stopPlaceOrStation": {"evaNumbers": [eva]},
            "timeWindow": {"timeStart": now.replace(microsecond=0).isoformat()},
            "maxViaStops": 0,
            "maxEntriesPerTransportType": 10,
            "languages": ["deu"],
        }
        try:
            response = await self._http.post(
                OPENBOARDS_URL, json=body, headers=self._headers, timeout=self._timeout
            )
        except httpx2.TimeoutException as exc:
            raise DepartureSourceError("timeout") from exc
        except httpx2.HTTPError as exc:
            raise DepartureSourceError("http_error") from exc

        if response.status_code in (401, 403):
            raise DepartureSourceError("not_authorized")
        if response.status_code == 429:
            raise DepartureSourceError("rate_limited")
        if response.status_code != 200:
            logger.warning("openboards error status", extra={"status": response.status_code})
            raise DepartureSourceError("http_error")

        try:
            parsed = _Response.model_validate(response.json())
        except (json.JSONDecodeError, ValidationError) as exc:
            raise DepartureSourceError("invalid_response") from exc

        names = {
            sp.eva_number: sp.localized_names[0].name
            for sp in parsed.stop_places
            if sp.localized_names
        }
        departures = [
            Departure(
                line=_line_of(d.transport),
                destination=next(
                    (
                        names.get(ref.eva_number)
                        for ref in (
                            d.transport.direction.stop_places if d.transport.direction else []
                        )
                    ),
                    None,
                ),
                planned=d.time_schedule,
                expected=d.time if d.time_type in _FORECAST_TIME_TYPES else None,
                platform=d.platform.name if d.platform else None,
                cancelled=d.cancelled,
            )
            for d in parsed.departures
            if d.eva_number == eva
        ]
        departures.sort(key=lambda dep: dep.expected or dep.planned)
        return DepartureBoard(
            station_name=names.get(eva),
            departures=departures[:limit],
            source=OPENBOARDS_SOURCE,
            retrieved_at=now,
        )
