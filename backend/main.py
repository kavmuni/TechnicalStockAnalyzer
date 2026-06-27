"""
TechnicalStockAnalyzer — FastAPI application entry point.

Run with:
    uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
"""

from fastapi import FastAPI

app = FastAPI(
    title="TechnicalStockAnalyzer",
    version="1.0.0",
    description=(
        "Scans US equities using a multi-stage technical analysis pipeline "
        "and returns a ranked list of the most bullish candidates."
    ),
)

# ---------------------------------------------------------------------------
# Router registration (wired in later tasks)
# ---------------------------------------------------------------------------
# from backend.api.health import router as health_router
# from backend.api.scan import router as scan_router
# from backend.api.ticker import router as ticker_router
#
# app.include_router(health_router)
# app.include_router(scan_router)
# app.include_router(ticker_router)
# ---------------------------------------------------------------------------
