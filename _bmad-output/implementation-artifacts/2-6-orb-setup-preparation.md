# Story 2.6: ORB Setup Preparation

Status: done

## Story

As a trading algorithm,
I want to prepare Opening Range Breakout setups during 9:15-9:45 AM IST,
so that the ORB strategy (Epic 11) can trade breakouts using captured range data.

## Acceptance Criteria

1. **Given** market opens at 9:15 AM IST, **when** the ORB preparation module monitors the opening 30 minutes, **then** it captures the high and low price for each watchlist symbol during 9:15-9:45 AM.
2. **Given** a symbol's ORB high and low are captured, **when** the range is calculated, **then** Range % = ((High - Low) / Low) × 100 with Decimal precision.
3. **Given** a symbol's range % is calculated, **when** range % < 0.5%, **then** the symbol is marked `is_valid = False` and excluded from ORB strategy eligibility.
4. **Given** ORB data is captured and validated, **when** stored, **then** the `orb_ranges` table contains: symbol, trade_date, orb_high, orb_low, range_pct, breakout_high_level, breakout_low_level, is_valid, and timestamps.
5. **Given** the ORB module is called, **when** all required fields are populated, **then** a `ChartPatternResult`-style dataclass (`ORBRangeData`) is returned with all fields typed and immutable (frozen dataclass).
6. **Given** the 9:45 AM finalization runs, **when** multiple symbols are processed, **then** performance is < 50ms total for 50 symbols and the module is thread-safe.
7. **Given** the ORB module is called outside the capture window or with insufficient data, **then** it returns an empty list without error.

## Tasks / Subtasks

