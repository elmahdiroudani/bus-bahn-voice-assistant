"""Offline SDK tests: tool plumbing between AgentSession and HotlineAgent (no model, no network).

A scripted LLM decides which tool to call; these tests prove what our tools do with it. Language
understanding is covered separately by the real-model tests in test_agent_live.py.
"""

import json
from datetime import datetime
from typing import Any, cast

from livekit.agents import AgentSession
from livekit.agents.voice.run_result import RunResult

from bus_bahn_hotline.tenancy.demo_tenants import DEMO_TENANTS
from bus_bahn_hotline.transit.openboards import Departure, DepartureBoard
from bus_bahn_hotline.transit.synthetic_stops import SYNTHETIC_STOPS
from bus_bahn_hotline.voice.agent import HotlineAgent
from bus_bahn_hotline.voice.prompts import instructions_for
from tests.agent.scripted_llm import ScriptedLLM, Step, call, say

TENANT_A = DEMO_TENANTS[0]
TENANT_B = DEMO_TENANTS[1]


def stop_id(tenant_index: int, name: str) -> str:
    tenant = DEMO_TENANTS[tenant_index]
    return next(s.stop_id for s in SYNTHETIC_STOPS[tenant.tenant_id] if s.name == name)


async def run_turns(
    steps: list[Step], user_inputs: list[str], *, tenant_index: int = 0
) -> list[RunResult[Any]]:
    """Run several user turns in one session; the scripted LLM steps are consumed in order."""
    llm = ScriptedLLM(steps)
    session: AgentSession[None] = AgentSession(llm=llm)
    results: list[RunResult[Any]] = []
    async with session:
        await session.start(HotlineAgent(DEMO_TENANTS[tenant_index]))  # pyright: ignore[reportUnknownMemberType]  # SDK's RunResult generic is unbound
        for text in user_inputs:
            result = cast(RunResult[Any], await session.run(user_input=text))  # pyright: ignore[reportUnknownMemberType]
            results.append(result)
    assert llm.remaining == 0, "scripted steps left over: the session made fewer LLM calls"
    return results


async def run_turn(steps: list[Step], user_input: str, *, tenant_index: int = 0) -> RunResult[Any]:
    [result] = await run_turns(steps, [user_input], tenant_index=tenant_index)
    return result


def tool_output(result: RunResult[Any]) -> dict[str, Any]:
    output = result.expect.next_event().is_function_call_output().event().item.output
    parsed: dict[str, Any] = json.loads(output)
    return parsed


async def test_ambiguous_stop_search_returns_candidates_for_clarification() -> None:
    result = await run_turn(
        [call("search_stop", name="Hauptbahnhof"), say("Meinen Sie Hauptbahnhof oder Süd?")],
        "Wann fährt der nächste Bus ab Hauptbahnhof?",
    )

    result.expect.next_event().is_function_call(
        name="search_stop", arguments={"name": "Hauptbahnhof"}
    )
    output = tool_output(result)
    assert output["status"] == "ambiguous"
    assert {c["name"] for c in output["candidates"]} >= {"Hauptbahnhof", "Hauptbahnhof Süd"}
    result.expect.next_event().is_message(role="assistant")
    result.expect.no_more_events()


async def test_search_only_returns_own_tenant_stops() -> None:
    result = await run_turn(
        [call("search_stop", name="Hauptbahnhof"), say("…")], "Hauptbahnhof", tenant_index=1
    )

    result.expect.next_event().is_function_call(name="search_stop")
    own_ids = {s.stop_id for s in SYNTHETIC_STOPS[TENANT_B.tenant_id]}
    assert {c["stop_id"] for c in tool_output(result)["candidates"]} <= own_ids


async def test_confirm_in_later_turn_then_departures_are_unavailable() -> None:
    uni = stop_id(0, "Universität")
    stop = {"stop_id": uni, "name": "Universität"}
    first, second = await run_turns(
        [
            call("search_stop", name="Universität"),
            say("Universität, ist das richtig?"),
            call("confirm_stop", stop_id=uni),
            call("get_departures"),
            say("Echtzeit-Abfahrten sind in dieser Demo nicht verfügbar."),
        ],
        ["Abfahrten an der Universität, bitte.", "Ja, genau die."],
    )

    first.expect.next_event().is_function_call(name="search_stop")
    assert tool_output(first)["status"] == "single_match"
    first.expect.next_event().is_message(role="assistant")
    first.expect.no_more_events()

    second.expect.next_event().is_function_call(name="confirm_stop", arguments={"stop_id": uni})
    assert tool_output(second) == {"status": "confirmed", "stop": stop}
    second.expect.next_event().is_function_call(name="get_departures")
    assert tool_output(second) == {
        "status": "unavailable",
        "reason": "no_authorized_live_source",
        "stop": stop,
    }
    second.expect.next_event().is_message(role="assistant")
    second.expect.no_more_events()


async def test_confirm_in_same_turn_as_search_needs_readback() -> None:
    uni = stop_id(0, "Universität")
    result = await run_turn(
        [
            call("search_stop", name="Universität"),
            call("confirm_stop", stop_id=uni),
            call("get_departures"),
            say("…"),
        ],
        "Universität, ja genau die.",
    )

    result.expect.skip_next(2)
    result.expect.next_event().is_function_call(name="confirm_stop")
    assert tool_output(result) == {"status": "needs_readback"}
    result.expect.next_event().is_function_call(name="get_departures")
    assert tool_output(result) == {"status": "needs_confirmation", "reason": "stop_not_confirmed"}


