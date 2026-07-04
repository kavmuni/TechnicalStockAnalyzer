"""
FastAPI exception handlers — maps pipeline exceptions to HTTP responses.

Every non-2xx response uses the ErrorResponse envelope:
  { error_code, message, request_id, partial_results_available, details }

Task 13.5 — Requirements: 1.2, 1.4, 1.5
"""

from __future__ import annotations

import uuid

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.models.schemas import ErrorResponse
from backend.pipeline.exceptions import (
    InvalidStopGeometryError,
    MissingEarningsDataError,
    PartialUniverseError,
    RiskTooWideError,
    ScannerError,
    SpyFetchFailedError,
    SymbolNotFoundError,
    UpstreamError,
)


def _req_id(request: Request) -> str:
    """Extract request_id from body if available, else generate one."""
    return str(uuid.uuid4())


def _error_json(
    error_code: str,
    message: str,
    request_id: str,
    status_code: int,
    partial_results_available: bool = False,
    details: dict | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        error_code=error_code,
        message=message,
        request_id=request_id,
        partial_results_available=partial_results_available,
        details=details or {},
    )
    return JSONResponse(status_code=status_code, content=body.model_dump())


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """422 — Pydantic request body validation failure."""
    return _error_json(
        error_code="VALIDATION_ERROR",
        message="Request body failed validation",
        request_id=_req_id(request),
        status_code=422,
        details={"errors": exc.errors()},
    )


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Map HTTPException detail strings to structured error responses."""
    detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
    code_map = {
        "SCAN_NOT_FOUND": ("SCAN_NOT_FOUND", "No scan found with the provided scan_id", 404),
        "SYMBOL_NOT_FOUND": ("SYMBOL_NOT_FOUND", "Symbol not found in Yahoo Finance", 404),
        "INVALID_AS_OF": ("INVALID_AS_OF", "as_of is in the future or not a trading day", 400),
    }
    if detail in code_map:
        error_code, message, status = code_map[detail]
    else:
        error_code, message, status = "HTTP_ERROR", detail, exc.status_code

    return _error_json(
        error_code=error_code,
        message=message,
        request_id=_req_id(request),
        status_code=status,
    )


async def partial_universe_handler(request: Request, exc: PartialUniverseError) -> JSONResponse:
    """502 — More than 20% of universe tickers failed."""
    return _error_json(
        error_code="PARTIAL_UNIVERSE_FAILURE",
        message="More than 20% of universe tickers failed to fetch",
        request_id=_req_id(request),
        status_code=502,
        partial_results_available=True,
        details={
            "failed_count": exc.failed_count,
            "universe_size": exc.universe_size,
        },
    )


async def spy_fetch_failed_handler(request: Request, exc: SpyFetchFailedError) -> JSONResponse:
    """502 — SPY bars could not be fetched."""
    return _error_json(
        error_code="SPY_FETCH_FAILED",
        message=str(exc),
        request_id=_req_id(request),
        status_code=502,
    )


async def missing_earnings_handler(request: Request, exc: MissingEarningsDataError) -> JSONResponse:
    """502 — Both H5 earnings data sources unavailable."""
    return _error_json(
        error_code="MISSING_EARNINGS_DATA",
        message=str(exc),
        request_id=_req_id(request),
        status_code=502,
    )


async def upstream_error_handler(request: Request, exc: UpstreamError) -> JSONResponse:
    """502 — Massive API upstream error after all retries."""
    return _error_json(
        error_code=exc.error_code,
        message=str(exc),
        request_id=_req_id(request),
        status_code=502,
    )


async def scanner_error_handler(request: Request, exc: ScannerError) -> JSONResponse:
    """500 — Unhandled scanner pipeline error."""
    return _error_json(
        error_code="INTERNAL_ERROR",
        message=str(exc),
        request_id=_req_id(request),
        status_code=500,
    )


async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """500 — Unhandled exception."""
    return _error_json(
        error_code="INTERNAL_ERROR",
        message="An unexpected internal error occurred",
        request_id=_req_id(request),
        status_code=500,
        details={"type": type(exc).__name__},
    )
