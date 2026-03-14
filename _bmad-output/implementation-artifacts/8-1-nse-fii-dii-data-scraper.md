# Story 8.1: NSE FII/DII Data Scraper

Status: done

## Story

As a data collector,
I want FII/DII net buy/sell data scraped from NSE daily,
so that I can track institutional flow trends for confidence scoring.

## Acceptance Criteria

1. **Given** NSE publishes FII/DII data on their website, **When** the scraper runs daily after market close, **Then** it fetches FII and DII net cash segment data (buy - sell in Crores) and stores it in `fii_dii_data` table with columns: `data_date`, `fii_buy_cr`, `fii_sell_cr`, `fii_net_cr`, `dii_buy_cr`, `dii_sell_cr`, `dii_net_cr`, `data_source`, `fetched_at`.

2. **Given** the scraper is configured via `system_config`, **When** config params are loaded, **Then** `fii_scraper_enabled` (bool), `fii_scraper_time` (string HH:MM), `fii_scraper_timeout_seconds` (int), `fii_scraper_retry_attempts` (int) are read with frozen-dataclass defaults fallback.

3. **Given** a network or parsing error occurs, **When** the scraper fails, **Then** it retries up to `fii_scraper_retry_attempts` times with exponential backoff (2s, 4s, 8s) using tenacity, logs each attempt at INFO, and logs final failure at ERROR with full traceback.

4. **Given** NSE blocks or changes their API, **When** the primary endpoint fails after all retries, **Then** the scraper logs a WARNING and returns a `FIIDIIResult` with `success=False` and `error_reason` populated. No partial/corrupt data is stored.

5. **Given** data for a date already exists in `fii_dii_data`, **When** the scraper runs again for the same date, **Then** the existing row is updated (upsert via `ON CONFLICT(data_date) DO UPDATE`), not duplicated.

6. **Given** the scraper succeeds, **When** results are stored, **Then** a Telegram/Discord alert is sent with format: `"Institutional Flow - {date}\nFII: {sign}{fii_net_cr} Cr | DII: {sign}{dii_net_cr} Cr"`.

7. **Given** scraper fetch fails completely, **When** 3+ consecutive days have no data, **Then** a WARNING alert is sent: `"FII/DII data unavailable for {N} consecutive days. Manual entry may be needed."`.

## Tasks / Subtasks

