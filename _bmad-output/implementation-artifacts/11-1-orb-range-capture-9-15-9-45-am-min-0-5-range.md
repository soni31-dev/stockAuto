# Story 11.1: ORB Range Capture (9:15-9:45 AM, Min 0.5% Range)

Status: done

## Story

As a trading algorithm,
I want the opening 30-minute range captured for each watchlist symbol and persisted to the database,
so that I can trade breakouts of this critical level.

## Acceptance Criteria

1. **Given** the ORB capture window has ended (9:45 AM IST), **When** `capture_and_store()` is called with candle data for watchlist symbols, **Then** it runs `ORBSetupDetector.capture_ranges()` and persists all results to the `orb_ranges` table via UPSERT (ON CONFLICT symbol, trade_date DO UPDATE).

2. **Given** a symbol's ORB range % is >= 0.5%, **When** the range is stored, **Then** `is_valid = TRUE` in the database row, and the symbol is eligible for breakout detection.

3. **Given** a symbol's ORB range % is < 0.5%, **When** the range is stored, **Then** `is_valid = FALSE` in the database row, and the symbol is excluded from ORB strategy (stored for audit, not for trading).

4. **Given** ORB ranges have been stored for today, **When** `get_valid_ranges(session, trade_date)` is called, **Then** it returns only rows where `is_valid = TRUE`, as a list of `ORBRangeData` objects.

5. **Given** ORB ranges have been stored, **When** `get_all_ranges(session, trade_date)` is called, **Then** it returns all rows (valid and invalid) for the given date, for dashboard display.

6. **Given** `capture_and_store()` is called for a date that already has ORB data, **When** new candle data is provided, **Then** existing rows are updated (UPSERT), not duplicated.

7. **Given** ORB range service config exists in `system_config`, **When** the service is initialized, **Then** it uses the existing `ORBConfig` from Story 2.6 (`category = 'orb'`). No new config params needed.

8. **Given** the `orb_ranges` table has the `account_id` column (from migration 002), **When** ranges are stored, **Then** `account_id` is set if provided, otherwise NULL (ORB ranges are shared market observations).

9. **Given** candle_groups is empty or None, **When** `capture_and_store()` is called, **Then** it returns an empty list and logs a warning — graceful skip.

10. **Given** a database error occurs during persistence, **When** `store_range()` fails, **Then** the error is logged with the symbol and date, and processing continues for remaining symbols (no partial failure blocks the batch).

11. **Given** a valid API request to `GET /api/orb-ranges?date=YYYY-MM-DD`, **When** the endpoint is called, **Then** it returns a JSON array of ORB range objects for the specified date (defaults to today if date not provided), including symbol, orb_high, orb_low, range_pct, is_valid, capture_start, capture_end.

## Tasks / Subtasks

