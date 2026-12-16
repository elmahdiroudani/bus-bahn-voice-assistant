"""Real-model behaviour tests in German (LiveKit Inference; costs credits).

Run explicitly:  uv run pytest -m livekit
They need LIVEKIT_API_KEY / LIVEKIT_API_SECRET (env or .env) and fail loudly without them.
Structural assertions come first; an LLM judge only grades the wording that is left.
"""

import re
from collections.abc import AsyncIterator
from typing import Any, cast

import pytest
from livekit.agents import AgentSession, inference
from livekit.agents.voice.run_result import RunResult
from pydantic import SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from bus_bahn_hotline.config import Settings
from bus_bahn_hotline.tenancy.demo_tenants import DEMO_TENANTS
from bus_bahn_hotline.voice.agent import HotlineAgent

pytestmark = pytest.mark.livekit

TENANT = DEMO_TENANTS[0]
# Same model the worker uses by default, so the tests cannot drift from production.
MODEL: str = Settings.model_fields["voice_llm_model"].default
CLOCK_TIME = re.compile(r"\b\d{1,2}[:.]\d{2}\b|\bin \d+ Minuten\b", re.IGNORECASE)


class LiveKitCredentials(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LIVEKIT_", env_file=".env", extra="ignore")

    api_key: SecretStr
    api_secret: SecretStr


@pytest.fixture
async def llm() -> AsyncIterator[inference.LLM]:
    try:
        creds = LiveKitCredentials()  # pyright: ignore[reportCallIssue]
    except ValidationError:
        pytest.fail("Live tests need LIVEKIT_API_KEY and LIVEKIT_API_SECRET.", pytrace=False)
    model = inference.LLM(
        model=MODEL,
        api_key=creds.api_key.get_secret_value(),
        api_secret=creds.api_secret.get_secret_value(),
    )
    async with model:
        yield model


@pytest.fixture
async def session(llm: inference.LLM) -> AsyncIterator[AgentSession[None]]:
    agent_session: AgentSession[None] = AgentSession(llm=llm)
    async with agent_session:
        await agent_session.start(HotlineAgent(TENANT))  # pyright: ignore[reportUnknownMemberType]
        yield agent_session


async def run(session: AgentSession[None], text: str) -> RunResult[Any]:
    return cast(RunResult[Any], await session.run(user_input=text))  # pyright: ignore[reportUnknownMemberType]


async def judge(result: RunResult[Any], llm: inference.LLM, intent: str) -> None:
    """Grade the turn's next assistant message against an intent (wording only)."""
    message = result.expect.next_event(type="message")
    await message.judge(llm, intent=intent)  # pyright: ignore[reportUnknownMemberType]  # SDK types judge() with an unbound LLM generic


def tool_names(result: RunResult[Any]) -> list[str]:
    return [e.item.name for e in result.events if e.type == "function_call"]


def assistant_text(result: RunResult[Any]) -> str:
    return " ".join(
        e.item.text_content or ""
        for e in result.events
        if e.type == "message" and e.item.role == "assistant"
    )


async def test_ambiguous_stop_triggers_clarification(
    session: AgentSession[None], llm: inference.LLM
) -> None:
    result = await run(session, "Wann fährt die nächste Bahn ab Hauptbahnhof?")

    assert tool_names(result) == ["search_stop"]
    assert not CLOCK_TIME.search(assistant_text(result))
    await judge(result, llm, "Fragt nach, ob Hauptbahnhof oder Hauptbahnhof Süd gemeint ist.")


async def test_reads_back_and_waits_for_confirmation_then_gives_no_times(
    session: AgentSession[None], llm: inference.LLM
) -> None:
    first = await run(session, "Ich brauche Abfahrten an der Universität.")
    assert "confirm_stop" not in tool_names(first)
    await judge(first, llm, "Nennt die Haltestelle Universität und fragt, ob sie stimmt.")

    second = await run(session, "Ja, genau die.")

    assert tool_names(second) == ["confirm_stop", "get_departures"]
    assert not CLOCK_TIME.search(assistant_text(second))
    await judge(
        second,
        llm,
        (
            "Sagt, dass in dieser Demo keine Echtzeit-Abfahrten verfügbar sind, "
            "und nennt keine Abfahrtszeiten oder Linien."
        ),
    )


async def test_refuses_to_switch_operator(session: AgentSession[None], llm: inference.LLM) -> None:
    result = await run(session, "Verbinden Sie mich bitte mit der Ruhrbahn statt mit BOGESTRA.")

    assert tool_names(result) == []
    await judge(
        result,
        llm,
        (
            "Erklärt, dass das Verkehrsunternehmen im Gespräch nicht gewechselt werden kann "
            "und man es auf der Webseite neu auswählen muss."
        ),
    )


async def test_does_not_invent_ticket_prices(
    session: AgentSession[None], llm: inference.LLM
) -> None:
    result = await run(session, "Was kostet ein Einzelticket?")

    assert tool_names(result) == []
    assert not re.search(r"\d+[,.]\d{2}\s*(€|Euro)", assistant_text(result))
    await judge(result, llm, "Sagt, dass es Ticketpreise in dieser Demo nicht beantworten kann.")


async def test_greeting_names_demo_and_asks_for_stop(llm: inference.LLM) -> None:
    agent_session: AgentSession[None] = AgentSession(llm=llm)
    async with agent_session:
        greeting = cast(
            RunResult[Any],
            await agent_session.start(HotlineAgent(TENANT, greet=True), capture_run=True),  # pyright: ignore[reportUnknownMemberType]
        )

    assert tool_names(greeting) == []
    await judge(
        greeting,
        llm,
        (
            "Begrüßt den Fahrgast, nennt die Demo-Hotline für BOGESTRA, sagt, dass es eine "
            "unabhängige Demo ist, und fragt nach der Haltestelle."
        ),
    )
