"""
GET /watchlists — returns predefined ticker lists grouped by market cap and region.
GET /config/defaults — returns the current default ScoringConfig values.
"""
from __future__ import annotations
from fastapi import APIRouter, Request
from backend.config.settings import AppConfig

router = APIRouter(tags=["config"])

# ---------------------------------------------------------------------------
# Predefined watchlists
# ---------------------------------------------------------------------------

WATCHLISTS: dict[str, dict[str, list[str]]] = {
    "IN": {
        "large_cap": [
            "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ICICIBANK.NS",
            "HINDUNILVR.NS", "ITC.NS", "SBIN.NS", "BHARTIARTL.NS", "KOTAKBANK.NS",
            "LT.NS", "AXISBANK.NS", "ASIANPAINT.NS", "MARUTI.NS", "SUNPHARMA.NS",
            "TITAN.NS", "ULTRACEMCO.NS", "WIPRO.NS", "NESTLEIND.NS", "TECHM.NS",
        ],
        "mid_cap": [
            "PERSISTENT.NS", "COFORGE.NS", "MPHASIS.NS", "LTTS.NS", "KPITTECH.NS",
            "TRENT.NS", "ABFRL.NS", "VOLTAS.NS", "CUMMINSIND.NS", "BHARATFORG.NS",
            "CROMPTON.NS", "APLAPOLLO.NS", "AAVAS.NS", "HDFCAMC.NS", "ANGELONE.NS",
            "SUNDRMFAST.NS", "NAUKRI.NS", "INDIAMART.NS", "ZOMATO.NS", "PAYTM.NS",
        ],
        "small_cap": [
            "HAPPSTMNDS.NS", "LATENTVIEW.NS", "ROUTE.NS", "CLEAN.NS", "DELHIVERY.NS",
            "CAMPUS.NS", "KAYNES.NS", "SYRMA.NS", "IDEAFORGE.NS", "EFCOMINDIA.NS",
            "PPLPHARMA.NS", "DODLA.NS", "ASALCBR.NS", "RADICO.NS", "MAPMYINDIA.NS",
        ],
    },
    "US": {
        "large_cap": [
            "AAPL", "MSFT", "NVDA", "GOOGL", "AMZN",
            "META", "TSLA", "BRK-B", "JPM", "V",
            "UNH", "XOM", "JNJ", "WMT", "MA",
            "PG", "HD", "CVX", "MRK", "ABBV",
        ],
        "mid_cap": [
            "DECK", "CELH", "AXON", "ENPH", "CROX",
            "DXCM", "PODD", "SAIA", "FICO", "FCNCA",
            "LULU", "WINGSTOP", "MOD", "TREX", "BWXT",
        ],
        "small_cap": [
            "SMPL", "IIPR", "PRCT", "KRTX", "INVA",
            "HIMS", "RELY", "ACLS", "AMBA", "IRTC",
        ],
    },
}


@router.get("/watchlists")
async def get_watchlists() -> dict:
    """Return all predefined ticker watchlists grouped by region and market cap."""
    return {
        "regions": {
            "IN": {
                "label": "India (NSE)",
                "caps": {
                    "large_cap": {"label": "Large Cap (Nifty 50 / Blue Chip)", "tickers": WATCHLISTS["IN"]["large_cap"]},
                    "mid_cap":   {"label": "Mid Cap",  "tickers": WATCHLISTS["IN"]["mid_cap"]},
                    "small_cap": {"label": "Small Cap", "tickers": WATCHLISTS["IN"]["small_cap"]},
                },
            },
            "US": {
                "label": "United States (NYSE/Nasdaq)",
                "caps": {
                    "large_cap": {"label": "Large Cap (S&P 500)", "tickers": WATCHLISTS["US"]["large_cap"]},
                    "mid_cap":   {"label": "Mid Cap",  "tickers": WATCHLISTS["US"]["mid_cap"]},
                    "small_cap": {"label": "Small Cap", "tickers": WATCHLISTS["US"]["small_cap"]},
                },
            },
        }
    }


@router.get("/config/defaults")
async def get_config_defaults(request: Request) -> dict:
    """Return the current default ScoringConfig values for the Rules screen."""
    config: AppConfig = request.app.state.config
    return config.scoring.model_dump()
