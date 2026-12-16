"""The hotline agent: thin LiveKit tool bindings over the application-owned DepartureInquiry.

Tools return compact JSON facts; the model chooses the wording. The tenant is fixed at
construction from trusted job metadata and is not a tool argument.
"""

import json
import logging
from datetime import datetime
from typing import Any

from livekit.agents import Agent, RunContext, function_tool

from bus_bahn_hotline.tenancy.demo_tenants import DemoTenant
from bus_bahn_hotline.transit.db_stations import DB_STATIONS
from bus_bahn_hotline.transit.inquiry import DepartureInquiry, DepartureSource
from bus_bahn_hotline.transit.openboards import Departure
from bus_bahn_hotline.transit.synthetic_stops import Stop
from bus_bahn_hotline.voice.prompts import greeting_for, instructions_for

logger = logging.getLogger(__name__)


def _stop(stop: Stop | None) -> dict[str, str] | None:
    return None if stop is None else {"stop_id": stop.stop_id, "name": stop.name}


def _hhmm(value: datetime | None) -> str | None:
    """Local clock time as given by the source (its own UTC offset), e.g. "21:41"."""
    return None if value is None else value.strftime("%H:%M")


def _departure(dep: Departure) -> dict[str, Any]:
    return {
        "line": dep.line,
        "destination": dep.destination,
        "planned": _hhmm(dep.planned),
        "expected": _hhmm(dep.expected),
        "platform": dep.platform,
        "cancelled": dep.cancelled,
    }


def _json(payload: dict[str, Any]) -> str:
    """Compact JSON without empty values, so the model only sees facts that exist."""
    return json.dumps(
        {k: v for k, v in payload.items() if v is not None and v != []}, ensure_ascii=False
    )


class HotlineAgent(Agent):
    def __init__(
        self,
        tenant: DemoTenant,
        *,
        greet: bool = False,
        departure_source: DepartureSource | None = None,
    ) -> None:
        db_names = (
            [s.name for s in DB_STATIONS.get(tenant.tenant_id, ())]
            if departure_source is not None
            else None
        )
        # Agent.__init__ has partially unknown parameter types in the SDK's own annotations.
        super().__init__(instructions=instructions_for(tenant, db_station_names=db_names))  # pyright: ignore[reportUnknownMemberType]
        self._inquiry = DepartureInquiry(tenant.tenant_id, source=departure_source)
        self._greeting = greeting_for(tenant) if greet else None

    async def on_enter(self) -> None:
        if self._greeting is not None:
            # Agent.session is typed with an unbound userdata generic in the SDK.
            self.session.generate_reply(instructions=self._greeting)  # pyright: ignore[reportUnknownMemberType]

    def _user_turn(self) -> int:
        """Number of caller messages in the conversation so far (works for voice and text)."""
        return sum(
            1 for item in self.chat_ctx.items if item.type == "message" and item.role == "user"
        )

    @function_tool()
    async def search_stop(self, context: RunContext[None], name: str) -> str:
        """Find stops matching the stop name the caller said. Call this before anything else
        about departures, and again whenever the caller names a different stop.

        Args:
            name: The stop name exactly as the caller said it, for example "Hauptbahnhof".
        """
        result = self._inquiry.search(name, user_turn=self._user_turn())
        logger.info("stop search", extra={"status": result.status, "count": len(result.candidates)})
        return _json({"status": result.status, "candidates": [_stop(c) for c in result.candidates]})

    @function_tool()
    async def confirm_stop(self, context: RunContext[None], stop_id: str) -> str:
        """Record the stop the caller explicitly confirmed after you read its name back.
        Only use a stop_id returned by the latest search_stop call, and only after the caller
        answered your read-back. Returns needs_readback if you have not asked yet.

        Args:
            stop_id: The stop_id of the confirmed candidate.
        """
        result = self._inquiry.confirm(stop_id, user_turn=self._user_turn())
        logger.info("stop confirmation", extra={"status": result.status})
        return _json({"status": result.status, "stop": _stop(result.stop)})

    @function_tool()
    async def get_departures(self, context: RunContext[None]) -> str:
        """Get departures for the confirmed stop. Only call after confirm_stop succeeded."""
        result = await self._inquiry.departures()
        logger.info(
            "departures request",
            extra={
                "status": result.status,
                "reason": result.reason,
                "count": len(result.departures),
            },
        )
        return _json(
            {
                "status": result.status,
                "reason": result.reason,
                "stop": _stop(result.stop),
                "departures": [_departure(d) for d in result.departures],
                "source": result.source,
                "retrieved_at": _hhmm(result.retrieved_at),
            }
        )
