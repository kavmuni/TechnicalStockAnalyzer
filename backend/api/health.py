"""
GET /health endpoint.

Returns the latest closed trading day derived from wall-clock time.
This is the only place in the system that uses wall-clock time.

Task 13.1 — Requirement 1.1
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from backend.pipeline.scanner import _latest_closed_trading_day

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str
    as_of: str


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """
    Service health check.

    Returns HTTP 200 with status "ok" and the latest closed trading day
    in YYYY-MM-DD format.
    """
    as_of = _latest_closed_trading_day()
    return HealthResponse(status="ok", as_of=as_of.isoformat())
