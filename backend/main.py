"""
TechnicalStockAnalyzer — FastAPI application entry point.

Run with:
    uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
"""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from backend.api.errors import (
    generic_exception_handler,
    http_exception_handler,
    missing_earnings_handler,
    partial_universe_handler,
    scanner_error_handler,
    spy_fetch_failed_handler,
    upstream_error_handler,
    validation_error_handler,
)
from backend.api.health import router as health_router
from backend.api.scan import router as scan_router
from backend.api.ticker import router as ticker_router
from backend.api.watchlists import router as watchlists_router
from backend.cache.bar_cache import BarCache
from backend.cache.db import init_db
from backend.cache.scan_store import ScanStore
from backend.config.settings import AppConfig
from backend.pipeline.exceptions import (
    MissingEarningsDataError,
    PartialUniverseError,
    ScannerError,
    SpyFetchFailedError,
    UpstreamError,
)
from backend.pipeline.scanner import Scanner
from fastapi import HTTPException

# Load config once at module level
_config = AppConfig()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Initialize databases and pipeline components on startup."""
    # Initialize both SQLite databases (idempotent)
    await init_db(_config.scan_store_path)
    await init_db(_config.bar_cache_path)

    # Instantiate shared components and store on app.state
    bar_cache = BarCache(_config.bar_cache_path)
    scan_store = ScanStore(_config.scan_store_path)
    scanner = Scanner(
        config=_config,
        bar_cache=bar_cache,
        scan_store=scan_store,
    )

    app.state.config = _config
    app.state.bar_cache = bar_cache
    app.state.scan_store = scan_store
    app.state.scanner = scanner

    yield
    # Shutdown cleanup (nothing needed for SQLite)


app = FastAPI(
    title="TechnicalStockAnalyzer",
    version="1.0.0",
    description=(
        "Scans US equities using a multi-stage technical analysis pipeline "
        "and returns a ranked list of the most bullish candidates."
    ),
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
app.include_router(health_router)
app.include_router(scan_router)
app.include_router(ticker_router)
app.include_router(watchlists_router)

# ---------------------------------------------------------------------------
# Exception handlers (Task 13.5)
# ---------------------------------------------------------------------------
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(HTTPException, http_exception_handler)
app.add_exception_handler(PartialUniverseError, partial_universe_handler)
app.add_exception_handler(SpyFetchFailedError, spy_fetch_failed_handler)
app.add_exception_handler(MissingEarningsDataError, missing_earnings_handler)
app.add_exception_handler(UpstreamError, upstream_error_handler)
app.add_exception_handler(ScannerError, scanner_error_handler)
app.add_exception_handler(Exception, generic_exception_handler)
