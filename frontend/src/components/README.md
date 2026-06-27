# Components

This directory contains the React components for the Technical Stock Analyzer frontend.

## Planned Components

### ScanForm
Input form for triggering a scan. Fields:
- `as_of` — date picker (defaults to latest closed trading day)
- `top_n` — number input (default: 20)
- `min_score` — number input (default: 65)
- `max_per_sector` — number input (default: 3)
- `exclude` — textarea for comma-separated ticker symbols to exclude

Submits a `POST /scan` request. Shows a `Spinner` overlay while the scan is in-flight.

### ResultsTable
CloudScape `Table` displaying scan results. Columns:
- `symbol` — clickable to expand `TickerDrillDown`
- `signal` — colored `Badge` (green=BUY, blue=WATCH, red=AVOID)
- `final_score`
- `pattern` — name + confidence
- `entry_zone` — lower/upper bounds
- `stop`
- `risk_pct`
- `target_1`
- `target_2`
- `thesis`

### TickerDrillDown
Inline expandable panel shown when a symbol row is clicked. Calls `GET /ticker/{symbol}?as_of={as_of}`.
Sections (each an `ExpandableSection`):
- **Hard Filters** — `StatusIndicator` per H1–H5
- **Stage 2 Classification** — `StatusIndicator` per condition a–e
- **Score Components** — `ProgressBar` per subscore (volume, structure, pattern, RS, composite)
- **Strategy Confluence** — `StatusIndicator` per strategy + Minervini pass count
- **Extension Flags** — `KeyValuePairs` for severity, chasing, penalty

### ScanMetadata
Summary panel shown after a scan completes. Uses CloudScape `KeyValuePairs`:
- `as_of`
- Market regime — colored `Badge` (green=risk_on, orange=risk_off)
- `universe_size`
- `candidates_returned`
- `api_calls_used`
