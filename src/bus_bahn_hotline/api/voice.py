"""Voice session endpoints: list demo tenants and issue LiveKit participant tokens.

The browser only names a tenant slug from the allowlist. The tenant ID is resolved here and sent
to the agent as job metadata inside the signed token, so neither the browser nor the LLM can
choose or change it afterwards.
"""

import json
import uuid
from datetime import timedelta
from typing import Annotated

import livekit.api as livekit_api
from fastapi import APIRouter, HTTPException, status
from livekit.protocol.agent_dispatch import RoomAgentDispatch
from livekit.protocol.room import RoomConfiguration
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from bus_bahn_hotline.api.dependencies import SettingsDep
from bus_bahn_hotline.config import Settings
from bus_bahn_hotline.tenancy.demo_tenants import DEMO_TENANTS, DemoTenant, get_demo_tenant

router = APIRouter(prefix="/api/voice", tags=["voice"])


class TenantOut(BaseModel):
    slug: str
    display_name: str


class SessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant: Annotated[str, Field(min_length=1, max_length=64)]


class SessionResponse(BaseModel):
    server_url: str
    participant_token: str
    room_name: str
    tenant: TenantOut


def _tenant_out(tenant: DemoTenant) -> TenantOut:
    return TenantOut(slug=tenant.slug, display_name=tenant.display_name)


def _participant_token(
    settings: Settings,
    *,
    api_key: SecretStr,
    api_secret: SecretStr,
    tenant: DemoTenant,
    room_name: str,
) -> str:
    return (
        livekit_api.AccessToken(api_key.get_secret_value(), api_secret.get_secret_value())
        .with_identity(f"web-{uuid.uuid4().hex}")
        .with_name("Fahrgast")
        .with_ttl(timedelta(seconds=settings.voice_token_ttl_seconds))
        .with_grants(
            # Join this one room only; publish audio from the microphone, nothing else.
            livekit_api.VideoGrants(
                room_join=True, room=room_name, can_publish_sources=["microphone"]
            )
        )
        .with_room_config(
            RoomConfiguration(
                agents=[
                    RoomAgentDispatch(
                        agent_name=settings.voice_agent_name,
                        metadata=json.dumps({"tenant_id": str(tenant.tenant_id)}),
                    )
                ]
            )
        )
        .to_jwt()
    )


@router.get("/tenants")
async def list_tenants() -> list[TenantOut]:
    return [_tenant_out(tenant) for tenant in DEMO_TENANTS]


@router.post(
    "/session",
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "unknown_tenant"},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "voice_not_configured"},
    },
)
async def create_session(body: SessionRequest, settings: SettingsDep) -> SessionResponse:
    """Create a fresh room and a token that dispatches the hotline agent into it."""
    url, key, secret = settings.livekit_url, settings.livekit_api_key, settings.livekit_api_secret
    if url is None or key is None or secret is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="voice_not_configured")
    tenant = get_demo_tenant(body.tenant)
    if tenant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="unknown_tenant")
    # A unique room per session: token dispatch only applies when the room is first created.
    room_name = f"bbh-{uuid.uuid4().hex}"
    token = _participant_token(
        settings, api_key=key, api_secret=secret, tenant=tenant, room_name=room_name
    )
    return SessionResponse(
        server_url=url,
        participant_token=token,
        room_name=room_name,
        tenant=_tenant_out(tenant),
    )
