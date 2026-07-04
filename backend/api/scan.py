"""
POST /scan and GET /scan/{scan_id} endpoints.

Task 13.2, 13.3 — Requirements: 2.1–2.10, 3.1–3.5
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request

from backend.models.schemas import ScanRequest, ScanResult
from backend.pipeline.exceptions import PartialUniverseError, SpyFetchFailedError
from backend.pipeline.scanner import Scanner

router = APIRouter(tags=["scan"])


def _get_scanner(request: Request) -> Scanner:
    return request.app.state.scanner


def _get_scan_store(request: Request):
    return request.app.state.scan_store


@router.post("/scan", response_model=ScanResult)
async def post_scan(
    scan_request: Annotated[ScanRequest, Body()] = ScanRequest(),
    scanner: Scanner = Depends(_get_scanner),
    request: Request = None,
) -> ScanResult:
    """
    Trigger a full universe scan.

    All request fields are optional with spec-defined defaults:
      top_n=20, min_score=65, max_per_sector=3, mode="live", dry_run=false

    Idempotency: if request_id was seen within the last 60 seconds,
    returns the cached result without re-running the pipeline.

    Requirements 2.1–2.10, 3.1, 3.2
    """
    scan_store = request.app.state.scan_store

    # Idempotency check (Requirement 3.1)
    if scan_request.request_id:
        cached = await scan_store.get_by_request_id(scan_request.request_id)
        if cached is not None:
            return cached

    # dry_run: validate and return empty mock result
    if scan_request.dry_run:
        from backend.pipeline.scanner import _latest_closed_trading_day
        from backend.config.settings import compute_config_hash
        config = request.app.state.config
        return ScanResult(
            scan_id=str(uuid.uuid4()),
            as_of=scan_request.as_of or _latest_closed_trading_day(),
            config_hash=compute_config_hash(config),
            market_regime="risk_on",
            spy_close=0.0,
            spy_ema21=0.0,
            universe_size_after_liquidity=0,
            candidates_passing_all_gates=0,
            candidates_returned=0,
            api_calls_used=0,
            results=[],
        )

    return await scanner.run(scan_request)


@router.get("/scan/{scan_id}", response_model=ScanResult)
async def get_scan(scan_id: str, request: Request) -> ScanResult:
    """
    Retrieve a previously persisted scan result by UUID.

    Returns HTTP 404 with SCAN_NOT_FOUND when scan_id does not exist.

    Requirements 3.3–3.5
    """
    scan_store = request.app.state.scan_store
    result = await scan_store.get(scan_id)
    if result is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="SCAN_NOT_FOUND")
    return result
