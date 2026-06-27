# Tech Stack

## Build System & Runtime

- **Language**: Python 3.11+
- **IDE**: PyCharm
- **Environment**: Virtual environment (venv/) supported per .gitignore

## Backend Stack

- **Web Framework**: FastAPI 0.111.*
- **ASGI Server**: Uvicorn 0.29.*
- **Data Validation**: Pydantic v2 (2.7.*) + pydantic-settings 2.2.*
- **HTTP Client**: httpx 0.27.* (async)
- **Database**: SQLite via aiosqlite 0.20.*
- **Numerical Computing**: pandas 2.*, numpy 1.26.*
- **Data Source**: Massive REST API (https://api.massive.com) — auth via `POLYGON_TOKEN` env var

## Frontend Stack

- **Framework**: React 18
- **Build Tool**: Vite 5.*
- **UI Library**: @cloudscape-design/components 3.* (AWS CloudScape — light theme)
- **Language**: TypeScript 5.*

## Testing

- **Test Runner**: pytest 8.* with pytest-asyncio 0.23.*
- **Property-Based Testing**: Hypothesis 6.*
- **Frontend Testing**: Vitest (configured in package.json)

## Code Quality

- **Linter**: ruff >= 0.4.0
- **Formatter**: black >= 24.0.0
- **Type Checker**: mypy 1.*

## Common Commands

| Command | Description |
|---------|-------------|
| `uvicorn backend.main:app --reload --port 8000` | Start backend dev server |
| `cd frontend && npm run dev` | Start frontend dev server (port 3000) |
| `pip install -e ".[dev]"` | Install all backend dependencies |
| `cd frontend && npm install` | Install frontend dependencies |
| `python -m pytest` | Run all backend tests |
| `python -m pytest tests/property/` | Run property-based tests only |
| `cd frontend && npm test` | Run frontend tests |

## Project Stats

- **Total Python Files**: 13
- **Total Lines of Code**: 634
