# Story 7.5: Final Watchlist Scoring and Daily Selection

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a watchlist builder,
I want the top 20 stocks selected daily based on composite scoring,
so that the system trades only the best candidates each day by combining Relative Strength, Liquidity, ATR Volatility, and Market Cap scores into a ranked watchlist.

## Acceptance Criteria

1. **Given** all four filter engines (RS, Liquidity, ATR%, Market Cap) have produced results for the day's candidate stocks, **when** the watchlist scorer combines them, **then** it calculates a composite score per stock: `Composite_Score = RS_points + Liquidity_points + ATR_volatility_points + MarketCap_adjustment` (simple addition — the point allocations already encode the relative weights: RS max 30, Liquidity max 15, ATR max 15, MarketCap +5/-100).

2. **Given** the composite scores are calculated, **when** the scorer filters the results, **then** any stock marked `is_excluded=True` by ANY of the four engines is removed from the watchlist candidates. Only non-excluded stocks proceed to ranking.

3. **Given** filtered stocks remain, **when** the scorer applies the minimum score threshold, **then** stocks with `composite_score < WATCHLIST_MIN_SCORE` (default: 25, configurable) are excluded from the final watchlist with reason `"SCORE_BELOW_THRESHOLD"` and logged with a WARNING.

4. **Given** qualifying stocks exist, **when** the scorer ranks them, **then** stocks are sorted by composite_score descending. The top `WATCHLIST_FINAL_SIZE` (default: 20, configurable) stocks are selected. Rank 1 = highest composite score. Ties are broken by RS score descending, then by symbol alphabetically.

5. **Given** the final watchlist is determined, **when** the results are persisted, **then** they are stored in the `daily_watchlist` table with: selection_date, symbol, rs_score, liquidity_score, atr_volatility_score, market_cap_score, market_cap_category, confidence_threshold_adjustment, position_size_pct, composite_score, rank. Previous day's entries are NOT deleted (historical data preserved). Each day creates new rows.

6. **Given** the daily_watchlist table, **when** queried for the active watchlist, **then** the active watchlist is the set of rows matching the latest `selection_date` with `is_active=TRUE`. A UNIQUE constraint on `(selection_date, symbol)` prevents duplicate entries.

7. **Given** the watchlist is finalized, **when** the Telegram alert is triggered, **then** a formatted message is sent with: date, total stocks selected, top 5 stocks highlighted (symbol + composite score + market cap category), and the composite score range (min-max). The alert uses the existing `NotificationManager.send_alert()` infrastructure.

8. **Given** zero stocks qualify after filtering and minimum score threshold, **when** the scorer completes, **then** it logs an ERROR, returns an empty watchlist, and the formatted alert message indicates "No stocks qualified for today's watchlist". The orchestrator (future story) is responsible for fallback to previous day's watchlist.

9. **Given** the watchlist scoring configuration, **then** `WATCHLIST_FINAL_SIZE` (int, default: 20, range 10-50), `WATCHLIST_MIN_SCORE` (int, default: 25, range 0-60) are stored in `system_config` table with category `'stock_selection'`.

## Tasks / Subtasks

