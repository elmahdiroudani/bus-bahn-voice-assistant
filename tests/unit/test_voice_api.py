"""Token endpoint: the tenant is bound server-side and travels only as dispatch metadata."""

import json
import socket
from collections.abc import Iterator

import livekit.api as api
import pytest
from fastapi.testclient import TestClient

from bus_bahn_hotline.api.app import create_app
from bus_bahn_hotline.config import Settings
from bus_bahn_hotline.tenancy.demo_tenants import get_demo_tenant

API_KEY = "APIsyntheticKey"
API_SECRET = "synthetic-secret-that-is-long-enough-for-hs256-signing"
LIVEKIT_URL = "wss://synthetic-project.livekit.cloud"


def _unused_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


def make_settings(*, voice: bool = True) -> Settings:
    values: dict[str, object] = {
        "app_env": "test",
        "database_url": f"postgresql+asyncpg://bbh_app:pw@127.0.0.1:{_unused_port()}/bbh",
    }
    if voice:
        values |= {
            "livekit_url": LIVEKIT_URL,
            "livekit_api_key": API_KEY,
            "livekit_api_secret": API_SECRET,
        }
    return Settings(_env_file=None, **values)  # pyright: ignore[reportCallIssue]


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app(make_settings())) as test_client:
        yield test_client


def verify(token: str) -> api.access_token.Claims:
    return api.TokenVerifier(API_KEY, API_SECRET).verify(token)


def test_tenants_endpoint_lists_demo_tenants(client: TestClient) -> None:
    response = client.get("/api/voice/tenants")

    assert response.status_code == 200
    assert [t["slug"] for t in response.json()] == ["bogestra", "dsw21", "ruhrbahn"]
    assert all(set(t) == {"slug", "display_name"} for t in response.json())


def test_session_returns_connection_details(client: TestClient) -> None:
    response = client.post("/api/voice/session", json={"tenant": "dsw21"})

    assert response.status_code == 200
    body = response.json()
    assert body["server_url"] == LIVEKIT_URL
    assert body["tenant"] == {"slug": "dsw21", "display_name": "DSW21 (Demo)"}
    assert body["room_name"].startswith("bbh-")


def test_token_grants_join_to_returned_room_only(client: TestClient) -> None:
    body = client.post("/api/voice/session", json={"tenant": "dsw21"}).json()

    claims = verify(body["participant_token"])

    assert claims.video is not None
    assert claims.video.room_join is True
    assert claims.video.room == body["room_name"]
    assert not claims.video.room_admin
    assert not claims.video.room_create


def test_token_may_publish_microphone_only(client: TestClient) -> None:
    body = client.post("/api/voice/session", json={"tenant": "dsw21"}).json()

    claims = verify(body["participant_token"])

    assert claims.video is not None
    assert claims.video.can_publish_sources == ["microphone"]


def test_token_dispatches_agent_with_tenant_metadata(client: TestClient) -> None:
    body = client.post("/api/voice/session", json={"tenant": "ruhrbahn"}).json()

    claims = verify(body["participant_token"])

    assert claims.room_config is not None
    [dispatch] = claims.room_config.agents
    assert dispatch.agent_name == "bbh-hotline"
    tenant = get_demo_tenant("ruhrbahn")
    assert tenant is not None
    assert json.loads(dispatch.metadata) == {"tenant_id": str(tenant.tenant_id)}


def test_each_session_gets_fresh_room_and_identity(client: TestClient) -> None:
    first = client.post("/api/voice/session", json={"tenant": "dsw21"}).json()
    second = client.post("/api/voice/session", json={"tenant": "dsw21"}).json()

    assert first["room_name"] != second["room_name"]
    assert (
        verify(first["participant_token"]).identity != verify(second["participant_token"]).identity
    )


def test_unknown_tenant_is_rejected(client: TestClient) -> None:
    response = client.post("/api/voice/session", json={"tenant": "vrr"})

    assert response.status_code == 404
    assert response.json() == {"detail": "unknown_tenant"}


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"tenant": ""},
        {"tenant": "dsw21", "tenant_id": "00000000-0000-0000-0000-000000000000"},
        {"tenant": "dsw21", "metadata": "{}"},
    ],
)
def test_malformed_or_injecting_body_is_rejected(client: TestClient, body: dict[str, str]) -> None:
    assert client.post("/api/voice/session", json=body).status_code == 422


def test_session_503_when_voice_not_configured() -> None:
    with TestClient(create_app(make_settings(voice=False))) as client:
        response = client.post("/api/voice/session", json={"tenant": "dsw21"})

    assert response.status_code == 503
    assert response.json() == {"detail": "voice_not_configured"}


def test_secret_never_returned(client: TestClient) -> None:
    response = client.post("/api/voice/session", json={"tenant": "dsw21"})

    assert API_SECRET not in response.text


def test_index_page_served_with_disclaimer(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Keine offizielle" in response.text
