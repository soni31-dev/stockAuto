# Story 7.4: Market Cap Classification and Filter

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a watchlist builder,
I want stocks classified by market cap (Large/Mid/Small),
so that I can set concentration rules per category and block Small Cap stocks entirely from the trading watchlist to avoid illiquid, manipulable stocks.

## Acceptance Criteria

1. **Given** market cap values (in Crores) are provided for candidate stocks, **when** the market cap classifier evaluates a stock, **then** it classifies as Large Cap if market_cap > `MC_LARGE_CAP_THRESHOLD_CR` (default: ₹20,000 Cr), Mid Cap if market_cap >= `MC_MID_CAP_THRESHOLD_CR` (default: ₹5,000 Cr), or Small Cap if below the mid threshold.

2. **Given** the market cap is classified, **when** the scorer evaluates it, **then** it assigns adjustment points: Large Cap = +5 pts, Mid Cap = 0 pts, Small Cap = -100 pts (effectively blocks from final watchlist). Scoring points are configurable.

3. **Given** the `ALLOW_SMALL_CAP` flag is `false` (default), **when** a stock is classified as Small Cap, **then** it is excluded from the watchlist with reason `"SMALL_CAP_BLOCKED"` and logged with a WARNING. If `ALLOW_SMALL_CAP` is `true`, it is included with -100 pts penalty instead.

4. **Given** the market cap classifier, **when** a stock's market cap value is None, zero, or negative (data unavailable), **then** that stock is classified as `"mid_cap"` by default (safer approach per PRD FR-3.4), a WARNING is logged with reason `"MARKET_CAP_DATA_UNAVAILABLE"`, and `market_cap_cr` is stored as None.

5. **Given** the market cap configuration, **then** `MC_LARGE_CAP_THRESHOLD_CR` (float, default: 20000.0, range 10000.0-50000.0), `MC_MID_CAP_THRESHOLD_CR` (float, default: 5000.0, range 2000.0-10000.0), `MC_SCORING_POINTS` (JSON, default: {"large_cap": 5, "mid_cap": 0, "small_cap": -100}), and `MC_ALLOW_SMALL_CAP` (boolean, default: false) are stored in `system_config` table with category `'stock_selection'`.

6. **Given** the classifier processes stocks, **when** results are produced, **then** each result includes: symbol, market_cap_cr, market_cap_category (large_cap/mid_cap/small_cap), market_cap_score, is_excluded, exclusion_reason. Results are logged to the `stock_selection_log` table (new market cap columns).

7. **Given** a batch of stocks, **when** `classify_batch()` completes, **then** it returns all results (both included and excluded) so the caller can use them for downstream processing in Story 7.5.

8. **Given** the market cap data, **when** classification results include Mid Cap stocks, **then** the result object includes a `confidence_threshold_adjustment` field set to +5 (from FR-0.3.3) for downstream confidence threshold enforcement. Large Cap = 0, Small Cap = 0 (blocked anyway).

9. **Given** the market cap data, **when** classification results include Mid Cap stocks, **then** the result object includes a `position_size_pct` field: Large Cap = 100, Mid Cap = 80, Small Cap = 0 (blocked). This is informational for downstream risk management in Story 7.5.

## Tasks / Subtasks