- [x] Task 1: Create `ORBRangeData` frozen dataclass (AC: #4, #5)
  - [x] 1.1: Define frozen dataclass with fields: symbol, trade_date, orb_high (Decimal), orb_low (Decimal), range_pct (Decimal), breakout_high_level (Decimal), breakout_low_level (Decimal), is_valid (bool), capture_start (datetime), capture_end (datetime)
  - [x] 1.2: Write TDD tests for dataclass creation, immutability, and field validation
- [x] Task 2: Create `ORBConfig` frozen dataclass (AC: #2, #3)
  - [x] 2.1: Define frozen dataclass with fields: capture_start_time (str, default "09:15"), capture_end_time (str, default "09:45"), min_range_pct (Decimal, default Decimal("0.5")), capture_enabled (bool, default True)
  - [x] 2.2: Add `defaults()` and `from_database(session)` classmethods (follow PatternConfig pattern from Story 2.5)
  - [x] 2.3: Write TDD tests for defaults, from_database with mock, DB error fallback
- [x] Task 3: Implement `ORBSetupDetector` class (AC: #1, #2, #3, #6, #7)
  - [x] 3.1: Create `ORBSetupDetector.__init__(self, config: ORBConfig | None = None)`
  - [x] 3.2: Implement `capture_range(self, candles: list[CandleData], symbol: str, trade_date: date) -> ORBRangeData | None` — extracts high/low from candles within capture window, calculates range_pct, validates min threshold
  - [x] 3.3: Implement `capture_ranges(self, candle_groups: dict[str, list[CandleData]], trade_date: date) -> list[ORBRangeData]` — batch processing for all watchlist symbols
  - [x] 3.4: Write TDD tests: valid range capture, below-threshold rejection, empty candles, batch processing, thread safety, performance
- [x] Task 4: Create `orb_ranges` database migration (AC: #4)
  - [x] 4.1: Create SQL schema file at `database/schemas/orb_ranges.sql`
  - [x] 4.2: Create seed file at `database/seeds/orb_config.sql` with ORB config parameters
- [x] Task 5: Run all tests and verify zero regressions (AC: #6)
  - [x] 5.1: Run full test suite — all 422+ existing tests must pass (449 passed, 0 failed)
  - [x] 5.2: Verify new tests pass (target: 20+ new tests) — 27 new tests passing

## Dev Notes

### Architecture & Patterns

- **File location**: `backend/core/orb_detector.py` — this is a **detection/preparation** module (Epic 2 scope), NOT a strategy module. `backend/core/strategies/orb_strategy.py` is reserved for Epic 11.
- **Follow Story 2.5 patterns exactly**:
  - Frozen dataclass for config (`ORBConfig`) with `defaults()` + `from_database(session)` classmethods
  - Frozen dataclass for result (`ORBRangeData`) similar to `ChartPatternResult`
  - `Decimal` for ALL price/percentage calculations
  - Thread safety via frozen dataclasses (no mutable state)
  - Detector class accepts optional config: `ORBSetupDetector(config=None)`
  - Backward compatible: `ORBSetupDetector()` with no args uses defaults
- **Module-level constants** for default values (matching seed file):
  ```python
  ORB_CAPTURE_START = "09:15"
  ORB_CAPTURE_END = "09:45"
  ORB_MIN_RANGE_PCT = Decimal("0.5")
  ```
- **CandleData reuse**: Import and use existing `CandleData` from `backend/core/pattern_detector.py` — do NOT create a new candle type
- **Range calculation**: `range_pct = ((orb_high - orb_low) / orb_low) * Decimal("100")` — use Decimal throughout
- **Breakout levels**: `breakout_high_level = orb_high`, `breakout_low_level = orb_low` (same values, separate fields for semantic clarity consumed by Epic 11)

### Database Schema

Create `database/schemas/orb_ranges.sql`:
```sql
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
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(symbol, trade_date),
    CONSTRAINT valid_orb_range CHECK (orb_high >= orb_low),
    CONSTRAINT valid_range_pct CHECK (range_pct >= 0)
);

CREATE INDEX IF NOT EXISTS idx_orb_ranges_symbol_date ON orb_ranges(symbol, trade_date);
CREATE INDEX IF NOT EXISTS idx_orb_ranges_valid ON orb_ranges(is_valid) WHERE is_valid = TRUE;
```

Use `NUMERIC(12, 4)` matching existing financial column patterns. Note: the `update_updated_at_column()` trigger function already exists from `init_db.sql`.

### Seed Data

Create `database/seeds/orb_config.sql`:
```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('orb_capture_enabled', 'true', 'bool', 'orb', NULL, NULL, 'true', 'Enable ORB range capture during opening window', TRUE),
    ('orb_capture_start_time', '09:15', 'string', 'orb', NULL, NULL, '09:15', 'ORB capture window start (HH:MM IST)', TRUE),
    ('orb_capture_end_time', '09:45', 'string', 'orb', NULL, NULL, '09:45', 'ORB capture window end (HH:MM IST)', TRUE),
    ('orb_min_range_pct', '0.5', 'float', 'orb', 0.1, 2.0, '0.5', 'Min range % for ORB eligibility', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Testing Standards

- **Separate test file**: `tests/test_orb_detector.py`
- **TDD approach**: Write tests first (RED), implement (GREEN), refactor
- **Test categories**:
  - ORBRangeData creation and frozen immutability
  - ORBConfig defaults, from_database, error fallback
  - Single symbol range capture (valid, invalid, edge cases)
  - Batch symbol processing
  - Empty/insufficient candle data handling
  - Range % calculation accuracy with Decimal
  - Performance (< 50ms for 50 symbols)
  - Thread safety (ThreadPoolExecutor with 4+ workers)
- **Mock database** in from_database tests (follow `test_pattern_config.py` patterns)
- **No external dependencies**: Pure Python + stdlib + Decimal

### What NOT To Do

- Do NOT create `backend/core/strategies/orb_strategy.py` — that's Epic 11
- Do NOT implement APScheduler integration — that's Epic 3/service layer
- Do NOT implement WebSocket candle streaming — candles are passed as input parameters
- Do NOT add FastAPI endpoints for ORB ranges — that's Epic 14
- Do NOT implement SQLAlchemy ORM models — just SQL schema and pure Python detector
- Do NOT add market session state machine logic — this module is stateless
- Do NOT import or depend on anything beyond `pattern_detector.py` exports and stdlib

### Project Structure Notes

- `backend/core/orb_detector.py` — New file (detector class + dataclasses)
- `database/schemas/orb_ranges.sql` — New file (table schema)
- `database/seeds/orb_config.sql` — New file (config parameters)
- `tests/test_orb_detector.py` — New file (all tests)
- No modifications to existing files required

### Previous Story Intelligence (Story 2.5)

Key learnings to apply:
- **PatternConfig pattern works well** — frozen dataclass with defaults() + from_database(session) is the proven config pattern. Replicate exactly for ORBConfig.
- **from_database must handle errors** — wrap session.execute() in try/except, log warning, return defaults on failure
- **Simplify from_database** — use `cls(**db_values)` instead of merging with defaults dict (dataclass defaults handle missing fields)
- **Module-level constants should match seed values exactly** — prevents drift between code and DB
- **Tolerance/threshold params must be actively used** — don't compute values that get ignored by stricter checks (Story 2.5 H1 bug)
- **Keep imports minimal** — don't import pytest or unused modules in test files
- **All 422 existing tests must still pass** after implementation

### References

- [Source: _bmad-output/planning-artifacts/epics.md - Epic 2, Story 2.6]
- [Source: _bmad-output/planning-artifacts/architecture.md - Phase 8 ORB Strategy, Database Schema]
- [Source: _bmad-output/implementation-artifacts/2-5-fake-breakout-reversal-detection.md - Dev learnings]
- [Source: database/schemas/system_config.sql - Config table schema]
- [Source: database/seeds/system_config.sql - Pattern detection seeds pattern]
- [Source: backend/core/pattern_detector.py - CandleData, PatternConfig, ChartPatternResult patterns]

## Change Log

- 2026-03-08: Initial implementation of ORB setup preparation module with TDD (27 tests)
- 2026-03-08: Code review fixes — H1: added CandleData import + proper type annotations; M1: zero orb_low guard; M2: time format validation with fallback; M3: explicit _DB_PARAM_MAP replacing blind prefix stripping; L1: timestamp value assertions; L2: pytest.raises for immutability tests (29 tests)

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Fixed `from_database` prefix mismatch: DB params use `orb_` prefix (e.g., `orb_min_range_pct`) but fields omit it (`min_range_pct`). Added `orb_` prefix stripping in `from_database()`.

### Completion Notes List

- ORBRangeData frozen dataclass with 10 fields (symbol, trade_date, orb_high, orb_low, range_pct, breakout_high_level, breakout_low_level, is_valid, capture_start, capture_end)
- ORBConfig frozen dataclass with 4 fields + defaults() + from_database(session) classmethods
- from_database handles DB errors gracefully with fallback to defaults, uses explicit _DB_PARAM_MAP for param name mapping
- ORBSetupDetector with capture_range() for single symbol and capture_ranges() for batch processing
- Range calculation uses Decimal arithmetic: ((high - low) / low) * 100
- Symbols with range_pct < min_range_pct (default 0.5%) marked is_valid=False
- Disabled capture (capture_enabled=False) returns None
- Zero/negative orb_low guard prevents ZeroDivisionError
- Time format validation with fallback to default 09:15/09:45
- CandleData properly imported from pattern_detector with typed annotations
- orb_ranges SQL table with UNIQUE(symbol, trade_date), CHECK constraints, partial index on is_valid
- 4 seed parameters in system_config with ON CONFLICT DO NOTHING
- 29 new tests covering all ACs including performance (<50ms for 50 symbols) and thread safety
- Full suite: 451 passed, 0 failed, 2 skipped — zero regressions

### File List

- backend/core/orb_detector.py (new)
- database/schemas/orb_ranges.sql (new)
- database/seeds/orb_config.sql (new)
- tests/test_orb_detector.py (new)