async def test_new_search_after_confirmation_clears_it() -> None:
    uni = stop_id(0, "Universität")
    *_, third = await run_turns(
        [
            call("search_stop", name="Universität"),
            say("Universität?"),
            call("confirm_stop", stop_id=uni),
            say("Bestätigt."),
            call("search_stop", name="Rathaus"),
            call("get_departures"),
            say("…"),
        ],
        ["Universität", "Ja.", "Doch lieber Rathaus."],
    )

    third.expect.skip_next(2)
    third.expect.next_event().is_function_call(name="get_departures")
    assert tool_output(third)["status"] == "needs_confirmation"


async def test_confirm_of_stop_never_offered_is_rejected() -> None:
    rathaus = stop_id(0, "Rathaus")
    result = await run_turn(
        [call("search_stop", name="Universität"), call("confirm_stop", stop_id=rathaus), say("…")],
        "Universität",
    )

    result.expect.next_event().is_function_call(name="search_stop")
    result.expect.skip_next()
    result.expect.next_event().is_function_call(name="confirm_stop")
    assert tool_output(result) == {"status": "not_offered"}


async def test_confirm_of_other_tenants_stop_is_rejected() -> None:
    foreign = stop_id(1, "Hauptbahnhof")
    result = await run_turn(
        [call("search_stop", name="Hauptbahnhof"), call("confirm_stop", stop_id=foreign), say("…")],
        "Hauptbahnhof",
    )

    result.expect.skip_next(2)
    result.expect.next_event().is_function_call(name="confirm_stop")
    assert tool_output(result) == {"status": "not_offered"}


async def test_departures_without_confirmation_need_confirmation() -> None:
    result = await run_turn([call("get_departures"), say("…")], "Wann kommt der Bus?")

    result.expect.next_event().is_function_call(name="get_departures")
    assert tool_output(result) == {"status": "needs_confirmation", "reason": "stop_not_confirmed"}


async def test_greeting_runs_on_enter_only_when_requested() -> None:
    llm = ScriptedLLM([say("Willkommen bei der Demo-Hotline.")])
    session: AgentSession[None] = AgentSession(llm=llm)
    async with session:
        greeting = cast(
            RunResult[Any],
            await session.start(HotlineAgent(TENANT_A, greet=True), capture_run=True),  # pyright: ignore[reportUnknownMemberType]
        )

    greeting.expect.next_event().is_agent_handoff(new_agent_type=HotlineAgent)
    greeting.expect.next_event().is_message(role="assistant")
    greeting.expect.no_more_events()
    assert llm.remaining == 0


async def test_no_greeting_by_default() -> None:
    llm = ScriptedLLM([say("unused")])
    session: AgentSession[None] = AgentSession(llm=llm)
    async with session:
        await session.start(HotlineAgent(TENANT_A))  # pyright: ignore[reportUnknownMemberType]

    assert llm.remaining == 1


def test_instructions_name_tenant_and_forbid_departure_claims() -> None:
    instructions = instructions_for(TENANT_A)

    assert TENANT_A.display_name in instructions
    assert "erfinde oder schätze sie nie" in instructions
    assert "nur aus einem get_departures-Ergebnis" in instructions


def test_db_test_mode_instructions_list_stations_and_source() -> None:
    instructions = instructions_for(TENANT_A, db_station_names=["Bochum Hauptbahnhof"])

    assert "Bochum Hauptbahnhof" in instructions
    assert "Testmodus" in instructions
    assert "höchstens drei" in instructions


class _FakeSource:
    async def departures(self, eva: str, now: datetime, *, limit: int = 5) -> DepartureBoard:
        return DepartureBoard(
            station_name="Synthetic",
            departures=[
                Departure(
                    line="RE99",
                    destination="Musterdorf",
                    planned=datetime.fromisoformat("2026-12-01T21:38:00+01:00"),
                    expected=datetime.fromisoformat("2026-12-01T21:41:00+01:00"),
                    platform="4",
                    cancelled=False,
                )
            ],
            source="SyntheticSource",
            retrieved_at=datetime.fromisoformat("2026-12-01T21:30:05+01:00"),
        )


async def test_db_station_departures_reach_the_model_as_facts() -> None:
    llm = ScriptedLLM(
        [
            call("search_stop", name="Bochum Hbf"),
            say("Bochum Hauptbahnhof, richtig?"),
            call("confirm_stop", stop_id="DB:8000041"),
            call("get_departures"),
            say("Der RE99 nach Musterdorf fährt voraussichtlich um 21:41."),
        ]
    )
    session: AgentSession[None] = AgentSession(llm=llm)
    results: list[RunResult[Any]] = []
    async with session:
        await session.start(HotlineAgent(TENANT_A, departure_source=_FakeSource()))  # pyright: ignore[reportUnknownMemberType]
        for text in ["Bochum Hauptbahnhof bitte", "Ja"]:
            result = cast(RunResult[Any], await session.run(user_input=text))  # pyright: ignore[reportUnknownMemberType]
            results.append(result)
    _first, second = results

    second.expect.skip_next(2)
    second.expect.next_event().is_function_call(name="get_departures")
    assert tool_output(second) == {
        "status": "available",
        "stop": {"stop_id": "DB:8000041", "name": "Bochum Hauptbahnhof"},
        "departures": [
            {
                "line": "RE99",
                "destination": "Musterdorf",
                "planned": "21:38",
                "expected": "21:41",
                "platform": "4",
                "cancelled": False,
            }
        ],
        "source": "SyntheticSource",
        "retrieved_at": "21:30",
    }