- [x] Task 1: Create `FIIDIIScraperConfig` frozen dataclass + `FIIDIIResult` frozen dataclass (AC: #2)
  - [x] 1.1 `FIIDIIScraperConfig` with fields: `enabled`, `fetch_time`, `timeout_seconds`, `retry_attempts`, `data_source_url`
  - [x] 1.2 `_FII_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x] 1.3 `defaults()` classmethod, `from_database(session)` classmethod with per-param try/except
  - [x] 1.4 `FIIDIIResult` with fields: `data_date`, `fii_buy_cr`, `fii_sell_cr`, `fii_net_cr`, `dii_buy_cr`, `dii_sell_cr`, `dii_net_cr`, `success`, `error_reason`, `data_source`
- [x] Task 2: Create `FIIDIIScraper` engine class in `backend/services/fii_dii_scraper.py` (AC: #1, #3, #4)
  - [x] 2.1 `__init__(self, config: FIIDIIScraperConfig)` storing config
  - [x] 2.2 `async fetch_fii_dii(self, target_date: date) -> FIIDIIResult` — core method
  - [x] 2.3 NSE session management: first GET to `nseindia.com` to obtain cookies, then GET to API endpoint
  - [x] 2.4 Parse JSON response → extract FII/DII buy/sell/net values in Crores
  - [x] 2.5 Retry with tenacity: `stop_after_attempt(config.retry_attempts)`, `wait_exponential(multiplier=2, min=2, max=30)`
  - [x] 2.6 Return `FIIDIIResult(success=True, ...)` on success, `FIIDIIResult(success=False, error_reason=...)` on failure
- [x] Task 3: Create `FIIDIIData` ORM model in `backend/models/fii_dii_data.py` (AC: #1, #5)
  - [x] 3.1 Table `fii_dii_data` with columns matching AC #1
  - [x] 3.2 `UNIQUE(data_date)` constraint
  - [x] 3.3 `save_fii_dii_result(session, result: FIIDIIResult)` function with upsert logic
- [x] Task 4: Create database schema + migration + seed (AC: #2, #5)
  - [x] 4.1 `database/schemas/fii_dii_data.sql` — CREATE TABLE
  - [x] 4.2 `database/schemas/migrations/009_create_fii_dii_data.sql` — idempotent CREATE TABLE IF NOT EXISTS
  - [x] 4.3 `database/seeds/fii_dii_config.sql` — 5 config params with `ON CONFLICT DO NOTHING`
- [x] Task 5: Create `format_fii_dii_alert()` function (AC: #6, #7)
  - [x] 5.1 Success alert with FII/DII net values and +/- sign
  - [x] 5.2 Consecutive-failure warning alert
- [x] Task 6: Create comprehensive tests in `tests/test_fii_dii_scraper.py` (all ACs)
  - [x] 6.1 Config tests: defaults, from_database, partial DB values, frozen immutability
  - [x] 6.2 Scraper tests: successful fetch (mocked HTTP), parse response, retry on failure, final failure result
  - [x] 6.3 ORM tests: save new result, upsert existing, constraint validation
  - [x] 6.4 Alert format tests: positive/negative values, consecutive failure warning, singular/plural grammar

## Dev Notes

### Critical Architecture Constraints

- **Service file**: `backend/services/fii_dii_scraper.py` (NOT in `backend/core/`)
- **Model file**: `backend/models/fii_dii_data.py`
- **Pure engine pattern**: `FIIDIIScraper.fetch_fii_dii()` does NOT interact with DB or send alerts — it returns `FIIDIIResult`. The caller (scheduler/orchestrator) handles persistence and alerting.
- **Frozen dataclasses**: ALL config and result types MUST use `@dataclass(frozen=True)`
- **Tuple defaults**: Use `tuple[tuple[str, ...], ...]` for any sequence config fields (consistency with RS, Liquidity, ATR, MarketCap engines)

### NSE API Scraping Pattern

The NSE website requires a two-step session approach:

1. **Step 1 — Obtain session cookies**: `GET https://www.nseindia.com/` with browser-like headers to get `nsit` and `nseappid` cookies
2. **Step 2 — Fetch API data**: `GET https://www.nseindia.com/api/fiidiiTradeReact` with the obtained cookies

**Required HTTP headers** (NSE blocks requests without these):
```python
_NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Referer": "https://www.nseindia.com/reports/fii-dii",
}
```

**Use `aiohttp`** (already in requirements.txt as `aiohttp==3.9.1`). Do NOT add new HTTP libraries.

**Expected JSON response shape** (from `fiidiiTradeReact`):
```json
[
  {
    "category": "FII/FPI *",
    "date": "11-Mar-2026",
    "buyValue": "12345.67",
    "sellValue": "11234.56",
    "netValue": "1111.11"
  },
  {
    "category": "DII *",
    "date": "11-Mar-2026",
    "buyValue": "9876.54",
    "sellValue": "10234.56",
    "netValue": "-358.02"
  }
]
```

Parse `category` containing "FII" or "DII" (case-insensitive contains check), extract `buyValue`, `sellValue`, `netValue` as `Decimal`.

### Fallback Libraries (DO NOT USE in this story)

The PRD mentions `nsefin` and `nselib` packages as fallback options. These are third-party wrappers around the same NSE API. **Do NOT add them as dependencies in this story.** The raw `aiohttp` approach is preferred for control and auditability. Fallback can be added in a future story if the primary approach proves unreliable.

### Config Loading Pattern (Follow Exactly)

```python
_FII_DB_PARAM_MAP: dict[str, str] = {
    "fii_scraper_enabled": "enabled",
    "fii_scraper_time": "fetch_time",
    "fii_scraper_timeout_seconds": "timeout_seconds",
    "fii_scraper_retry_attempts": "retry_attempts",
    "fii_scraper_data_source_url": "data_source_url",
}
```

Module-level defaults:
```python
_DEFAULT_ENABLED = True
_DEFAULT_FETCH_TIME = "19:00"
_DEFAULT_TIMEOUT_SECONDS = 30
_DEFAULT_RETRY_ATTEMPTS = 3
_DEFAULT_DATA_SOURCE_URL = "https://www.nseindia.com/api/fiidiiTradeReact"
```

### Database Table Schema

```sql
CREATE TABLE IF NOT EXISTS fii_dii_data (
    id SERIAL PRIMARY KEY,
    data_date DATE NOT NULL,
    fii_buy_cr NUMERIC(14, 2),
    fii_sell_cr NUMERIC(14, 2),
    fii_net_cr NUMERIC(14, 2),
    dii_buy_cr NUMERIC(14, 2),
    dii_sell_cr NUMERIC(14, 2),
    dii_net_cr NUMERIC(14, 2),
    data_source VARCHAR(100) DEFAULT 'nse_api',
    fetched_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(data_date)
);

CREATE INDEX IF NOT EXISTS idx_fii_dii_data_date ON fii_dii_data(data_date);
```

### Seed File Config Params

Category: `fii_dii` (NOT `stock_selection` — this is a separate data collection feature)

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('fii_scraper_enabled', 'true', 'bool', 'fii_dii', NULL, NULL, 'true', 'Enable automated FII/DII data scraping from NSE', TRUE),
    ('fii_scraper_time', '19:00', 'string', 'fii_dii', NULL, NULL, '19:00', 'Daily scrape time in HH:MM IST (after NSE publishes)', TRUE),
    ('fii_scraper_timeout_seconds', '30', 'int', 'fii_dii', 10, 120, '30', 'HTTP request timeout in seconds for NSE API', TRUE),
    ('fii_scraper_retry_attempts', '3', 'int', 'fii_dii', 1, 10, '3', 'Max retry attempts on fetch failure', TRUE),
    ('fii_scraper_data_source_url', 'https://www.nseindia.com/api/fiidiiTradeReact', 'string', 'fii_dii', NULL, NULL, 'https://www.nseindia.com/api/fiidiiTradeReact', 'NSE API endpoint for FII/DII data', FALSE)
ON CONFLICT (parameter_name) DO NOTHING;
```

Note: `fii_scraper_data_source_url` has `is_editable = FALSE` — URL should not be casually changed via dashboard.

### ORM Model Pattern (Follow `backend/models/watchlist.py`)

```python
from sqlalchemy import Date, DateTime, Integer, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column
from backend.models.base import Base

class FIIDIIData(Base):
    __tablename__ = "fii_dii_data"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    data_date: Mapped[date] = mapped_column(Date, nullable=False, unique=True, index=True)
    fii_buy_cr = mapped_column(Numeric(14, 2), nullable=True)
    fii_sell_cr = mapped_column(Numeric(14, 2), nullable=True)
    fii_net_cr = mapped_column(Numeric(14, 2), nullable=True)
    dii_buy_cr = mapped_column(Numeric(14, 2), nullable=True)
    dii_sell_cr = mapped_column(Numeric(14, 2), nullable=True)
    dii_net_cr = mapped_column(Numeric(14, 2), nullable=True)
    data_source: Mapped[str] = mapped_column(String(100), default="nse_api")
    fetched_at = mapped_column(DateTime(timezone=True), server_default=func.now())
```

### Upsert Pattern for `save_fii_dii_result()`

Use PostgreSQL `ON CONFLICT ... DO UPDATE` via SQLAlchemy:
```python
from sqlalchemy.dialects.postgresql import insert as pg_insert

stmt = pg_insert(FIIDIIData).values(
    data_date=result.data_date,
    fii_buy_cr=result.fii_buy_cr,
    # ... all fields
).on_conflict_do_update(
    index_elements=["data_date"],
    set_={
        "fii_buy_cr": result.fii_buy_cr,
        # ... all fields except data_date
        "fetched_at": func.now(),
    },
)
await session.execute(stmt)
```

### Retry Pattern (Follow `backend/services/zerodha_client.py`)

```python
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log,
)

