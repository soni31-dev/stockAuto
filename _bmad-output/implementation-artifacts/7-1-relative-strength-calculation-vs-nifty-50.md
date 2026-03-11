# Story 7.1: Relative Strength Calculation vs Nifty 50

Status: done

## Story

As a watchlist builder,
I want each stock's relative strength vs Nifty 50 calculated,
so that I can focus on outperforming stocks and exclude underperformers from the daily watchlist.

## Acceptance Criteria

1. **Given** a list of candidate stock symbols and their 5-day close prices, **when** the RS calculator runs, **then** it computes Relative Strength using: `RS = (Stock_5day_return / Nifty_5day_return) - 1`, expressed as a percentage. Example: Stock +8%, Nifty +5% => RS = (1.08/1.05) - 1 = +2.86%.

2. **Given** the RS value is computed for each stock, **when** the scorer evaluates it, **then** it assigns points: RS >5% = 30 pts, 3-5% = 25 pts, 1-3% = 20 pts, 0-1% = 10 pts, negative RS = 0 pts. Scoring thresholds and points are configurable.

3. **Given** RS is computed, **when** the filter evaluates a stock, **then** stocks with RS < `RS_EXCLUDE_THRESHOLD` (default: -5%) are excluded from the watchlist and logged with reason "RS_TOO_LOW".

4. **Given** the RS calculator, **when** the Nifty 50 5-day return is zero or data is unavailable, **then** the calculation aborts for all stocks, returns an error result, and logs a WARNING. Previous day's RS results are preserved (not cleared).

5. **Given** a candidate stock, **when** its 5-day close price data is unavailable or has fewer than 2 data points, **then** that stock is skipped with a WARNING log, and the remaining stocks are still processed.

6. **Given** the RS configuration, **then** `RS_LOOKBACK_DAYS` (int, default: 5, range 3-10), `RS_EXCLUDE_THRESHOLD` (float, default: -5.0, range -20.0 to 0.0), `RS_SCORING_THRESHOLDS` (high=5.0, medium=3.0, low=1.0), and `RS_SCORING_POINTS` (high=30, medium=25, low=20, minimal=10) are stored in `system_config` table with category `'stock_selection'`.

7. **Given** RS is calculated for all stocks, **when** results are produced, **then** each result is logged to the `stock_selection_log` table with: symbol, selection_date, rs_value, rs_score, rs_rank, is_excluded, exclusion_reason, and calculated_at timestamp.

8. **Given** the RS calculator receives a list of stocks, **when** `calculate_batch()` completes, **then** it returns results sorted by RS value descending with rank assigned (1 = highest RS).

## Tasks / Subtasks

