"""Real model + real DB OpenBoards (LOCAL TEST ONLY): no invented times.

Run explicitly:  uv run pytest -m "livekit and dbapi"
Every clock time the assistant says must appear in the get_departures tool output.
"""

import json
import re
from collections.abc import AsyncIterator
from typing import Any, cast

import httpx2
import pytest
from livekit.agents import AgentSession, inference
from livekit.agents.voice.run_result import RunResult
from pydantic import SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from bus_bahn_hotline.config import Settings
from bus_bahn_hotline.tenancy.demo_tenants import get_demo_tenant
from bus_bahn_hotline.transit.openboards import OpenBoardsClient
from bus_bahn_hotline.voice.agent import HotlineAgent

pytestmark = [pytest.mark.livekit, pytest.mark.dbapi]

MODEL: str = Settings.model_fields["voice_llm_model"].default
CLOCK = re.compile(r"\b(\d{1,2})[:.](\d{2})\b")


class Credentials(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    livekit_api_key: SecretStr
    livekit_api_secret: SecretStr
    bbh_db_client_id: SecretStr
    bbh_db_api_key: SecretStr


@pytest.fixture
async def session() -> AsyncIterator[AgentSession[None]]:
    try:
        creds = Credentials()  # pyright: ignore[reportCallIssue]
    except ValidationError:
        pytest.fail("Needs LIVEKIT_API_KEY/SECRET and BBH_DB_CLIENT_ID/API_KEY.", pytrace=False)
    tenant = get_demo_tenant("bogestra")
    assert tenant is not None
    llm = inference.LLM(
        model=MODEL,
        api_key=creds.livekit_api_key.get_secret_value(),
        api_secret=creds.livekit_api_secret.get_secret_value(),
    )
    async with httpx2.AsyncClient() as http, llm:
        source = OpenBoardsClient(
            client_id=creds.bbh_db_client_id.get_secret_value(),
            api_key=creds.bbh_db_api_key.get_secret_value(),
            http=http,
        )
        agent_session: AgentSession[None] = AgentSession(llm=llm)
        async with agent_session:
            await agent_session.start(HotlineAgent(tenant, departure_source=source))  # pyright: ignore[reportUnknownMemberType]
            yield agent_session


async def run(session: AgentSession[None], text: str) -> RunResult[Any]:
    return cast(RunResult[Any], await session.run(user_input=text))  # pyright: ignore[reportUnknownMemberType]


def _clock_times(text: str) -> set[str]:
    return {f"{int(h):02d}:{m}" for h, m in CLOCK.findall(text)}


async def test_spoken_times_come_only_from_db_data(session: AgentSession[None]) -> None:
    first = await run(session, "Wann fährt der nächste Zug ab Bochum Hauptbahnhof?")
    assert [e.item.name for e in first.events if e.type == "function_call"] == ["search_stop"]

    second = await run(session, "Ja, genau.")

    names = [e.item.name for e in second.events if e.type == "function_call"]
    assert names == ["confirm_stop", "get_departures"]
    outputs = [e.item.output for e in second.events if e.type == "function_call_output"]
    departures_output = json.loads(outputs[-1])
    assert departures_output["status"] in {"available", "no_departures", "source_error"}
    spoken = " ".join(
        e.item.text_content or ""
        for e in second.events
        if e.type == "message" and e.item.role == "assistant"
    )
    allowed = _clock_times(outputs[-1])
    assert _clock_times(spoken) <= allowed, f"invented times: {_clock_times(spoken) - allowed}"
