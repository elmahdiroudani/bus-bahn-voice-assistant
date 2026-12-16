"""LiveKit Agents worker entrypoint.

Run locally (needs LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET and the database):

    uv run python -m bus_bahn_hotline.voice.worker dev

The tenant comes only from the signed token's dispatch metadata, is checked against the demo
allowlist and against the database (non-owner role, RLS), and cannot change during the session.
Observability upload is turned off (``record=False``): no audio, transcripts, traces or logs leave
the worker for LiveKit Cloud.
"""

import logging

import httpx2
from dotenv import load_dotenv
from livekit.agents import (
    AgentServer,
    AgentSession,
    JobContext,
    TurnHandlingOptions,
    cli,
    inference,
)
from sqlalchemy.exc import SQLAlchemyError

from bus_bahn_hotline.config import Settings, get_settings
from bus_bahn_hotline.db.engine import create_engine
from bus_bahn_hotline.transit.inquiry import DepartureSource
from bus_bahn_hotline.transit.openboards import OpenBoardsClient
from bus_bahn_hotline.voice.agent import HotlineAgent
from bus_bahn_hotline.voice.job import resolve_tenant

logger = logging.getLogger(__name__)

server = AgentServer()


def build_session(settings: Settings) -> AgentSession[None]:
    """STT -> LLM -> TTS through LiveKit Inference; model IDs come from settings."""
    return AgentSession(
        stt=inference.STT(model=settings.voice_stt_model, language=settings.voice_stt_language),
        llm=inference.LLM(model=settings.voice_llm_model),
        tts=inference.TTS(
            model=settings.voice_tts_model,
            voice=settings.voice_tts_voice,
            language=settings.voice_tts_language,
        ),
        turn_handling=TurnHandlingOptions(turn_detection=inference.TurnDetector()),
    )


def build_departure_source(settings: Settings, ctx: JobContext) -> DepartureSource | None:
    """DB OpenBoards client for LOCAL TESTS only (see docs/data-sources.md), else None."""
    key, client_id = settings.db_api_key, settings.db_client_id
    if not settings.db_openboards_active or key is None or client_id is None:
        return None
    http = httpx2.AsyncClient()
    ctx.add_shutdown_callback(http.aclose)
    logger.warning("DB OpenBoards LOCAL TEST source enabled: not licensed for public use")
    return OpenBoardsClient(
        client_id=client_id.get_secret_value(),
        api_key=key.get_secret_value(),
        http=http,
        timeout_seconds=settings.db_openboards_timeout_seconds,
    )


@server.rtc_session(agent_name=get_settings().voice_agent_name)
async def hotline_session(ctx: JobContext) -> None:
    settings = get_settings()
    engine = create_engine(settings)
    try:
        tenant = await resolve_tenant(engine, ctx.job.metadata)
    except (SQLAlchemyError, OSError) as exc:
        logger.error(
            "tenant check failed: database unavailable",
            extra={"error_type": type(exc).__name__, "job": ctx.job.id},
        )
        ctx.shutdown(reason="tenant_check_failed")
        return
    finally:
        await engine.dispose()
    if tenant is None:
        logger.warning("rejecting job with invalid or unknown tenant", extra={"job": ctx.job.id})
        ctx.shutdown(reason="invalid_tenant")
        return

    logger.info("starting hotline session", extra={"tenant": tenant.slug, "job": ctx.job.id})
    session = build_session(settings)
    # start() returns RunResult with an unbound generic in the SDK's annotations.
    agent = HotlineAgent(tenant, greet=True, departure_source=build_departure_source(settings, ctx))
    await session.start(agent=agent, room=ctx.room, record=False)  # pyright: ignore[reportUnknownMemberType]


def main() -> None:
    # The LiveKit SDK reads LIVEKIT_* from the process environment; load .env (if present)
    # without overriding variables that are already set.
    load_dotenv(override=False)
    cli.run_app(server)


if __name__ == "__main__":
    main()