- [x] Task 1: Create `ORBRangeService` class (AC: #1, #6, #8, #9, #10)
  - [x] 1.1 Create `backend/services/orb_range_service.py` with `ORBRangeService` class
  - [x] 1.2 `__init__(self, config: ORBConfig | None = None)` — stores config, creates internal ORBSetupDetector
  - [x] 1.3 `store_range(self, session, range_data: ORBRangeData, account_id: str | None = None) -> bool` — UPSERT single range to DB
  - [x] 1.4 `store_ranges(self, session, ranges: list[ORBRangeData], account_id: str | None = None) -> int` — Batch UPSERT, returns count stored
  - [x] 1.5 `capture_and_store(self, session, candle_groups: dict[str, list[CandleData]], trade_date: date, account_id: str | None = None) -> list[ORBRangeData]` — Full pipeline: detect → store → return
- [x] Task 2: Add retrieval methods (AC: #4, #5)
  - [x] 2.1 `get_valid_ranges(self, session, trade_date: date) -> list[ORBRangeData]` — SELECT WHERE is_valid = TRUE AND trade_date = :date
  - [x] 2.2 `get_all_ranges(self, session, trade_date: date) -> list[ORBRangeData]` — SELECT WHERE trade_date = :date
  - [x] 2.3 Convert DB rows back to `ORBRangeData` frozen dataclass (reuse from Story 2.6)
- [x] Task 3: Create dashboard API endpoint (AC: #11)
  - [x] 3.1 Add `backend/api/routes/orb_ranges.py` with `GET /api/orb-ranges` endpoint
  - [x] 3.2 Query parameter `date` (optional, defaults to today)
  - [x] 3.3 Returns JSON array with serialized ORB range data
  - [x] 3.4 Register route in `backend/main.py`
- [x] Task 4: Create comprehensive tests (all ACs)
  - [x] 4.1 ORBRangeService init: default config, custom config
  - [x] 4.2 store_range: UPSERT single range (AC #1, #6)
  - [x] 4.3 store_ranges: batch store multiple ranges (AC #1)
  - [x] 4.4 capture_and_store: full pipeline — candles in, stored ranges out (AC #1)
  - [x] 4.5 Valid range stored with is_valid=TRUE (AC #2)
  - [x] 4.6 Invalid range stored with is_valid=FALSE (AC #3)
  - [x] 4.7 get_valid_ranges: only returns is_valid=TRUE rows (AC #4)
  - [x] 4.8 get_all_ranges: returns all rows for date (AC #5)
  - [x] 4.9 UPSERT: second call updates, doesn't duplicate (AC #6)
  - [x] 4.10 account_id: passed through to DB, None if not provided (AC #8)
  - [x] 4.11 Empty candle_groups: returns empty list (AC #9)
  - [x] 4.12 DB error on store: logged, continues for remaining symbols (AC #10)
  - [x] 4.13 API endpoint: returns JSON with correct fields (AC #11)
  - [x] 4.14 API endpoint: date parameter defaults to today (AC #11)
  - [x] 4.15 Existing ORBSetupDetector tests still pass (no regression)

## Dev Notes

### Critical Architecture Constraints

- **Existing pure engine**: `backend/core/orb_detector.py` (Story 2.6) already provides `ORBSetupDetector`, `ORBRangeData`, and `ORBConfig`. Story 11.1 does NOT modify these. It adds a persistence/service layer on top.
- **File location**: Create NEW `backend/services/orb_range_service.py` for the service class. The API endpoint goes in `backend/api/routes/orb_ranges.py`.
- **NO new database schema**: The `orb_ranges` table already exists (`database/schemas/orb_ranges.sql`). The `account_id` column was added in migration 002. No new migrations needed.
- **NO new config params**: Uses existing `ORBConfig` from `orb_detector.py` (category = 'orb' in system_config). No new seed files needed.
- **Pure service pattern**: `ORBRangeService` receives a SQLAlchemy session. It does NOT create sessions or manage connections. The caller provides the session.
- **ORBRangeData reuse**: The frozen dataclass from Story 2.6 is the data contract for both the engine and the persistence layer. Do NOT create a new dataclass.

### Existing ORB Infrastructure (Story 2.6)

```python
# backend/core/orb_detector.py — Already implemented
ORBSetupDetector.capture_range(candles, symbol, trade_date) -> ORBRangeData | None
ORBSetupDetector.capture_ranges(candle_groups, trade_date) -> list[ORBRangeData]

# Frozen dataclass — the data contract
@dataclass(frozen=True)
class ORBRangeData:
    symbol: str
    trade_date: date
    orb_high: Decimal
    orb_low: Decimal
    range_pct: Decimal
    breakout_high_level: Decimal
    breakout_low_level: Decimal
    is_valid: bool
    capture_start: datetime
    capture_end: datetime

# Config — already has from_database(session) support
@dataclass(frozen=True)
class ORBConfig:
    capture_start_time: str = "09:15"
    capture_end_time: str = "09:45"
    min_range_pct: Decimal = Decimal("0.5")
    capture_enabled: bool = True
```

### Database Schema (Already Exists)

```sql
-- database/schemas/orb_ranges.sql
CREATE TABLE IF NOT EXISTS orb_ranges (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(50) NOT NULL,
    trade_date DATE NOT NULL,
    orb_high NUMERIC(12, 4) NOT NULL,
    orb_low NUMERIC(12, 4) NOT NULL,
    range_pct NUMERIC(8, 4) NOT NULL,
    breakout_high_level NUMERIC(12, 4) NOT NULL,
    breakout_low_level NUMERIC(12, 4) NOT NULL,
    is_valid BOOLEAN NOT NULL DEFAULT FALSE,
    capture_start TIMESTAMP WITH TIME ZONE NOT NULL,
    capture_end TIMESTAMP WITH TIME ZONE NOT NULL,
    account_id UUID,  -- Added by migration 002
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(symbol, trade_date),
    CONSTRAINT valid_orb_range CHECK (orb_high >= orb_low),
    CONSTRAINT valid_range_pct CHECK (range_pct >= 0),
    FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE SET NULL
);
```

### Implementation Reference

```python
# backend/services/orb_range_service.py

from sqlalchemy import text
from backend.core.orb_detector import ORBConfig, ORBRangeData, ORBSetupDetector
from backend.core.pattern_detector import CandleData

class ORBRangeService:
    def __init__(self, config: ORBConfig | None = None) -> None:
        self.config = config if config is not None else ORBConfig.defaults()
        self.detector = ORBSetupDetector(config=self.config)

    def store_range(self, session, range_data: ORBRangeData, account_id: str | None = None) -> bool:
        """UPSERT single ORB range to database. Returns True on success."""
        try:
            session.execute(
                text("""
                    INSERT INTO orb_ranges (symbol, trade_date, orb_high, orb_low, range_pct,
                        breakout_high_level, breakout_low_level, is_valid,
                        capture_start, capture_end, account_id, updated_at)
                    VALUES (:symbol, :trade_date, :orb_high, :orb_low, :range_pct,
                        :breakout_high, :breakout_low, :is_valid,
                        :capture_start, :capture_end, :account_id, NOW())
                    ON CONFLICT (symbol, trade_date) DO UPDATE SET
                        orb_high = EXCLUDED.orb_high,
                        orb_low = EXCLUDED.orb_low,
                        range_pct = EXCLUDED.range_pct,
                        breakout_high_level = EXCLUDED.breakout_high_level,
                        breakout_low_level = EXCLUDED.breakout_low_level,
                        is_valid = EXCLUDED.is_valid,
                        capture_start = EXCLUDED.capture_start,
                        capture_end = EXCLUDED.capture_end,
                        account_id = EXCLUDED.account_id,
                        updated_at = NOW()
                """),
                {
                    "symbol": range_data.symbol,
                    "trade_date": range_data.trade_date,
                    "orb_high": float(range_data.orb_high),
                    "orb_low": float(range_data.orb_low),
                    "range_pct": float(range_data.range_pct),
                    "breakout_high": float(range_data.breakout_high_level),
                    "breakout_low": float(range_data.breakout_low_level),
                    "is_valid": range_data.is_valid,
                    "capture_start": range_data.capture_start,
                    "capture_end": range_data.capture_end,
                    "account_id": account_id,
                },
            )
            return True
        except Exception as exc:
            logger.warning("Failed to store ORB range for %s on %s: %s",
                          range_data.symbol, range_data.trade_date, exc)
            return False

    def capture_and_store(self, session, candle_groups, trade_date, account_id=None):
        """Full pipeline: detect ranges → store to DB → return results."""
        if not candle_groups:
            logger.warning("Empty candle_groups for ORB capture on %s", trade_date)
            return []

        ranges = self.detector.capture_ranges(candle_groups, trade_date)
        stored = self.store_ranges(session, ranges, account_id)
        logger.info("ORB capture complete: %d detected, %d stored for %s",
                    len(ranges), stored, trade_date)
        return ranges
```

### Retrieval Pattern

```python
def get_valid_ranges(self, session, trade_date: date) -> list[ORBRangeData]:
    """Get valid ORB ranges (is_valid=TRUE) for a date."""
    rows = session.execute(
        text("SELECT * FROM orb_ranges WHERE trade_date = :td AND is_valid = TRUE"),
        {"td": trade_date},
    ).fetchall()
    return [self._row_to_range_data(row) for row in rows]

def _row_to_range_data(self, row) -> ORBRangeData:
    """Convert DB row to ORBRangeData frozen dataclass."""
    return ORBRangeData(
        symbol=row.symbol,
        trade_date=row.trade_date,
        orb_high=Decimal(str(row.orb_high)),
        orb_low=Decimal(str(row.orb_low)),
        range_pct=Decimal(str(row.range_pct)),
        breakout_high_level=Decimal(str(row.breakout_high_level)),
        breakout_low_level=Decimal(str(row.breakout_low_level)),
        is_valid=row.is_valid,
        capture_start=row.capture_start,
        capture_end=row.capture_end,
    )
```

### API Endpoint Pattern

Follow the existing FastAPI route pattern from `backend/api/routes/`. Check `backend/api/routes/` for current router registration approach.

```python
# backend/api/routes/orb_ranges.py
from fastapi import APIRouter, Query
from datetime import date

router = APIRouter(prefix="/api", tags=["orb"])

@router.get("/orb-ranges")
async def get_orb_ranges(date_param: date | None = Query(None, alias="date")):
    """Get ORB ranges for a given date (defaults to today)."""
    target_date = date_param or date.today()
    # Use ORBRangeService.get_all_ranges(session, target_date)
    ...
```

### Existing API Route Pattern

Check `backend/api/routes/` at implementation time for:
- Router registration pattern (include_router in main app)
- Session dependency injection pattern (Depends(get_session))
- Response model pattern
- JWT authentication requirement (if needed for this endpoint)

### CandleData Source

The caller provides `candle_groups: dict[str, list[CandleData]]` — a mapping of symbol → candles for the 9:15-9:45 window. This data comes from:
- FYERS WebSocket market data (during live trading)
- FYERS history API (if capture was missed and backfilling)

Story 11.1 does NOT implement the candle data fetching. It receives pre-fetched candle data from the orchestration layer (which will be implemented in the signal processing pipeline).

### Edge Cases to Handle

1. **Empty candle_groups**: Return empty list, log warning.
2. **DB error on single symbol**: Log error, continue storing remaining symbols.
3. **Duplicate store (same symbol+date)**: UPSERT updates existing row.
4. **account_id=None**: Stored as NULL in DB (ORB ranges are shared observations).
5. **No rows for date**: get_valid_ranges returns empty list.
6. **Invalid date parameter in API**: FastAPI handles validation automatically.

### Testing Pattern

- **Create `tests/test_orb_range_service.py`** — separate file for the service tests.
- **Mock SQLAlchemy session** — use `MagicMock()` for session, mock `execute().fetchall()` for reads.
- **Use ORBRangeData from Story 2.6** — construct real ORBRangeData objects for test data.
- **Use existing `_make_candle` helper** or create a local one.
- **API tests**: Use FastAPI TestClient if established pattern exists, or test the endpoint function directly.
- **Baseline**: All existing 27 ORB detector tests must pass (no regressions).

### Project Structure Notes

- `backend/services/orb_range_service.py` — NEW file. ORBRangeService class
- `backend/api/routes/orb_ranges.py` — NEW file. GET /api/orb-ranges endpoint
- `tests/test_orb_range_service.py` — NEW file. Comprehensive tests
- `backend/core/orb_detector.py` — NOT MODIFIED (Story 2.6, already complete)
- `database/schemas/orb_ranges.sql` — NOT MODIFIED (already exists)

### References

- [Source: backend/core/orb_detector.py — ORBSetupDetector, ORBRangeData, ORBConfig (Story 2.6)]
- [Source: database/schemas/orb_ranges.sql — orb_ranges table schema]
- [Source: database/schemas/migrations/002_add_account_id_to_orb_ranges.sql — account_id column]
- [Source: database/seeds/orb_config.sql — ORB configuration params (category='orb')]
- [Source: tests/test_orb_detector.py — 27 existing tests for pure engine]
- [Source: _bmad-output/planning-artifacts/epics.md#Epic 11 — Story 11.1 requirements]
- [Source: _bmad-output/planning-artifacts/prd.md — FR-8.1 ORB Range Capture]
- [Source: _bmad-output/planning-artifacts/architecture.md — Phase 8 ORB architecture]
- [Source: _bmad-output/implementation-artifacts/2-6-orb-setup-preparation.md — Story 2.6 completion notes]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None — all 22 tests passed on first implementation.

### Completion Notes List
- 22 new tests in tests/test_orb_range_service.py
- Async service layer wrapping existing ORBSetupDetector (Story 2.6)
- UPSERT with ON CONFLICT (symbol, trade_date) DO UPDATE
- DB error handling: logged + continues for batch (AC #10)
- API endpoint with JWT auth, optional date query param
- 2375 regression tests pass, 0 failures
- No new migrations, no new config — reuses existing orb_ranges table and ORBConfig

### Change Log
- `backend/services/orb_range_service.py`: NEW — ORBRangeService with store_range, store_ranges, capture_and_store, get_valid_ranges, get_all_ranges, _row_to_range_data
- `backend/api/routes/orb_ranges.py`: NEW — GET /orb-ranges endpoint with date query param, JWT auth
- `backend/main.py`: MODIFIED — added orb_ranges import and router registration
- `tests/test_orb_range_service.py`: NEW — 22 tests covering all 11 ACs

### Review Change Log
- M1: Strengthened `test_full_pipeline` assertions from `>= 1` to exact `== 2` for both results and execute calls
- M2: Rewrote `test_endpoint_returns_ranges` with proper dependency overrides (get_db + get_current_user), asserts 200 status and verifies all JSON response fields
- M3: Rewrote `test_endpoint_date_defaults_to_today` to actually invoke endpoint without date param and verify the query executes (was signature-only check)
- M4: Removed unused `patch` import from test file
- M5: Replaced fragile `__import__` dependency override with standard `from backend.api.dependencies import get_db, get_current_user`
- L1: Accepted — Decimal-to-float conversion for NUMERIC(12,4) is functionally correct at 4 decimal precision

### File List
- backend/services/orb_range_service.py (NEW)
- backend/api/routes/orb_ranges.py (NEW)
- backend/main.py (MODIFIED)
- tests/test_orb_range_service.py (NEW)