- [x] Task 1: Create WatchlistScoringConfig frozen dataclass with database loading (AC: #9)
  - [x] 1.1 Add module-level defaults to `backend/core/stock_selector.py`: `DEFAULT_WS_FINAL_SIZE = 20`, `DEFAULT_WS_MIN_SCORE = 25`
  - [x] 1.2 Add `_WS_DB_PARAM_MAP` dict: `{"ws_final_size": "final_size", "ws_min_score": "min_score"}`
  - [x] 1.3 Add `WatchlistScoringConfig` frozen dataclass with fields: `final_size: int`, `min_score: int`
  - [x] 1.4 Add `defaults()` classmethod and `from_database(session)` classmethod loading from `system_config` WHERE category = 'stock_selection' AND parameter_name LIKE 'ws_%'
  - [x] 1.5 Create `database/seeds/watchlist_scoring_config.sql` with 2 config parameters
  - [x] 1.6 Write unit tests for WatchlistScoringConfig (defaults, frozen, from_database success/error/partial/empty)

- [x] Task 2: Create WatchlistEntry dataclass and WatchlistScorer engine (AC: #1, #2, #3, #4, #8)
  - [x] 2.1 Add `WatchlistEntry` frozen dataclass with fields: `symbol: str`, `rs_score: int`, `liquidity_score: int`, `atr_volatility_score: int`, `market_cap_score: int`, `market_cap_category: str`, `confidence_threshold_adjustment: int`, `position_size_pct: int`, `composite_score: int`, `rank: int`
  - [x] 2.2 Add `WatchlistScorer.__init__(config: WatchlistScoringConfig | None = None)` — store config
  - [x] 2.3 Implement `score_and_rank(rs_results, liquidity_results, atr_results, market_cap_results) -> list[WatchlistEntry]`:
    - Merge all results by symbol (inner join — stock must appear in all 4 lists)
    - Filter out any stock with is_excluded=True from ANY engine
    - Calculate composite_score per stock
    - Filter by min_score threshold (log WARNING for each excluded)
    - Sort by composite_score desc, tie-break by rs_score desc then symbol asc
    - Select top N (final_size)
    - Assign rank (1-based)
  - [x] 2.4 Write unit tests: composite scoring correctness, exclusion filtering, minimum score filtering, ranking with tie-breaking, empty inputs, partial inputs (stock in some engines but not all), top N selection

- [x] Task 3: Create DailyWatchlist ORM model + database schema (AC: #5, #6)
  - [x] 3.1 Create `backend/models/watchlist.py` with `DailyWatchlist` ORM model (columns: id, selection_date, symbol, rs_score, liquidity_score, atr_volatility_score, market_cap_score, market_cap_category, confidence_threshold_adjustment, position_size_pct, composite_score, rank, is_active, created_at)
  - [x] 3.2 Create `database/schemas/daily_watchlist.sql` DDL with UNIQUE(selection_date, symbol) constraint and indexes
  - [x] 3.3 Create `database/schemas/migrations/008_create_daily_watchlist.sql` (CREATE TABLE IF NOT EXISTS)
  - [x] 3.4 Add `save_daily_watchlist(session, entries: list[WatchlistEntry], selection_date: date) -> None` function — INSERT new day's entries (no delete of old days), handle UNIQUE constraint via ON CONFLICT or check-then-insert
  - [x] 3.5 Write unit tests for DailyWatchlist model and save function

- [x] Task 4: Telegram watchlist alert formatter (AC: #7, #8)
  - [x] 4.1 Add `format_watchlist_alert(entries: list[WatchlistEntry], selection_date: date) -> str` function in `backend/core/stock_selector.py` — formats the Telegram message with date, total count, top 5 highlighted, score range
  - [x] 4.2 Handle empty watchlist case (returns "No stocks qualified" message)
  - [x] 4.3 Write unit tests for alert formatting (normal, empty, single stock, exactly 5 stocks)

- [x] Task 5: Config seed SQL + verify full regression (AC: all)
  - [x] 5.1 Create `database/seeds/watchlist_scoring_config.sql`
  - [x] 5.2 Run full test suite — verify 1821+ tests pass with 0 failures
  - [x] 5.3 Verify Stories 7.1-7.4 tests still pass unchanged

## Dev Notes

### Architecture & Patterns

- **Scoring logic location**: Add `WatchlistScoringConfig`, `WatchlistEntry`, `WatchlistScorer`, and `format_watchlist_alert()` to `backend/core/stock_selector.py` — same file as all other stock selection engines. This keeps the scoring engine alongside the engines it consumes.
- **ORM model location**: Create NEW file `backend/models/watchlist.py` — the architecture specifies this file for the `daily_watchlist` table. Do NOT add to `stock_selection.py` (that's for `stock_selection_log` only).
- **Pure scoring engine**: `WatchlistScorer` does NOT fetch data, does NOT call engines, does NOT interact with the database, does NOT send alerts. It takes pre-computed results from the 4 engines and returns scored/ranked entries. The orchestrator (future `backend/services/watchlist_builder.py`) handles coordination.
- **No scheduler/cron**: The "generate at 9:10 AM" and "lock for the day" timing is orchestrator scope (future story/Epic 14+). This story creates the scoring engine and storage.
- **No manual override**: The `WATCHLIST_MANUAL_OVERRIDE_ENABLED` parameter from the PRD is an API/dashboard feature (Epic 14 scope). This story does NOT implement override logic.
- **Follows Stories 7.1-7.4 patterns exactly**: Frozen dataclasses, `_DB_PARAM_MAP`, `defaults()`/`from_database()` classmethods, WARNING-level logging.

### PRD FR-3.5 Key Requirements

**Composite Score Formula (from PRD):**
```
Composite_Score = RS_points + Liquidity_points + ATR_points + MarketCap_adjustment
```

This is simple addition, NOT weighted percentages. The individual point allocations already encode the relative importance:
- RS: 0-30 points (~46% of max 65) — aligns with PRD "40% weight"
- Liquidity: 0-15 points (~23%) — aligns with PRD "30% weight"
- ATR: 0-15 points (~23%) — aligns with PRD "20% weight"
- Market Cap: -100 to +5 (~8%) — aligns with PRD "10% weight"
- **Max possible score**: 30 + 15 + 15 + 5 = **65 points**

**Selection Criteria:**
- Minimum score: 25 points (configurable, ~38% of max — reasonable for decent stocks)
- Final size: 20 stocks (configurable)
- Stocks excluded by ANY engine are NOT eligible regardless of score

**Score Distribution (realistic expectations):**
| Stock Quality | RS | Liquidity | ATR | MarketCap | Total |
|--------------|-----|-----------|-----|-----------|-------|
| Top performer | 30 | 15 | 15 | +5 | 65 |
| Strong stock | 25 | 15 | 10 | +5 | 55 |
| Average stock | 20 | 10 | 10 | 0 | 40 |
| Weak stock | 10 | 10 | 5 | 0 | 25 |

**Error Handling (from PRD):**
- Zero qualifying stocks: Log ERROR, return empty list, alert message says "No stocks qualified"
- Previous day fallback: NOT this story's scope — orchestrator handles it
- All stocks excluded: Same as zero qualifying stocks

### Merge Strategy (score_and_rank)

The scorer receives 4 lists of results from independent engines. It must merge by symbol:

```python
# Build per-symbol lookup from each engine
rs_map = {r.symbol: r for r in rs_results}
liq_map = {r.symbol: r for r in liquidity_results}
atr_map = {r.symbol: r for r in atr_results}
mc_map = {r.symbol: r for r in market_cap_results}

# Inner join: only stocks present in ALL 4 engines
all_symbols = set(rs_map) & set(liq_map) & set(atr_map) & set(mc_map)

# Filter excluded stocks (ANY engine's is_excluded=True removes the stock)
for symbol in all_symbols:
    if any(m[symbol].is_excluded for m in [rs_map, liq_map, atr_map, mc_map]):
        continue  # Skip excluded
    # ... calculate composite score
```

**Important**: Use inner join (intersection), not union. A stock missing from any engine is silently skipped — no error, no warning. This handles partial data gracefully.

### Tie-Breaking Rules

When two stocks have the same composite_score:
1. Higher `rs_score` wins (RS is the primary ranking signal)
2. If still tied, alphabetical `symbol` ascending (deterministic ordering)

Implementation: `sorted(entries, key=lambda e: (-e.composite_score, -e.rs_score, e.symbol))`

### daily_watchlist Table Schema

```sql
CREATE TABLE IF NOT EXISTS daily_watchlist (
    id SERIAL PRIMARY KEY,
    selection_date DATE NOT NULL,
    symbol VARCHAR(50) NOT NULL,
    rs_score INTEGER NOT NULL DEFAULT 0,
    liquidity_score INTEGER NOT NULL DEFAULT 0,
    atr_volatility_score INTEGER NOT NULL DEFAULT 0,
    market_cap_score INTEGER NOT NULL DEFAULT 0,
    market_cap_category VARCHAR(20),
    confidence_threshold_adjustment INTEGER NOT NULL DEFAULT 0,
    position_size_pct INTEGER NOT NULL DEFAULT 100,
    composite_score INTEGER NOT NULL DEFAULT 0,
    rank INTEGER NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(selection_date, symbol)
);
CREATE INDEX idx_daily_watchlist_date ON daily_watchlist(selection_date);
CREATE INDEX idx_daily_watchlist_symbol ON daily_watchlist(symbol);
CREATE INDEX idx_daily_watchlist_active ON daily_watchlist(selection_date, is_active);
```

**Key design decisions:**
- `UNIQUE(selection_date, symbol)` prevents duplicate entries per day
- `is_active` flag defaults TRUE — for future manual override support (can deactivate stocks)
- `confidence_threshold_adjustment` and `position_size_pct` carried from MarketCapResult — downstream trading pipeline needs these
- Previous days' entries are preserved (historical data) — no DELETE on new day

### save_daily_watchlist() Strategy

Do NOT follow the batch-fetch upsert pattern from log_*_results. This function handles a DIFFERENT table with DIFFERENT semantics:

```python
def save_daily_watchlist(session, entries: list[WatchlistEntry], selection_date: date) -> None:
    """Save daily watchlist entries. Each day creates new rows (no delete of old days)."""
    for entry in entries:
        record = DailyWatchlist(
            selection_date=selection_date,
            symbol=entry.symbol,
            rs_score=entry.rs_score,
            liquidity_score=entry.liquidity_score,
            atr_volatility_score=entry.atr_volatility_score,
            market_cap_score=entry.market_cap_score,
            market_cap_category=entry.market_cap_category,
            confidence_threshold_adjustment=entry.confidence_threshold_adjustment,
            position_size_pct=entry.position_size_pct,
            composite_score=entry.composite_score,
            rank=entry.rank,
        )
        session.add(record)
```

If re-running on the same day (idempotency), the UNIQUE constraint will raise IntegrityError. Handle this in the caller/orchestrator, NOT in the scorer. The scorer is a pure engine.

**Alternative**: Use `INSERT ... ON CONFLICT (selection_date, symbol) DO UPDATE SET ...` at the SQL level, but since this is ORM-based, keep it simple: check if entries exist for this date, delete old ones for the same date if re-running, then insert fresh. But simpler: just INSERT. The orchestrator should not call this twice per day.

### Telegram Alert Format

```
📊 Daily Watchlist — 2026-03-11

Selected: 20 stocks | Score range: 35-65

🏆 Top 5:
1. RELIANCE — 65 pts (Large Cap)
2. HDFCBANK — 60 pts (Large Cap)
3. INFY — 58 pts (Large Cap)
4. BRIGADE — 55 pts (Mid Cap)
5. POLYCAB — 52 pts (Large Cap)

Full watchlist loaded for trading.
```

Empty watchlist:
```
⚠️ Daily Watchlist — 2026-03-11

No stocks qualified for today's watchlist.
All candidates were excluded or scored below threshold (25).
```

### Config Parameters for system_config Table

```sql
('ws_final_size', '20', 'integer', 'stock_selection', 10, 50, '20', 'Maximum number of stocks in daily watchlist')
('ws_min_score', '25', 'integer', 'stock_selection', 0, 60, '25', 'Minimum composite score to include in watchlist')
```

### Input Data Types (from Stories 7.1-7.4)

The scorer receives these result types from the 4 engines:

| Engine | Result Type | Key Fields Used |
|--------|------------|-----------------|
| Story 7.1 RS | `RSResult` | `symbol`, `rs_score`, `is_excluded`, `exclusion_reason` |
| Story 7.2 Liquidity | `LiquidityResult` | `symbol`, `liquidity_score`, `is_excluded`, `exclusion_reason` |
| Story 7.3 ATR | `ATRVolatilityResult` | `symbol`, `atr_volatility_score`, `is_excluded`, `exclusion_reason` |
| Story 7.4 Market Cap | `MarketCapResult` | `symbol`, `market_cap_score`, `market_cap_category`, `confidence_threshold_adjustment`, `position_size_pct`, `is_excluded`, `exclusion_reason` |

### Edge Cases

1. **Empty results from any engine**: If ANY engine returns empty list, the intersection is empty → empty watchlist → log ERROR, return empty.
2. **Stock in 3 engines but not 4th**: Silently skipped (inner join). No error, no warning.
3. **All stocks excluded**: Empty watchlist after filtering → same as zero qualifying.
4. **Fewer qualifying stocks than final_size**: Return all qualifying stocks (e.g., 12 stocks if only 12 qualify for size=20).
5. **Exactly final_size stocks**: All selected, no truncation.
6. **All stocks below min_score**: Empty watchlist → log ERROR.
7. **Tie in composite score**: RS score breaks tie, then symbol alphabetically.
8. **Negative composite score**: Possible if market cap score is negative and other scores are low. Filtered by min_score threshold.
9. **Re-running on same day**: UNIQUE constraint prevents duplicate entries. Caller handles retry logic.
10. **Single stock in all engines**: Works normally, rank = 1.

### Dependencies

- No new external dependencies beyond existing project stack
- `system_config` table (exists, category 'stock_selection')
- `backend/core/stock_selector.py` — Extend existing file (Stories 7.1-7.4 output). Import all 4 Result types.
- `backend/models/base.py` — SQLAlchemy Base for new ORM model
- `backend/services/notification.py` — Existing TelegramAlerter (NOT modified, just referenced for integration context)
- Tests: Create new `tests/test_watchlist_scorer.py`

### Previous Story Intelligence (Stories 7.1-7.4)

- **Frozen dataclasses**: Use `@dataclass(frozen=True)` for all Config and Result types
- **Tuple defaults**: Use tuples (not lists) for mutable-looking defaults
- **`_DB_PARAM_MAP`**: Map DB parameter names to class field names for clean loading
- **`from_database()` pattern**: try/except returning defaults on error, per-param parsing with individual try/except
- **Strict `>` boundaries**: Threshold at value goes to LOWER bucket (project convention)
- **Per-stock error handling**: In batch processing, bad data skips that stock with WARNING
- **Batch-fetch upsert**: Previous stories used this for stock_selection_log. daily_watchlist uses simple INSERT (different table, different semantics).
- **Update all fields**: When updating existing rows, set ALL fields including is_excluded and exclusion_reason
- **No assert in production**: Use defensive guards
- **Test patterns**: caplog for WARNING/ERROR messages, boundary tests, custom config, empty/partial tests
- **Test count baseline**: 1821 passed, 2 skipped after Story 7.4 + code review
- **Code review findings applied**: NULL-safe boolean (F1), WARNING logs (F2), batch exception test (F3), no unnecessary sort (F4), clean imports (F5), MappingProxyType for immutable dicts (F6)

### Git Intelligence

Recent commits show Stories 3.6-7.2 in batch commit, followed by individual stories. Convention:
- Single commit per story (after code review)
- Format: `feat: Story X.Y - Title`
- All stock selection code centralized in `backend/core/stock_selector.py`
- Tests in separate files per criterion (e.g., `tests/test_watchlist_scorer.py`)

### Project Structure Notes

| File | Action | Purpose |
|------|--------|---------|
| `backend/core/stock_selector.py` | Modify | Add WatchlistScoringConfig, WatchlistEntry, WatchlistScorer, format_watchlist_alert() |
| `backend/models/watchlist.py` | Create | DailyWatchlist ORM model + save_daily_watchlist() function |
| `database/schemas/daily_watchlist.sql` | Create | CREATE TABLE DDL for daily_watchlist |
| `database/schemas/migrations/008_create_daily_watchlist.sql` | Create | Migration DDL (CREATE TABLE IF NOT EXISTS) |
| `database/seeds/watchlist_scoring_config.sql` | Create | 2 config parameters for system_config |
| `tests/test_watchlist_scorer.py` | Create | Tests for scoring, ranking, ORM, alert formatting |

### References

- [Source: _bmad-output/planning-artifacts/prd.md#FR-3.5] Final Watchlist Scoring & Selection — composite score formula, config params, error handling
- [Source: _bmad-output/planning-artifacts/prd.md#FR-3.1] RS scoring points (0-30) feeding into composite
- [Source: _bmad-output/planning-artifacts/prd.md#FR-3.2] Liquidity scoring points (0-15) feeding into composite
- [Source: _bmad-output/planning-artifacts/prd.md#FR-3.3] ATR scoring points (0-15) feeding into composite
- [Source: _bmad-output/planning-artifacts/prd.md#FR-3.4] Market cap adjustment (+5/0/-100) feeding into composite
- [Source: _bmad-output/planning-artifacts/epics.md#Epic-7#Story-7.5] Epic story definition (lines 1222-1236)
- [Source: _bmad-output/planning-artifacts/architecture.md] daily_watchlist table, backend/models/watchlist.py, backend/services/watchlist_builder.py
- [Source: _bmad-output/implementation-artifacts/7-4-market-cap-classification-and-filter.md] Previous story patterns and learnings
- [Source: backend/core/stock_selector.py] Existing RS + Liquidity + ATR + MarketCap engine code to extend
- [Source: backend/models/stock_selection.py] Reference for ORM model patterns and log function patterns
- [Source: backend/services/notification.py] Existing TelegramAlerter for alert integration context

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Implementation Plan

1. **Task 1 — WatchlistScoringConfig**: Added `WatchlistScoringConfig` frozen dataclass to `backend/core/stock_selector.py` with 2 module-level defaults (`DEFAULT_WS_FINAL_SIZE=20`, `DEFAULT_WS_MIN_SCORE=25`), `_WS_DB_PARAM_MAP`, `defaults()` classmethod, and `from_database(session)` loading from `system_config` WHERE parameter_name LIKE 'ws_%'. Created `database/seeds/watchlist_scoring_config.sql` with 2 config rows.

2. **Task 2 — WatchlistScorer Engine**: Added `WatchlistEntry` frozen dataclass (10 fields) and `WatchlistScorer` class. `score_and_rank()` merges results from all 4 engines via inner join (set intersection), filters excluded stocks, applies min_score threshold with WARNING logging, sorts by composite_score desc with tie-breaking (RS desc, symbol asc), selects top N, assigns 1-based ranks.

3. **Task 3 — DailyWatchlist ORM**: Created NEW file `backend/models/watchlist.py` with `DailyWatchlist` ORM model (14 columns, UNIQUE constraint on selection_date+symbol, 3 indexes). Created DDL `database/schemas/daily_watchlist.sql` and migration `008_create_daily_watchlist.sql`. Added `save_daily_watchlist()` function with simple INSERT per entry.

4. **Task 4 — Alert Formatter**: Added `format_watchlist_alert()` function and `_MC_DISPLAY_NAMES` dict. Formats Telegram message with date, count, score range, top 5 highlighted with market cap category labels. Handles empty watchlist with "No stocks qualified" message.

5. **Task 5 — Regression**: Full test suite: 1868 passed, 2 skipped, 0 failures (baseline 1821 + 47 new).

### Debug Log References

No issues encountered. All tests passed on first implementation run.

### Completion Notes List

- **Tests written**: 47 new tests across 10 test classes in `tests/test_watchlist_scorer.py`
- **Full regression**: 1868 passed, 2 skipped, 0 failures (baseline 1821 + 47 new)
- **Composite formula**: `Score = RS_points + Liquidity_points + ATR_points + MarketCap_adjustment` (simple addition, max 65 pts)
- **Merge strategy**: Inner join — stock must appear in ALL 4 engine results
- **Exclusion**: ANY engine's `is_excluded=True` removes stock from watchlist
- **Min score threshold**: Default 25 pts (configurable), WARNING logged for each excluded stock
- **Tie-breaking**: composite desc → RS desc → symbol alphabetically ascending
- **Alert format**: Date, count, score range, top 5 highlighted with market cap labels
- **All previous story learnings applied**: frozen dataclasses, _DB_PARAM_MAP, from_database() pattern, per-param try/except, WARNING/ERROR logging

### File List

| File | Action | Description |
|------|--------|-------------|
| `backend/core/stock_selector.py` | Modified | Added WatchlistScoringConfig, WatchlistEntry, WatchlistScorer, format_watchlist_alert(), _MC_DISPLAY_NAMES + module defaults + _WS_DB_PARAM_MAP |
| `backend/models/watchlist.py` | Created | DailyWatchlist ORM model + save_daily_watchlist() function |
| `database/schemas/daily_watchlist.sql` | Created | CREATE TABLE DDL for daily_watchlist with UNIQUE constraint and indexes |
| `database/schemas/migrations/008_create_daily_watchlist.sql` | Created | Migration DDL for daily_watchlist table |
| `database/seeds/watchlist_scoring_config.sql` | Created | 2 watchlist scoring config parameters for system_config |
| `tests/test_watchlist_scorer.py` | Created | 47 tests across 10 test classes |

## Change Log

| Date | Change | Reason |
|------|--------|--------|
| 2026-03-11 | Story created | Epic 7 Story 7.5 — Final Watchlist Scoring and Daily Selection |
| 2026-03-11 | Story implemented | All 5 tasks completed, 47 tests, 1868 passed full regression |
| 2026-03-11 | Code review fixes (F1-F9) | F1+F2: Fixed watchlist_scoring_config.sql — added is_editable column, changed 'integer' to 'int'. F4: Refactored score_and_rank() from opaque tuple indices to named WatchlistEntry fields. F5: Updated save_daily_watchlist docstring re UNIQUE constraint. F6: Added emojis to Telegram alert format. F7: Removed dead import. F8: Changed _MC_DISPLAY_NAMES to MappingProxyType. F9: Fixed "1 stocks" grammar. Updated tests. Full regression: 1868 passed, 2 skipped, 0 failures. |
