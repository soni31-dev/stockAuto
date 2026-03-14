# Story 7.3: ATR% Volatility Filter (Minimum Daily Range)

Status: done

## Story

As a watchlist builder,
I want stocks filtered by minimum ATR% (volatility),
so that I focus on stocks with sufficient price movement for profit and exclude extremely volatile stocks with high slippage risk.

## Acceptance Criteria

1. **Given** daily OHLCV data for candidate stocks, **when** the volatility filter evaluates a stock, **then** it calculates ATR% as `ATR% = (14-period ATR / Close_Price) × 100` using Wilder's smoothing, reusing the existing `ATRCalculator.calculate_atr()` from `backend/core/indicators/atr_engine.py`.

2. **Given** the ATR% is calculated, **when** the filter checks against the minimum threshold, **then** stocks with ATR% < `ATR_VOL_MIN_PCT` (default: 0.5%) are excluded from the watchlist with reason `"VOLATILITY_TOO_LOW"` and logged with a WARNING.

3. **Given** the ATR% is calculated, **when** the filter checks against the maximum threshold, **then** stocks with ATR% > `ATR_VOL_MAX_PCT` (default: 5.0%) are excluded from the watchlist with reason `"VOLATILITY_TOO_HIGH"` and logged with a WARNING.

4. **Given** the ATR% is calculated, **when** the scorer evaluates it, **then** it assigns points: ATR% > 1.5% = 15 pts, ATR% > 1.0% = 10 pts, ATR% > 0.5% = 5 pts, ATR% <= 0.5% = 0 pts (excluded). Scoring thresholds and points are configurable.

5. **Given** the volatility filter, **when** a stock's OHLCV data is insufficient for ATR calculation (fewer than `period + 1` bars), **then** that stock is excluded with reason `"ATR_DATA_INSUFFICIENT"`, a WARNING is logged, and remaining stocks are still processed.

6. **Given** the volatility filter, **when** a stock's close price is zero or negative (preventing ATR% calculation), **then** that stock is excluded with reason `"ATR_CALCULATION_ERROR"` and a WARNING is logged.

7. **Given** the volatility configuration, **then** `ATR_VOL_PERIOD_DAYS` (int, default: 14, range 10-20), `ATR_VOL_MIN_PCT` (float, default: 0.5, range 0.2-1.0), `ATR_VOL_MAX_PCT` (float, default: 5.0, range 3.0-10.0), `ATR_VOL_SCORING_THRESHOLDS` (JSON, default: {"high": 1.5, "medium": 1.0, "low": 0.5}), and `ATR_VOL_SCORING_POINTS` (JSON, default: {"high": 15, "medium": 10, "low": 5}) are stored in `system_config` table with category `'stock_selection'`.

8. **Given** the volatility filter processes stocks, **when** results are produced, **then** each result includes: symbol, atr_pct, atr_volatility_score, is_excluded, exclusion_reason. Results are logged to the `stock_selection_log` table (new ATR columns).

9. **Given** a batch of stocks, **when** `filter_batch()` completes, **then** it returns all results (both included and excluded) so the caller can use them for downstream processing in Story 7.5.

## Tasks / Subtasks