@retry(
    retry=retry_if_exception_type((aiohttp.ClientError, asyncio.TimeoutError)),
    stop=stop_after_attempt(3),  # Use config.retry_attempts
    wait=wait_exponential(multiplier=2, min=2, max=30),
    before_sleep=before_sleep_log(logger, logging.INFO),
)
async def _fetch_with_retry(self, session: aiohttp.ClientSession) -> dict:
    ...
```

Note: `stop_after_attempt` cannot be set dynamically in the decorator. Wrap the retry logic manually if `config.retry_attempts` needs to be dynamic, or use a factory function.

### Alert Format

```
Success:
"\U0001f4b0 Institutional Flow \u2014 {date_str}\n\nFII: +1234.56 Cr\nDII: -567.89 Cr\nNet: +666.67 Cr"

Consecutive failure (3+ days):
"\u26a0\ufe0f FII/DII data unavailable for {N} consecutive days.\nManual entry may be needed via Dashboard."
```

### Testing Pattern

- **Mock aiohttp responses** using `aioresponses` library (check if in requirements, else use `unittest.mock` to patch `aiohttp.ClientSession`)
- **Frozen dataclass tests**: Verify `FIIDIIScraperConfig` and `FIIDIIResult` are immutable
- **Config loading**: Test `defaults()`, `from_database()` with full params, partial params, invalid JSON
- **Scraper**: Mock successful JSON response, mock HTTP errors (403, 500, timeout), verify retry count, verify final failure result
- **ORM upsert**: Test insert new row, update existing row for same date
- **Alert format**: Test positive/negative values, sign display, consecutive failure message

**Test baseline**: 1868 tests passing, 2 skipped. All new tests must be additive.

### Project Structure Notes

- `backend/services/fii_dii_scraper.py` — NEW file. Contains `FIIDIIScraperConfig`, `FIIDIIResult`, `FIIDIIScraper`, `format_fii_dii_alert()`
- `backend/models/fii_dii_data.py` — NEW file. Contains `FIIDIIData` ORM model + `save_fii_dii_result()` function
- `database/schemas/fii_dii_data.sql` — NEW file. CREATE TABLE DDL
- `database/schemas/migrations/009_create_fii_dii_data.sql` — NEW file. Idempotent migration
- `database/seeds/fii_dii_config.sql` — NEW file. 5 config params
- `tests/test_fii_dii_scraper.py` — NEW file. Comprehensive test suite

No existing files should be modified (this is a self-contained new feature).

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 8 — Story 8.1]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-5.1]
- [Source: _bmad-output/planning-artifacts/architecture.md#Phase 5 FII/DII]
- [Source: _bmad-output/planning-artifacts/architecture.md#APScheduler Patterns]
- [Source: backend/services/zerodha_client.py — tenacity retry pattern]
- [Source: backend/models/watchlist.py — ORM model pattern]
- [Source: backend/models/stock_selection.py — batch save pattern]
- [Source: backend/core/stock_selector.py — frozen dataclass + config loading pattern]
- [Source: database/seeds/risk_config.sql — seed file format with is_editable]
- [Source: database/schemas/migrations/001-008 — idempotent migration pattern]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
- Fixed aiohttp mock pattern: `session.get()` returns sync context manager, not async coroutine — tests needed `MagicMock(side_effect=[...])` with `_make_async_cm()` helper instead of `AsyncMock(side_effect=[...])`
- Fixed RetryError message propagation: extracted `last_attempt.exception()` to include underlying error details (e.g., "403") in error_reason

### Completion Notes List
- All 6 tasks implemented and tested
- 34 new tests added, all passing
- Full regression suite: 1902 passed, 2 skipped, 0 failures (baseline was 1868)
- Pure engine pattern followed: FIIDIIScraper returns FIIDIIResult, no DB/alert side effects
- Frozen dataclasses for both Config and Result types
- `_FII_DB_PARAM_MAP` pattern with per-param try/except in `from_database()`
- Two-step NSE session approach with browser-like headers
- Dynamic tenacity retry via inner function (config.retry_attempts)
- PostgreSQL upsert via `pg_insert().on_conflict_do_update()` on `data_date`
- Failed results are NOT persisted (guard in `save_fii_dii_result`)
- Alert formatting with +/- sign and combined FII+DII net total

### Change Log
- 2026-03-12: Story 8.1 implemented — NSE FII/DII data scraper with config, engine, ORM model, SQL schema/migration/seed, alert formatting, and comprehensive tests
- 2026-03-12: Code review fixes — H1: Added ValueError guard in format_fii_dii_alert for None values; H3: Added timeout test; M1: Added before_sleep_log to retry decorator; M2: Removed dead code in test; M3: Added isinstance(data, list) guard in _parse_response; M4: Strengthened net calculation test assertion

### File List
- backend/services/fii_dii_scraper.py (NEW)
- backend/models/fii_dii_data.py (NEW)
- database/schemas/fii_dii_data.sql (NEW)
- database/schemas/migrations/009_create_fii_dii_data.sql (NEW)
- database/seeds/fii_dii_config.sql (NEW)
- tests/test_fii_dii_scraper.py (NEW)