- [x] Task 1: Create MarketCapConfig frozen dataclass with database loading (AC: #5)
  - [x]1.1 Add module-level defaults to `backend/core/stock_selector.py`: `DEFAULT_MC_LARGE_CAP_THRESHOLD_CR = 20000.0`, `DEFAULT_MC_MID_CAP_THRESHOLD_CR = 5000.0`, `DEFAULT_MC_SCORING_POINTS`, `DEFAULT_MC_ALLOW_SMALL_CAP = False`
  - [x]1.2 Add `_MC_DB_PARAM_MAP` dict for mapping DB parameter names to field names
  - [x]1.3 Add `MarketCapConfig` frozen dataclass with fields: `large_cap_threshold_cr: float`, `mid_cap_threshold_cr: float`, `scoring_points: tuple[tuple[str, int], ...]`, `allow_small_cap: bool`
  - [x]1.4 Add `defaults()` classmethod and `from_database(session)` classmethod loading from `system_config` WHERE category = 'stock_selection' AND parameter_name LIKE 'mc_%'
  - [x]1.5 Create `database/seeds/market_cap_config.sql` with 4 config parameters
  - [x]1.6 Write unit tests for MarketCapConfig (defaults, frozen, from_database success/error/partial/empty/invalid JSON)

- [x] Task 2: Implement Market Cap classification and scoring engine (AC: #1, #2, #3, #4, #7, #8, #9)
  - [x]2.1 Add `MarketCapResult` frozen dataclass with fields: `symbol: str`, `market_cap_cr: float | None`, `market_cap_category: str`, `market_cap_score: int`, `confidence_threshold_adjustment: int`, `position_size_pct: int`, `is_excluded: bool`, `exclusion_reason: str | None`
  - [x]2.2 Add `MarketCapClassifier.__init__(config: MarketCapConfig | None = None)` — store config, no external dependencies needed
  - [x]2.3 Implement `classify_stock(symbol: str, market_cap_cr: float | None) -> MarketCapResult` — validate data, classify by thresholds, score, check small cap exclusion, set confidence/position fields
  - [x]2.4 Implement `classify_batch(stock_data: dict[str, float | None]) -> list[MarketCapResult]` — process all stocks, per-stock error handling
  - [x]2.5 Write unit tests: classification correctness, scoring, small cap blocking, allow_small_cap override, batch processing, error handling (None/zero/negative market cap), boundary values at thresholds

- [x] Task 3: Extend StockSelectionLog ORM model with market cap columns (AC: #6)
  - [x]3.1 Add columns to `StockSelectionLog` in `backend/models/stock_selection.py`: `market_cap_cr` (Numeric(14,2), nullable), `market_cap_category` (String(20), nullable), `market_cap_score` (Integer, default 0)
  - [x]3.2 Create migration DDL `database/schemas/migrations/007_add_market_cap_columns.sql`
  - [x]3.3 Update `database/schemas/stock_selection_log.sql` CREATE TABLE DDL with new columns
  - [x]3.4 Add `log_market_cap_results(session, results: list[MarketCapResult], selection_date: date)` function with batch-fetch upsert pattern (same as `log_atr_volatility_results`)
  - [x]3.5 Write unit tests for model changes and log_market_cap_results

- [x] Task 4: Verify all existing tests still pass (AC: all)
  - [x]4.1 Run full test suite — verify 1768+ tests pass with 0 failures
  - [x]4.2 Verify Story 7.1 RS tests, Story 7.2 liquidity tests, and Story 7.3 ATR volatility tests still pass unchanged

## Dev Notes

### Architecture & Patterns

- **File location**: Add to `backend/core/stock_selector.py` — same file as RS engine, Liquidity filter, and ATR volatility filter. Each stock selection criterion has its own Config + Result + Classifier/Filter class in this file.
- **Pure classification engine**: `MarketCapClassifier` does NOT fetch data. It receives pre-computed market cap values as `dict[str, float | None]` (symbol -> market_cap_cr in Crores). Data fetching (NSE Bhav Copy or nsefin) is Story 7.5 scope.
- **No scheduler/cron**: Weekly refresh timing (Monday 9:00 AM) is Story 7.5 scope.
- **No API endpoint**: The `GET /api/v1/watchlist` endpoint is Story 7.5 scope.
- **Follows Story 7.1/7.2/7.3 patterns exactly**: Frozen dataclasses, `_DB_PARAM_MAP`, `defaults()`/`from_database()` classmethods, WARNING-level logging, per-stock error handling, batch-fetch upsert for logging.

### PRD FR-3.4 Key Requirements

**Classification Thresholds:**
- Large Cap: > ₹20,000 Cr → +5 pts, full position (100%), confidence threshold 70 (no adjustment)
- Mid Cap: ₹5,000 - ₹20,000 Cr → 0 pts, reduced position (80%), confidence threshold +5 adjustment (75)
- Small Cap: < ₹5,000 Cr → BLOCKED (default), -100 pts if allowed

**Error Handling (from PRD):**
- Market cap data unavailable: Default to Mid Cap (safer approach), log WARNING
- Small Cap detected: Remove automatically (if ALLOW_SMALL_CAP = false), log "SMALL_CAP_BLOCKED"
- All stocks classified as Small Cap: This is a caller concern (Story 7.5) — classifier just returns results

**Data Source (Story 7.5 scope — NOT this story):**
- NSE Bhav Copy CSV: `Market_Cap = Close_Price × Total_Outstanding_Shares`
- Alternative: nsefin Python package
- Refresh: Weekly (Monday 9:00 AM), cache for week
- Fallback: Last week's data if current unavailable

### Scoring Table

| Category | Threshold | Score Adjustment | Confidence Adj | Position Size |
|----------|-----------|-----------------|----------------|---------------|
| Large Cap | > ₹20,000 Cr | +5 pts | 0 (baseline 70) | 100% |
| Mid Cap | ₹5,000 - ₹20,000 Cr | 0 pts | +5 (threshold 75) | 80% |
| Small Cap | < ₹5,000 Cr | -100 pts (blocked) | N/A | 0% (blocked) |

### Boundary Rules

- **Large Cap threshold**: Strict `>` — market cap exactly at ₹20,000 Cr is Mid Cap (not Large Cap). Follows project convention from Stories 7.1-7.3 where value at threshold goes to LOWER bucket.
- **Mid Cap threshold**: `>=` for mid threshold — market cap exactly at ₹5,000 Cr IS Mid Cap (not Small Cap).
- **Small Cap**: market cap strictly `<` mid threshold.

### Input Data Format

```python
# stock_data: dict mapping symbol -> market_cap_cr (in Crores, or None if unavailable)
stock_data = {
    "RELIANCE": 1650000.0,    # ₹16.5 lakh Cr → Large Cap
    "POLYCAB": 75000.0,       # ₹75,000 Cr → Large Cap
    "BRIGADE": 15000.0,       # ₹15,000 Cr → Mid Cap
    "UNKNOWN": None,          # Data unavailable → default Mid Cap
    "SMALLFIRM": 2000.0,      # ₹2,000 Cr → Small Cap (blocked)
}
```

### Edge Cases

1. **None market cap**: Classify as Mid Cap (default safer approach per PRD), log WARNING "MARKET_CAP_DATA_UNAVAILABLE". Score = 0 pts, not excluded.
2. **Zero or negative market cap**: Same as None — classify as Mid Cap, log WARNING.
3. **Market cap exactly at Large threshold (₹20,000 Cr)**: Classified as Mid Cap (strict `>` for Large).
4. **Market cap exactly at Mid threshold (₹5,000 Cr)**: Classified as Mid Cap (inclusive `>=`).
5. **ALLOW_SMALL_CAP = true**: Small Cap stocks are NOT excluded but get -100 pts penalty (effectively ranks last).
6. **ALLOW_SMALL_CAP = false (default)**: Small Cap stocks ARE excluded with reason "SMALL_CAP_BLOCKED".
7. **Empty stock_data dict**: Return empty list, no error.
8. **Single stock in batch**: Works normally.
9. **All stocks Small Cap**: Return all as excluded (if ALLOW_SMALL_CAP false) — caller (Story 7.5) handles alerting.
10. **Very large market cap** (e.g., ₹16.5 lakh Cr for Reliance): Still Large Cap, no upper limit.

### Config Parameters for system_config Table

```sql
('mc_large_cap_threshold_cr', '20000.0', 'float', 'stock_selection', 10000.0, 50000.0, '20000.0', 'Market cap threshold for Large Cap classification (in Crores)')
('mc_mid_cap_threshold_cr', '5000.0', 'float', 'stock_selection', 2000.0, 10000.0, '5000.0', 'Market cap threshold for Mid Cap classification (in Crores)')
('mc_scoring_points', '{"large_cap": 5, "mid_cap": 0, "small_cap": -100}', 'json', 'stock_selection', NULL, NULL, '{"large_cap": 5, "mid_cap": 0, "small_cap": -100}', 'Market cap scoring adjustment points per category')
('mc_allow_small_cap', 'false', 'boolean', 'stock_selection', NULL, NULL, 'false', 'Allow Small Cap stocks in watchlist (NOT recommended)')
```

### Database Schema Changes

**ALTER TABLE** (migration for existing installs):
```sql
ALTER TABLE stock_selection_log ADD COLUMN IF NOT EXISTS market_cap_cr DECIMAL(14,2);
ALTER TABLE stock_selection_log ADD COLUMN IF NOT EXISTS market_cap_category VARCHAR(20);
ALTER TABLE stock_selection_log ADD COLUMN IF NOT EXISTS market_cap_score INTEGER NOT NULL DEFAULT 0;
```

**Updated CREATE TABLE** (for fresh installs — update `database/schemas/stock_selection_log.sql`):
- Add `market_cap_cr DECIMAL(14,2)` after `atr_volatility_score`
- Add `market_cap_category VARCHAR(20)` after `market_cap_cr`
- Add `market_cap_score INTEGER NOT NULL DEFAULT 0` after `market_cap_category`

### log_market_cap_results Strategy

Follow the `log_atr_volatility_results()` pattern from Story 7.3:
- Batch-fetch existing rows with single `IN` query
- Build `existing_map` dict
- Update existing rows with all market cap fields (market_cap_cr, market_cap_category, market_cap_score, is_excluded, exclusion_reason)
- Insert new rows if no RS/liquidity/ATR row exists

```python
def log_market_cap_results(session, results: list[MarketCapResult], selection_date: date) -> None:
    symbols = [r.symbol for r in results]
    existing_rows = session.query(StockSelectionLog).filter(
        StockSelectionLog.selection_date == selection_date,
        StockSelectionLog.symbol.in_(symbols),
    ).all() if symbols else []
    existing_map = {row.symbol: row for row in existing_rows}

    for result in results:
        existing = existing_map.get(result.symbol)
        if existing:
            existing.market_cap_cr = result.market_cap_cr
            existing.market_cap_category = result.market_cap_category
            existing.market_cap_score = result.market_cap_score
            existing.is_excluded = result.is_excluded
            existing.exclusion_reason = result.exclusion_reason
        else:
            record = StockSelectionLog(
                symbol=result.symbol, selection_date=selection_date,
                market_cap_cr=result.market_cap_cr,
                market_cap_category=result.market_cap_category,
                market_cap_score=result.market_cap_score,
                is_excluded=result.is_excluded,
                exclusion_reason=result.exclusion_reason,
            )
            session.add(record)
```

### Dependencies

- No new external dependencies beyond existing project stack
- `system_config` table (exists, category 'stock_selection' already has RS + liquidity + ATR params)
- `backend/models/base.py` — SQLAlchemy Base for ORM model
- `backend/core/stock_selector.py` — Extend existing file (Story 7.1 + 7.2 + 7.3 output)
- `backend/models/stock_selection.py` — Extend existing model (Story 7.1 + 7.2 + 7.3 output)
- `database/schemas/stock_selection_log.sql` — Existing schema to extend

### Previous Story Intelligence (Story 7.3)

- **Frozen dataclasses**: Use `@dataclass(frozen=True)` for all Config and Result types
- **Tuple defaults**: Use tuples (not lists) for mutable-looking defaults to enforce immutability
- **`_DB_PARAM_MAP`**: Map DB parameter names to class field names for clean loading
- **`from_database()` pattern**: try/except returning defaults on error, per-param parsing with individual try/except for JSON
- **Strict `>` boundaries**: Threshold at value goes to LOWER bucket (project convention)
- **Per-stock error handling**: In batch processing, bad stock data skips that stock with WARNING, continues with rest
- **Batch-fetch upsert**: Uses single `IN` query + `existing_map` dict (F4 fix from 7.2 review)
- **Update all fields**: Update path must set `is_excluded` and `exclusion_reason` too (F2 fix from 7.2 review)
- **No assert in production**: Use defensive guards instead of `assert` (F3 fix from 7.2 review)
- **Test patterns**: caplog assertions for WARNING messages, boundary tests on both sides, custom config tests, empty/partial DB result tests
- **Test count baseline**: 1768 passed (after Story 7.3 + code review fixes)

### Git Intelligence

Recent commits show Stories 3.6 through 7.2 were implemented in a batch commit (`ff619ee`), followed by Story 7.3 implementation (uncommitted). The codebase follows:
- Single commit per story (after code review)
- Convention: `feat: Story X.Y - Title`
- All stock selection code centralized in `backend/core/stock_selector.py`
- Tests in separate files per criterion (e.g., `tests/test_atr_volatility_filter.py`)

### Project Structure Notes

- All stock selection code lives in `backend/core/stock_selector.py` — single file for the selection engine
- ORM models in `backend/models/stock_selection.py`
- Schema DDL in `database/schemas/stock_selection_log.sql`
- Migrations in `database/schemas/migrations/`
- Config seeds in `database/seeds/` (one file per config domain)
- Tests: create new `tests/test_market_cap_classifier.py` (keep test files focused per criterion)

### References

- [Source: _bmad-output/planning-artifacts/prd.md#FR-3.4] Market Cap Classification & Filter requirements (lines 1893-1924)
- [Source: _bmad-output/planning-artifacts/prd.md#FR-3.5] Final Watchlist Scoring references market cap adjustment (lines 1927-1953)
- [Source: _bmad-output/planning-artifacts/prd.md#FR-0.3.3] Confidence threshold +5 for Mid Cap (line 1157)
- [Source: _bmad-output/planning-artifacts/epics.md#Epic-7#Story-7.4] Epic story definition (lines 1206-1220)
- [Source: _bmad-output/implementation-artifacts/7-3-atr-volatility-filter-minimum-daily-range.md] Previous story patterns and learnings
- [Source: backend/core/stock_selector.py] Existing RS + Liquidity + ATR engine code to extend
- [Source: backend/models/stock_selection.py] Existing ORM model to extend
- [Source: database/schemas/stock_selection_log.sql] Existing schema to extend
- [Source: database/seeds/atr_vol_config.sql] Reference for seed file format

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Implementation Plan

1. **Task 1 — MarketCapConfig**: Added `MarketCapConfig` frozen dataclass to `backend/core/stock_selector.py` with 4 module-level defaults, `_MC_DB_PARAM_MAP`, `defaults()` classmethod, and `from_database(session)` with JSON parsing and boolean handling. Created `database/seeds/market_cap_config.sql` with 4 config rows.

2. **Task 2 — MarketCapClassifier Engine**: Added `MarketCapResult` frozen dataclass (8 fields including confidence_threshold_adjustment and position_size_pct metadata) and `MarketCapClassifier` class. Classification uses strict `>` for Large Cap threshold, inclusive `>=` for Mid Cap threshold. Small Cap blocked by default via `ALLOW_SMALL_CAP` flag. Missing/invalid data defaults to mid_cap (safer per PRD FR-3.4). Per-stock error handling in batch processing.

3. **Task 3 — StockSelectionLog Extension**: Added `market_cap_cr` (Numeric(14,2)), `market_cap_category` (String(20)), and `market_cap_score` (Integer) columns to ORM model. Created migration DDL `007_add_market_cap_columns.sql`. Updated `stock_selection_log.sql` for fresh installs. Added `log_market_cap_results()` with batch-fetch upsert pattern.

4. **Task 4 — Regression**: Full test suite: 1819 passed, 2 skipped, 0 failures.

### Debug Log References

No issues encountered. All tests passed on first run (after fixing one test that expected Python-side default=0 from SQLAlchemy, which only applies at DB INSERT level).

### Completion Notes List

- **Tests written**: 53 new tests across 9 test classes in `tests/test_market_cap_classifier.py`
- **Full regression**: 1821 passed, 2 skipped, 0 failures (baseline 1768 + 53 new)
- **Classification thresholds**: Large Cap > ₹20,000 Cr, Mid Cap >= ₹5,000 Cr, Small Cap < ₹5,000 Cr
- **Scoring**: Large Cap +5 pts, Mid Cap 0 pts, Small Cap -100 pts (effectively blocks)
- **Metadata fields**: confidence_threshold_adjustment (Mid Cap +5) and position_size_pct (Large 100%, Mid 80%, Small 0%)
- **ALLOW_SMALL_CAP**: Boolean config (default false), when true allows Small Cap but still penalizes -100 pts
- **Error handling**: None/zero/negative market_cap_cr defaults to mid_cap classification per PRD FR-3.4
- **Boundary convention**: Strict `>` for Large threshold, inclusive `>=` for Mid threshold (project convention)
- **All previous story learnings applied**: batch-fetch upsert (F4), update all fields (F2), no assert (F3), per-stock try/except in batch

### File List

| File | Action | Description |
|------|--------|-------------|
| `backend/core/stock_selector.py` | Modified | Added MarketCapConfig, MarketCapResult, MarketCapClassifier classes + module defaults + _MC_DB_PARAM_MAP + _MC_CATEGORY_METADATA |
| `backend/models/stock_selection.py` | Modified | Added market_cap_cr, market_cap_category, market_cap_score columns + log_market_cap_results() function |
| `database/schemas/stock_selection_log.sql` | Modified | Added market cap columns to CREATE TABLE DDL |
| `database/schemas/migrations/007_add_market_cap_columns.sql` | Created | ALTER TABLE migration for existing installs |
| `database/seeds/market_cap_config.sql` | Created | 4 market cap config parameters for system_config |
| `tests/test_market_cap_classifier.py` | Created | 53 tests across 9 test classes |

## Change Log

| Date | Change | Reason |
|------|--------|--------|
| 2026-03-11 | Story implemented | Epic 7 Story 7.4 — Market Cap Classification and Filter |
| 2026-03-11 | Code review fixes (F1-F3) | F1: Added NULL check + AttributeError handling for boolean param in from_database(). F2: Added WARNING log when Small Cap stock is blocked per PRD FR-3.4. F3: Added test_batch_unexpected_exception_continues + test_null_boolean_value_uses_default. Tests: 1821 passed. |
| 2026-03-11 | Code review fixes (F4-F6) | F4: Removed unnecessary sorted() in from_database() scoring_points parsing — market cap uses dict lookup, not threshold scan. F5: Cleaned up unused PropertyMock import in test file. F6: Changed _MC_CATEGORY_METADATA from plain dict to MappingProxyType for immutability consistency. Full regression: 1821 passed, 2 skipped, 0 failures. |