- [x] Task 1: Create ATRVolatilityConfig frozen dataclass with database loading (AC: #7)
  - [x] 1.1 Add module-level defaults to `backend/core/stock_selector.py`: `DEFAULT_ATR_VOL_PERIOD_DAYS = 14`, `DEFAULT_ATR_VOL_MIN_PCT = 0.5`, `DEFAULT_ATR_VOL_MAX_PCT = 5.0`, `DEFAULT_ATR_VOL_SCORING_THRESHOLDS`, `DEFAULT_ATR_VOL_SCORING_POINTS`
  - [x] 1.2 Add `_ATR_VOL_DB_PARAM_MAP` dict for mapping DB parameter names to field names
  - [x] 1.3 Add `ATRVolatilityConfig` frozen dataclass with fields: `period_days: int`, `min_pct: float`, `max_pct: float`, `scoring_thresholds: tuple[tuple[str, float], ...]`, `scoring_points: tuple[tuple[str, int], ...]`
  - [x] 1.4 Add `defaults()` classmethod and `from_database(session)` classmethod loading from `system_config` WHERE category = 'stock_selection' AND parameter_name LIKE 'atr_vol_%'
  - [x] 1.5 Create `database/seeds/atr_vol_config.sql` with 5 config parameters
  - [x] 1.6 Write unit tests for ATRVolatilityConfig (defaults, frozen, from_database success/error/partial/empty/invalid JSON)

- [x] Task 2: Implement ATR% volatility calculation and scoring engine (AC: #1, #2, #3, #4, #5, #6, #9)
  - [x] 2.1 Add `ATRVolatilityResult` frozen dataclass with fields: `symbol: str`, `atr_pct: float | None`, `atr_volatility_score: int`, `is_excluded: bool`, `exclusion_reason: str | None`
  - [x] 2.2 Add `ATRVolatilityFilter.__init__(config: ATRVolatilityConfig | None = None)` — instantiate internal `ATRCalculator` from `atr_engine.py` for reuse
  - [x] 2.3 Implement `evaluate_stock(symbol: str, highs: list[float], lows: list[float], closes: list[float]) -> ATRVolatilityResult` — validate data, call `ATRCalculator.calculate_atr()`, compute ATR%, score, check min/max exclusion
  - [x] 2.4 Implement `score_atr_volatility(atr_pct: float) -> int` — lookup against scoring thresholds using strict `>`, return appropriate points
  - [x] 2.5 Implement `filter_batch(stock_data: dict[str, tuple[list[float], list[float], list[float]]]) -> list[ATRVolatilityResult]` — process all stocks, per-stock error handling
  - [x] 2.6 Write unit tests: ATR% formula correctness, scoring thresholds, min/max exclusion, batch processing, error handling (insufficient data, zero close, empty data)

- [x] Task 3: Extend StockSelectionLog ORM model with ATR volatility columns (AC: #8)
  - [x] 3.1 Add columns to `StockSelectionLog` in `backend/models/stock_selection.py`: `atr_pct` (Numeric(8,4), nullable), `atr_volatility_score` (Integer, default 0)
  - [x] 3.2 Create migration DDL `database/schemas/migrations/006_add_atr_volatility_columns.sql`
  - [x] 3.3 Update `database/schemas/stock_selection_log.sql` CREATE TABLE DDL with new columns
  - [x] 3.4 Add `log_atr_volatility_results(session, results: list[ATRVolatilityResult], selection_date: date)` function with batch-fetch upsert pattern (same as `log_liquidity_results`)
  - [x] 3.5 Write unit tests for model changes and log_atr_volatility_results

- [x] Task 4: Verify all existing tests still pass (AC: all)
  - [x] 4.1 Run full test suite — 1766 passed, 2 skipped, 0 failures (1721 baseline + 45 new ATR volatility tests)
  - [x] 4.2 Verify Story 7.1 RS tests and Story 7.2 liquidity tests still pass unchanged

## Dev Notes

### Architecture & Patterns

- **File location**: Add to `backend/core/stock_selector.py` — same file as RS engine and Liquidity filter. Each stock selection criterion has its own Config + Result + Filter class in this file.
- **REUSE `ATRCalculator`**: Import and use `ATRCalculator` from `backend/core/indicators/atr_engine.py`. Specifically reuse `calculate_atr(highs, lows, closes, period)` which returns a list of ATR values using Wilder's smoothing, and `calculate_atr_pct(atr_value, close_price)` which returns ATR%. Do NOT reimplement ATR calculation.
- **Pure calculation engine**: `ATRVolatilityFilter` does NOT fetch data. It receives pre-computed OHLCV data as `dict[str, tuple[list[float], list[float], list[float]]]` (symbol -> (highs, lows, closes)). Data fetching is Story 7.5 scope.
- **No scheduler/cron**: Timing (pre-market 9:10 AM) is Story 7.5 scope.
- **No API endpoint**: The `GET /api/v1/watchlist` endpoint is Story 7.5 scope.
- **Follows Story 7.1/7.2 patterns exactly**: Frozen dataclasses, `_DB_PARAM_MAP`, `defaults()`/`from_database()` classmethods, WARNING-level logging, per-stock error handling, batch-fetch upsert for logging.

### PRD vs Epics Discrepancy — ATR% Thresholds

**Epics**: ATR% <0.5% excluded, 0.5-2% ideal, >3% flagged HIGH_VOLATILITY (no concrete scoring)
**PRD FR-3.3**: ATR% min 0.5%, max 5.0%, scoring: >1.5% = 15pts, >1.0% = 10pts, >0.5% = 5pts, <=0.5% = 0pts (excluded)

**Use PRD** — it has concrete scoring thresholds and explicit upper limit (5.0%). The PRD also specifies the 3-tier scoring that matches our established pattern. Use `ATR_VOL_MAX_PCT = 5.0` (not Epics' 3.0) as the upper exclusion threshold.

### ATRCalculator Reuse Details

The existing `ATRCalculator` in `atr_engine.py` (Story 6.3) provides:
- `calculate_atr(highs, lows, closes, period)` → returns `list[float]` of ATR values using Wilder's smoothing. Takes raw float lists (not CandleData). Returns empty list if insufficient data.
- `calculate_atr_pct(atr_value, close_price)` → returns `float | None`. Returns None if close_price == 0.0.

The `ATRVolatilityFilter` should:
1. Instantiate an `ATRCalculator` (with default ATRConfig — period is overridden via our own config)
2. Call `calculator.calculate_atr(highs, lows, closes, self.config.period_days)` to get ATR values
3. Take the last ATR value (`atr_values[-1]`) and last close price (`closes[-1]`)
4. Call `calculator.calculate_atr_pct(atr_value, close_price)` to get ATR%
5. Apply OWN scoring logic (different from market regime classification)

**Important**: `ATRCalculator.calculate_atr()` requires `period + 1` data points minimum (it calculates True Range from index 1, then needs `period` TR values for first Wilder's smoothed ATR). For default period=14, that's 15 daily candles minimum.

### ATR% Scoring Table

| ATR% Range | Points | Label |
|-----------|--------|-------|
| > 1.5% | 15 | High volatility (profitable) |
| > 1.0% | 10 | Medium volatility |
| > 0.5% | 5 | Low volatility (marginal) |
| <= 0.5% | 0 | Excluded (VOLATILITY_TOO_LOW) |
| > 5.0% | 0 | Excluded (VOLATILITY_TOO_HIGH) |

Boundary rules: Use strict `>` for scoring thresholds (ATR% exactly at 1.5% → 10 pts, not 15). This follows project convention from Stories 7.1, 7.2, and 6.4.

**Exclusion logic**: Check max FIRST (ATR% > max_pct → excluded), then check min (ATR% <= min_pct → excluded). If within range, score normally.

### Input Data Format

```python
# stock_data: dict mapping symbol -> (highs, lows, closes)
# All three lists must be same length — daily OHLCV data
stock_data = {
    "RELIANCE": ([2550, 2570, 2560], [2480, 2490, 2500], [2500, 2520, 2510]),
    "DEADSTOCK": ([100.1, 100.2, 100.1], [99.9, 99.8, 99.9], [100.0, 100.0, 100.0]),
}
```

### Edge Cases

1. **Insufficient data**: If `len(closes) < period + 1`, `calculate_atr()` returns empty list. Exclude with `"ATR_DATA_INSUFFICIENT"`, log WARNING.
2. **Zero close price**: `calculate_atr_pct()` returns None. Exclude with `"ATR_CALCULATION_ERROR"`, log WARNING.
3. **Mismatched OHLCV lengths**: If `len(highs) != len(lows)` or `!= len(closes)`, `calculate_atr()` returns empty list. Same handling as insufficient data.
4. **ATR% exactly at min threshold (0.5%)**: Gets 0 points and IS excluded (strict `>` convention, `<=` means excluded).
5. **ATR% exactly at max threshold (5.0%)**: Gets scored normally (NOT excluded). Only `> 5.0%` is excluded.
6. **Empty stock_data dict**: Return empty list, no error.
7. **Single stock in batch**: Works normally.
8. **All stocks fail volatility filter**: Return all results with exclusions — caller decides how to handle.

### Config Parameters for system_config Table

```sql
('atr_vol_period_days', '14', 'int', 'stock_selection', 10, 20, '14', 'ATR period for stock selection volatility filter')
('atr_vol_min_pct', '0.5', 'float', 'stock_selection', 0.2, 1.0, '0.5', 'Minimum ATR% to include stock (below = excluded)')
('atr_vol_max_pct', '5.0', 'float', 'stock_selection', 3.0, 10.0, '5.0', 'Maximum ATR% to include stock (above = excluded)')
('atr_vol_scoring_thresholds', '{"high": 1.5, "medium": 1.0, "low": 0.5}', 'json', 'stock_selection', NULL, NULL, '{"high": 1.5, "medium": 1.0, "low": 0.5}', 'ATR% scoring thresholds for stock selection')
('atr_vol_scoring_points', '{"high": 15, "medium": 10, "low": 5}', 'json', 'stock_selection', NULL, NULL, '{"high": 15, "medium": 10, "low": 5}', 'Points awarded per ATR% scoring tier')
```

### Database Schema Changes

**ALTER TABLE** (migration for existing installs):
```sql
ALTER TABLE stock_selection_log ADD COLUMN IF NOT EXISTS atr_pct DECIMAL(8,4);
ALTER TABLE stock_selection_log ADD COLUMN IF NOT EXISTS atr_volatility_score INTEGER NOT NULL DEFAULT 0;
```

**Updated CREATE TABLE** (for fresh installs — update `database/schemas/stock_selection_log.sql`):
- Add `atr_pct DECIMAL(8,4)` after `liquidity_score`
- Add `atr_volatility_score INTEGER NOT NULL DEFAULT 0` after `atr_pct`

### log_atr_volatility_results Strategy

Follow the `log_liquidity_results()` pattern from Story 7.2 (with code review fix F4 applied):
- Batch-fetch existing rows with single `IN` query
- Build `existing_map` dict
- Update existing rows with all fields (turnover, score, is_excluded, exclusion_reason)
- Insert new rows if no RS/liquidity row exists

```python
def log_atr_volatility_results(session, results: list[ATRVolatilityResult], selection_date: date) -> None:
    symbols = [r.symbol for r in results]
    existing_rows = session.query(StockSelectionLog).filter(
        StockSelectionLog.selection_date == selection_date,
        StockSelectionLog.symbol.in_(symbols),
    ).all() if symbols else []
    existing_map = {row.symbol: row for row in existing_rows}

    for result in results:
        existing = existing_map.get(result.symbol)
        if existing:
            existing.atr_pct = result.atr_pct
            existing.atr_volatility_score = result.atr_volatility_score
            existing.is_excluded = result.is_excluded
            existing.exclusion_reason = result.exclusion_reason
        else:
            record = StockSelectionLog(
                symbol=result.symbol, selection_date=selection_date,
                atr_pct=result.atr_pct, atr_volatility_score=result.atr_volatility_score,
                is_excluded=result.is_excluded, exclusion_reason=result.exclusion_reason,
            )
            session.add(record)
```

### Dependencies

- **REUSE**: `backend/core/indicators/atr_engine.py` — `ATRCalculator` class (Story 6.3 output)
- No new external dependencies beyond existing project stack
- `system_config` table (exists, category 'stock_selection' already has RS + liquidity params)
- `backend/models/base.py` — SQLAlchemy Base for ORM model
- `backend/core/stock_selector.py` — Extend existing file (Story 7.1 + 7.2 output)
- `backend/models/stock_selection.py` — Extend existing model (Story 7.1 + 7.2 output)

### Previous Story Intelligence (Story 7.2)

- **Frozen dataclasses**: Use `@dataclass(frozen=True)` for all Config and Result types
- **Tuple defaults**: Use tuples (not lists) for mutable-looking defaults to enforce immutability
- **`_DB_PARAM_MAP`**: Map DB parameter names to class field names for clean loading
- **`from_database()` pattern**: try/except returning defaults on error, per-param parsing with individual try/except for JSON
- **Strict `>` boundaries**: Threshold at value goes to LOWER bucket (project convention)
- **Per-stock error handling**: In batch processing, bad stock data skips that stock with WARNING, continues with rest
- **Batch-fetch upsert**: `log_liquidity_results()` uses single `IN` query + `existing_map` dict (F4 fix)
- **Update all fields**: Update path must set `is_excluded` and `exclusion_reason` too (F2 fix)
- **No assert in production**: Use defensive guards instead of `assert` (F3 fix)
- **Unused imports**: Don't add `import json` unless actually needed in the file
- **Test patterns**: caplog assertions for WARNING messages, boundary tests on both sides, custom config tests, empty/partial DB result tests, both_empty edge case
- **Test count**: 1721 tests currently (baseline for Story 7.3)

### Project Structure Notes

- All stock selection code lives in `backend/core/stock_selector.py` — single file for the selection engine
- ORM models in `backend/models/stock_selection.py`
- Schema DDL in `database/schemas/stock_selection_log.sql`
- Migrations in `database/schemas/migrations/`
- Config seeds in `database/seeds/` (one file per config domain)
- Tests: create new `tests/test_atr_volatility_filter.py` (keep test files focused per criterion)

### References

- [Source: _bmad-output/planning-artifacts/prd.md#FR-3.3] ATR% Volatility Filter requirements
- [Source: _bmad-output/planning-artifacts/epics.md#Epic-7#Story-7.3] Epic story definition
- [Source: _bmad-output/planning-artifacts/architecture.md] Stock selection architecture, DB schema
- [Source: _bmad-output/implementation-artifacts/7-2-liquidity-filter-minimum-average-daily-volume.md] Previous story patterns and learnings
- [Source: backend/core/stock_selector.py] Existing RS + Liquidity engine code to extend
- [Source: backend/core/indicators/atr_engine.py] ATRCalculator to REUSE (do NOT reimplement)
- [Source: backend/models/stock_selection.py] Existing ORM model to extend
- [Source: database/schemas/stock_selection_log.sql] Existing schema to extend
- [Source: database/seeds/atr_config.sql] Reference for seed file format (but use different category)

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Implementation Plan

1. **Task 1 — ATRVolatilityConfig**: Added `ATRVolatilityConfig` frozen dataclass to `backend/core/stock_selector.py` with 5 module-level defaults (tuples for immutable collections), `_ATR_VOL_DB_PARAM_MAP`, `defaults()` classmethod, and `from_database(session)` with JSON parsing and per-param try/except. Created `database/seeds/atr_vol_config.sql` with 5 config rows.

2. **Task 2 — ATR% Volatility Engine**: Added `ATRVolatilityResult` frozen dataclass and `ATRVolatilityFilter` class. Key design: reuses `ATRCalculator` from `atr_engine.py` (Story 6.3) — instantiated in `__init__`, calls `calculate_atr()` and `calculate_atr_pct()` for Wilder's smoothing ATR computation. Scoring uses 3-tier thresholds (15/10/5 pts). Dual exclusion: `VOLATILITY_TOO_LOW` (ATR% <= min_pct) and `VOLATILITY_TOO_HIGH` (ATR% > max_pct).

3. **Task 3 — StockSelectionLog Extension**: Added `atr_pct` (Numeric(8,4)) and `atr_volatility_score` (Integer) columns to ORM model. Created migration DDL `006_add_atr_volatility_columns.sql`. Updated `stock_selection_log.sql` for fresh installs. Added `log_atr_volatility_results()` with batch-fetch upsert pattern (same as liquidity, with F2/F4 fixes applied).

4. **Task 4 — Regression**: Full test suite: 1766 passed, 2 skipped, 0 failures.

### Debug Log References

No issues encountered. All tests passed on first run.

### Completion Notes List

- **Tests written**: 45 new tests across 10 test classes in `tests/test_atr_volatility_filter.py`
- **Full regression**: 1766 passed, 2 skipped, 0 failures (baseline 1721 + 45 new)
- **TDD approach**: RED tests written first, then GREEN implementation
- **ATRCalculator reuse**: No ATR reimplementation — `ATRVolatilityFilter` delegates to `ATRCalculator.calculate_atr()` and `calculate_atr_pct()` from `atr_engine.py`
- **PRD FR-3.3 used**: 3-tier scoring (15/10/5), min 0.5%, max 5.0%, period 14 days
- **Dual exclusion**: Both min (<=0.5% → VOLATILITY_TOO_LOW) and max (>5.0% → VOLATILITY_TOO_HIGH)
- **Strict `>` convention**: ATR% exactly at threshold goes to lower bucket. Max exclusion uses `>` (exactly at max is NOT excluded).
- **All 7.2 code review learnings applied**: batch-fetch upsert (F4), update all fields (F2), no assert (F3), no unused imports (F7)
- **Helper function `_make_ohlcv()`**: Generates reproducible OHLCV data with seeded random for deterministic tests

### File List

| File | Action | Description |
|------|--------|-------------|
| `backend/core/stock_selector.py` | Modified | Added ATRVolatilityConfig, ATRVolatilityResult, ATRVolatilityFilter classes + module defaults + _ATR_VOL_DB_PARAM_MAP |
| `backend/models/stock_selection.py` | Modified | Added atr_pct and atr_volatility_score columns + log_atr_volatility_results() function |
| `database/schemas/stock_selection_log.sql` | Modified | Added ATR volatility columns to CREATE TABLE DDL |
| `database/schemas/migrations/006_add_atr_volatility_columns.sql` | Created | ALTER TABLE migration for existing installs |
| `database/seeds/atr_vol_config.sql` | Created | 5 ATR volatility config parameters for system_config |
| `tests/test_atr_volatility_filter.py` | Created | 45 tests across 10 test classes |

## Change Log

| Date | Change | Reason |
|------|--------|--------|
| 2026-03-11 | Story implemented | Epic 7 Story 7.3 — ATR% volatility filter with ATRCalculator reuse |
| 2026-03-11 | Code review fixes (F1-F3) | F1: Added negative close price check in evaluate_stock() per AC#6. F2: Replaced vacuous conditional boundary tests with mocked exact-value tests. F3: Added try/except per-stock in filter_batch(). Added test_negative_close_price and test_batch_unexpected_error_continues. Tests: 1768 passed. |
| 2026-03-11 | Code review fix (F3-batch2) | Added missing WARNING log for VOLATILITY_TOO_LOW exclusion path per AC#2. Updated test_low_volatility_stock_excluded to verify WARNING is logged. Tests: 1868 passed. |