- [x] Task 1: Create RSConfig frozen dataclass with database loading (AC: #6)
  - [ ] 1.1 Create `backend/core/stock_selector.py` with module-level defaults: `DEFAULT_RS_LOOKBACK_DAYS = 5`, `DEFAULT_RS_EXCLUDE_THRESHOLD = -5.0`, `DEFAULT_RS_SCORING_THRESHOLDS = {"high": 5.0, "medium": 3.0, "low": 1.0}`, `DEFAULT_RS_SCORING_POINTS = {"high": 30, "medium": 25, "low": 20, "minimal": 10}`
  - [ ] 1.2 Add `RSConfig` frozen dataclass with fields: `lookback_days: int`, `exclude_threshold: float`, `scoring_thresholds: tuple[tuple[str, float], ...]`, `scoring_points: tuple[tuple[str, int], ...]`
  - [ ] 1.3 Add `defaults()` classmethod and `from_database(session)` classmethod loading from `system_config` WHERE category = 'stock_selection' with `_DB_PARAM_MAP`
  - [ ] 1.4 Create `database/seeds/stock_selection_config.sql` with RS parameters (6 entries: lookback_days, exclude_threshold, scoring_threshold_high/medium/low, scoring_points_high/medium/low/minimal — or use JSON string for thresholds/points)
  - [ ] 1.5 Write unit tests for RSConfig (defaults, frozen, from_database success/error/partial/empty)

- [x] Task 2: Implement RS calculation and scoring engine (AC: #1, #2, #3, #4, #5, #8)
  - [ ] 2.1 Add `RSResult` frozen dataclass with fields: `symbol: str`, `rs_value: float | None`, `rs_score: int`, `rs_rank: int | None`, `is_excluded: bool`, `exclusion_reason: str | None`
  - [ ] 2.2 Add `RelativeStrengthCalculator.__init__(config: RSConfig | None = None)`
  - [ ] 2.3 Implement `calculate_return(prices: list[float]) -> float | None` — pure helper: `(prices[-1] / prices[0]) - 1`, returns None if <2 prices or prices[0] <= 0
  - [ ] 2.4 Implement `calculate_rs(stock_return: float, nifty_return: float) -> float` — PRD formula: `(1 + stock_return) / (1 + nifty_return) - 1`, returns as percentage
  - [ ] 2.5 Implement `score_rs(rs_value: float) -> int` — lookup against scoring thresholds, return appropriate points
  - [ ] 2.6 Implement `evaluate_stock(symbol: str, stock_prices: list[float], nifty_prices: list[float]) -> RSResult` — full pipeline: calculate returns, compute RS, score, check exclusion
  - [ ] 2.7 Implement `calculate_batch(stock_prices: dict[str, list[float]], nifty_prices: list[float]) -> list[RSResult]` — process all stocks, sort by RS descending, assign ranks, handle errors per-stock
  - [ ] 2.8 Write unit tests: RS formula correctness, scoring thresholds, exclusion filter, batch processing with ranking, error handling (missing Nifty data, missing stock data, zero returns)

- [x] Task 3: Create StockSelectionLog ORM model and schema (AC: #7)
  - [ ] 3.1 Create `backend/models/stock_selection.py` with `StockSelectionLog` SQLAlchemy model: id (SERIAL PK), symbol (VARCHAR(50), indexed), selection_date (DATE, indexed), rs_value (DECIMAL(10,4)), rs_score (INTEGER), rs_rank (INTEGER), is_excluded (BOOLEAN, default FALSE), exclusion_reason (VARCHAR(100)), calculated_at (TIMESTAMP WITH TIME ZONE, server_default=now())
  - [ ] 3.2 Create `database/schemas/stock_selection_log.sql` with CREATE TABLE DDL, indexes on (symbol, selection_date)
  - [ ] 3.3 Add `log_rs_results(session, results: list[RSResult], selection_date: date)` function that batch-inserts StockSelectionLog records
  - [ ] 3.4 Write unit tests for model instantiation, log_rs_results

- [x] Task 4: Verify all existing tests still pass (AC: all)
  - [ ] 4.1 Run full test suite — expect 1617 baseline + new RS tests, 0 failures

## Dev Notes

### Architecture & Patterns

- **File location**: `backend/core/stock_selector.py` — Pure calculation engine in `core/`, consistent with `market_regime.py`, `pattern_filter.py`, `confidence_engine.py`. Does NOT fetch data; receives pre-computed close prices.
- **DB model location**: `backend/models/stock_selection.py` — follows `market_regime.py`, `audit_log.py` pattern.
- **No data fetching in this story**: The RS calculator accepts `dict[str, list[float]]` (symbol → close prices). The data fetching service (calling FYERS API for historical candles) will be built in Story 7.5 when the full pipeline is wired. This keeps Story 7.1 as a pure, testable calculation engine.
- **No scheduler/cron in this story**: The "daily at 9:10 AM" timing is an operational concern for Story 7.5.
- **No API endpoint in this story**: The `GET /api/v1/watchlist` endpoint is Story 7.5 scope.
- **Stock universe is input, not determined here**: The RS calculator receives a list of symbols with prices. How the universe is determined (Nifty 200 constituents, market cap ranking) is Story 7.4/7.5 scope.

### PRD vs Epics Discrepancy — RS Formula

**Epics**: `RS = (Stock 5D % change) - (Nifty 5D % change)` (simple subtraction)
**PRD FR-3.1 AC#1-2**: `RS = (Stock_5day_return / Nifty_5day_return) - 1` (ratio-based)

**Use PRD** — the ratio-based formula is mathematically more accurate for relative strength. It accounts for the base effect (a 2% move on a stock up 10% vs one up 1%).

Implementation: `rs = ((1 + stock_return) / (1 + nifty_return)) - 1`, expressed as percentage × 100.

Example: Stock +8% (0.08), Nifty +5% (0.05):
- `rs = (1.08 / 1.05) - 1 = 0.02857 = +2.86%`

### RS Scoring Table

| RS Value | Points | Label |
|----------|--------|-------|
| > 5.0% | 30 | High outperformance |
| 3.0% - 5.0% | 25 | Medium outperformance |
| 1.0% - 3.0% | 20 | Low outperformance |
| 0.0% - 1.0% | 10 | Minimal outperformance |
| < 0.0% | 0 | Underperforming |
| < -5.0% | 0 + EXCLUDED | RS too low |

Boundary rules: Use `>` for upper thresholds (RS > 5.0 = 30 pts, RS > 3.0 = 25 pts, etc.). RS exactly at threshold goes to lower bucket. This follows the project convention of strict inequality for boundaries (learned from Story 6.4 code review).

### Return Calculation

`calculate_return(prices: list[float]) -> float | None`
- `prices` = list of daily close prices, oldest first (day -5 to day 0)
- Return = `(prices[-1] / prices[0]) - 1` (fractional, e.g., 0.08 for +8%)
- Returns None if `len(prices) < 2` or `prices[0] <= 0`
- Uses the first and last price only (not intermediate)

### Edge Cases

1. **Nifty return is exactly 0** (flat market): Division by (1 + 0) = 1, so RS = stock_return. This is mathematically correct — stock's absolute return IS its relative strength when the benchmark is flat.
2. **Nifty return is -100%** (impossible, but guard): `1 + nifty_return = 0`, would cause ZeroDivisionError. Guard with: if `1 + nifty_return <= 0`, abort with error.
3. **Stock return is -100%**: Valid case, RS = (0 / (1 + nifty_return)) - 1 = negative. Correctly handled.
4. **No stocks in batch**: Return empty list, no error.
5. **All stocks excluded**: Return all results with `is_excluded=True`, no error. Caller handles empty non-excluded list.

### Config Parameters for system_config Table

Use JSON strings for thresholds and points to keep the number of DB rows manageable:

```sql
('rs_lookback_days', '5', 'int', 'stock_selection', 3, 10, '5', 'Number of trading days for RS calculation')
('rs_exclude_threshold', '-5.0', 'float', 'stock_selection', -20.0, 0.0, '-5.0', 'RS below this % excludes stock from watchlist')
('rs_scoring_thresholds', '{"high": 5.0, "medium": 3.0, "low": 1.0}', 'json', 'stock_selection', NULL, NULL, ...)
('rs_scoring_points', '{"high": 30, "medium": 25, "low": 20, "minimal": 10}', 'json', 'stock_selection', NULL, NULL, ...)
```

### Database Schema

```sql
CREATE TABLE IF NOT EXISTS stock_selection_log (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(50) NOT NULL,
    selection_date DATE NOT NULL,
    rs_value DECIMAL(10,4),
    rs_score INTEGER NOT NULL DEFAULT 0,
    rs_rank INTEGER,
    is_excluded BOOLEAN NOT NULL DEFAULT FALSE,
    exclusion_reason VARCHAR(100),
    calculated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
CREATE INDEX idx_stock_selection_log_symbol ON stock_selection_log(symbol);
CREATE INDEX idx_stock_selection_log_date ON stock_selection_log(selection_date);
CREATE INDEX idx_stock_selection_log_symbol_date ON stock_selection_log(symbol, selection_date);
```

### Dependencies

- No external dependencies beyond existing project stack
- `system_config` table (exists, category 'stock_selection' will be new)
- `backend/models/base.py` — SQLAlchemy Base for ORM model
- Config loading pattern from `backend/core/market_regime.py` (Story 6.4)

### Previous Story Learnings (Story 6.5 / Epic 6)

- Frozen dataclasses for all config and result types — enforced immutability
- `_DB_PARAM_MAP` dict for mapping DB parameter names to field names
- `from_database()` with try/except returning defaults on error
- WARNING-level logging for missing/invalid data (not DEBUG)
- Strict inequality for boundary checks (> not >=) and test both sides
- Test for unknown DB parameters being silently ignored
- No-assertion tests are bugs — every test MUST assert something meaningful
- Log when features are disabled (F1 finding from 6.5 review)
- Use tuples for immutable defaults (not mutable lists)

### Test Baseline

- Current: 1617 tests collected
- Expected after: 1617 + ~30-40 new RS tests

### Key References

- PRD FR-3.1: Relative Strength Calculation — `_bmad-output/planning-artifacts/prd.md`
- Epics Story 7.1: `_bmad-output/planning-artifacts/epics.md` (Epic 7)
- Config pattern: `backend/core/market_regime.py` (MarketRegimeConfig.from_database)
- ORM model pattern: `backend/models/market_regime.py` (MarketRegimeLog)
- Seed file format: `database/seeds/regime_config.sql`
- Schema DDL format: `database/schemas/market_regime_log.sql`

---

## Dev Agent Record

### Implementation Plan

1. **Task 1 — RSConfig**: Created `backend/core/stock_selector.py` with frozen `RSConfig` dataclass, module-level defaults (tuples for immutable collections), `_DB_PARAM_MAP`, `defaults()` classmethod, and `from_database(session)` with JSON parsing for thresholds/points. Created `database/seeds/stock_selection_config.sql` with 4 config rows using JSON strings for thresholds/points.

2. **Task 2 — RS Calculation Engine**: Added `RSResult` frozen dataclass and `RelativeStrengthCalculator` class with: `calculate_return()` (first-to-last price), `calculate_rs()` (PRD ratio formula with ZeroDivisionError guard), `score_rs()` (strict `>` boundaries), `evaluate_stock()` (full pipeline with error handling for missing Nifty/stock data), `calculate_batch()` (sort descending, assign ranks).

3. **Task 3 — StockSelectionLog ORM**: Created `backend/models/stock_selection.py` with SQLAlchemy model and `log_rs_results()` batch insert function. Created `database/schemas/stock_selection_log.sql` with table DDL and 3 indexes.

4. **Task 4 — Regression**: Full test suite: 1669 passed, 2 skipped, 0 failures.

### Debug Log

No significant issues encountered. All tests passed on first run after implementation.

### Completion Notes

- **Tests written**: 54 new tests across 12 test classes
- **Full regression**: 1669 passed, 2 skipped, 0 failures (baseline was 1617)
- **TDD approach**: RED tests written first, then GREEN implementation
- **PRD formula used**: Ratio-based `((1 + stock_return) / (1 + nifty_return)) - 1` over Epics' subtraction formula
- **All learnings from Story 6.5 code review applied**: frozen dataclasses, tuple defaults, strict `>` boundaries, unknown DB param handling, meaningful assertions in all tests

## File List

| File | Action | Description |
|------|--------|-------------|
| `backend/core/stock_selector.py` | Created | RS calculation engine: RSConfig, RSResult, RelativeStrengthCalculator |
| `backend/models/stock_selection.py` | Created | StockSelectionLog ORM model + log_rs_results() |
| `database/schemas/stock_selection_log.sql` | Created | CREATE TABLE DDL with 3 indexes |
| `database/seeds/stock_selection_config.sql` | Created | 4 RS config parameters for system_config |
| `tests/test_stock_selector.py` | Created | 54 tests across 12 test classes |

## Code Review Findings & Fixes

| ID | Severity | Description | Fix |
|----|----------|-------------|-----|
| F1 | HIGH | `calculate_batch()` doesn't abort early for bad Nifty data — processes all stocks individually, N duplicate warnings (AC#4 violation) | Added upfront Nifty return check at top of `calculate_batch()`, single WARNING, immediate abort with error results |
| F2 | MEDIUM | `from_database()` JSON parsing not in try/except — invalid JSON crashes instead of using defaults | Wrapped per-param parsing in try/except for JSONDecodeError/ValueError/TypeError |
| F3 | MEDIUM | Tests use `caplog` but don't assert log messages (Story 6.5 learning) | Added `assert any(... in r.message ...)` assertions to both tests |
| F4 | MEDIUM | `log_rs_results()` type hint is bare `list` instead of `list[RSResult]` | Added `TYPE_CHECKING` import and proper type annotation |
| F5 | MEDIUM | No test for custom scoring config — all scoring tests use defaults | Added `test_custom_scoring_config` verifying custom thresholds/points |
| F6 | LOW | `score_rs()` creates dict from tuple on every call | Cached `_points_map` dict in `__init__` |

## Change Log

| Date | Change | Reason |
|------|--------|--------|
| 2026-03-11 | Story created and implemented | Epic 7 Story 7.1 — first story in stock selection epic |
| 2026-03-11 | Code review fixes (F1-F6) | 1 HIGH + 4 MEDIUM + 1 LOW — all 6 fixed |
