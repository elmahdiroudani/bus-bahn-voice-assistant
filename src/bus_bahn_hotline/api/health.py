"""Liveness and readiness probes."""

from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel

from bus_bahn_hotline.api.dependencies import EngineDep, SettingsDep
from bus_bahn_hotline.db.engine import check_database

router = APIRouter(prefix="/health", tags=["health"])


class LivenessResponse(BaseModel):
    status: Literal["ok"]


class ReadinessChecks(BaseModel):
    database: Literal["ok", "unavailable"]


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: ReadinessChecks


@router.get("/live")
async def live() -> LivenessResponse:
    """The process is running and serving requests. Does not touch dependencies."""
    return LivenessResponse(status="ok")


@router.get(
    "/ready",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
async def ready(engine: EngineDep, settings: SettingsDep, response: Response) -> ReadinessResponse:
    """The process can serve traffic: the database answers within the configured timeout."""
    if await check_database(engine, settings.db_ready_timeout_seconds):
        return ReadinessResponse(status="ready", checks=ReadinessChecks(database="ok"))
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(status="not_ready", checks=ReadinessChecks(database="unavailable"))
