"""Opt-in live check against the real DB OpenBoards API (LOCAL TEST ONLY).

Run explicitly:  uv run pytest -m dbapi
Needs BBH_DB_CLIENT_ID / BBH_DB_API_KEY (env or .env) and fails loudly without them. Asserts only
the shape and invariants, never specific trains or times, and stores nothing.
"""

from datetime import datetime

import httpx2
import pytest
from pydantic import SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from bus_bahn_hotline.transit.openboards import OPENBOARDS_SOURCE, OpenBoardsClient

pytestmark = pytest.mark.dbapi

BOCHUM_HBF = "8000041"


class DbCredentials(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BBH_DB_", env_file=".env", extra="ignore")

    client_id: SecretStr
    api_key: SecretStr


async def test_bochum_hbf_departures_are_parsed() -> None:
    try:
        creds = DbCredentials()  # pyright: ignore[reportCallIssue]
    except ValidationError:
        pytest.fail("Live DB test needs BBH_DB_CLIENT_ID and BBH_DB_API_KEY.", pytrace=False)
    now = datetime.now().astimezone()

    async with httpx2.AsyncClient() as http:
        board = await OpenBoardsClient(
            client_id=creds.client_id.get_secret_value(),
            api_key=creds.api_key.get_secret_value(),
            http=http,
        ).departures(BOCHUM_HBF, now)

    assert board.station_name == "Bochum Hbf"
    assert board.source == OPENBOARDS_SOURCE
    assert len(board.departures) <= 5
    times = [d.expected or d.planned for d in board.departures]
    assert times == sorted(times)
    assert all(d.line for d in board.departures)
