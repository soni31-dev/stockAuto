# Story 8.2: FII/DII Bias Classification (Consecutive Days Analysis)

Status: done

## Story

As a trading algorithm,
I want FII/DII bias classified as BULLISH/BEARISH/CHOPPY/NEUTRAL based on consecutive days of net flow,
so that I can align trades with institutional sentiment.

## Acceptance Criteria

1. **Given** FII/DII data for the last N trading days exists in `fii_dii_data` table (from Story 8.1), **When** the bias classifier runs, **Then** it classifies the overall market bias using these rules:
   - `BULLISH_STRONG`: FII net positive for 5+ consecutive days AND cumulative FII net > threshold (default 5000 Cr)
   - `BULLISH`: FII net positive for 3-4 consecutive days, OR cumulative FII net > 3000 Cr in lookback window
   - `BEARISH_STRONG`: FII net negative for 5+ consecutive days AND cumulative FII net < -threshold
   - `BEARISH`: FII net negative for 3-4 consecutive days, OR cumulative FII net < -3000 Cr in lookback window
   - `CHOPPY`: FII and DII flows diverge (one buying, one selling) in majority of lookback days
   - `NEUTRAL`: None of above conditions met

2. **Given** bias is classified, **When** persistence tracking is enabled (default 2 days), **Then** the bias must hold for `fii_bias_persistence_days` consecutive classifications before being confirmed. Unconfirmed bias returns `NEUTRAL` as the effective bias.

3. **Given** fewer than `fii_bias_lookback_days` rows exist in `fii_dii_data`, **When** the classifier runs, **Then** it returns `NEUTRAL` bias with `error_reason="INSUFFICIENT_DATA"` and logs a WARNING.

4. **Given** the classifier produces a result, **When** the result is stored, **Then** it is saved to `fii_dii_bias_log` table with columns: `bias_date`, `fii_bias`, `dii_bias`, `combined_bias`, `fii_consecutive_days`, `fii_cumulative_net_cr`, `dii_consecutive_days`, `dii_cumulative_net_cr`, `is_confirmed`, `logged_at`.

5. **Given** bias classification changes from the previous day, **When** the change is confirmed, **Then** a Telegram/Discord alert is sent with format showing old bias, new bias, FII/DII net values, and consecutive day counts.

6. **Given** config params exist in `system_config`, **When** the classifier loads config, **Then** it reads: `fii_bias_lookback_days` (int, default 5), `fii_bias_strong_consecutive_days` (int, default 5), `fii_bias_strong_cumulative_cr` (float, default 5000.0), `fii_bias_persistence_days` (int, default 2), `fii_bias_choppy_divergence_pct` (float, default 0.60) — all with frozen-dataclass defaults fallback.

## Tasks / Subtasks

- [x] Task 1: Create `FIIDIIBias` enum + `FIIDIIBiasConfig` frozen dataclass (AC: #1, #6)
  - [x]1.1 `FIIDIIBias(str, Enum)` with values: BULLISH_STRONG, BULLISH, BEARISH_STRONG, BEARISH, CHOPPY, NEUTRAL
  - [x]1.2 `FIIDIIBiasConfig` with fields: `lookback_days`, `strong_consecutive_days`, `strong_cumulative_cr`, `persistence_days`, `choppy_divergence_pct`
  - [x]1.3 `_BIAS_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x]1.4 `defaults()` classmethod, `from_database(session)` classmethod with per-param try/except
- [x] Task 2: Create `FIIDIIBiasResult` frozen dataclass (AC: #1, #4)
  - [x]2.1 Fields: `bias_date`, `fii_bias`, `dii_bias`, `combined_bias`, `fii_consecutive_days`, `fii_cumulative_net_cr`, `dii_consecutive_days`, `dii_cumulative_net_cr`, `is_confirmed`, `effective_bias`, `error_reason`
- [x] Task 3: Create `FIIDIIBiasClassifier` engine class (AC: #1, #2, #3)
  - [x]3.1 `__init__(self, config)` storing config, initializing persistence state
  - [x]3.2 `classify(self, fii_dii_rows: list[FIIDIIData]) -> FIIDIIBiasResult` — core method
  - [x]3.3 `_count_consecutive(values: list[float]) -> int` — count consecutive positive or negative days from most recent
  - [x]3.4 `_detect_divergence(fii_nets: list[float], dii_nets: list[float]) -> bool` — FII/DII moving in opposite directions
  - [x]3.5 `_classify_single_flow(consecutive: int, cumulative: float) -> FIIDIIBias` — classify one flow (FII or DII)
  - [x]3.6 `_combine_biases(fii_bias, dii_bias, is_divergent) -> FIIDIIBias` — merge FII+DII into combined
  - [x]3.7 Persistence tracking: `_check_persistence(combined_bias) -> tuple[bool, FIIDIIBias]`
  - [x]3.8 `get_current_bias() -> FIIDIIBias` — return last confirmed effective bias
  - [x]3.9 `reset()` — clear persistence state
- [x] Task 4: Create `FIIDIIBiasLog` ORM model (AC: #4)
  - [x]4.1 Table `fii_dii_bias_log` with columns matching AC #4
  - [x]4.2 `UNIQUE(bias_date)` constraint (one bias per day — this is market-wide, not per-symbol)
  - [x]4.3 `save_bias_result(session, result)` function with upsert logic
- [x] Task 5: Create database schema + migration + seed (AC: #4, #6)
  - [x]5.1 `database/schemas/fii_dii_bias_log.sql` — CREATE TABLE
  - [x]5.2 `database/schemas/migrations/010_create_fii_dii_bias_log.sql` — idempotent
  - [x]5.3 `database/seeds/fii_dii_bias_config.sql` — 5 config params with `ON CONFLICT DO NOTHING`
- [x] Task 6: Create `format_bias_alert()` function (AC: #5)
  - [x]6.1 Bias change alert with old/new bias, FII/DII net values, consecutive counts
  - [x]6.2 Insufficient data warning alert
- [x] Task 7: Create comprehensive tests in `tests/test_fii_dii_bias_classifier.py` (all ACs)
  - [x]7.1 Enum tests: all 6 values, string representation
  - [x]7.2 Config tests: defaults, from_database, partial DB values, frozen immutability
  - [x]7.3 Consecutive counting: positive streaks, negative streaks, mixed, single day, empty
  - [x]7.4 Divergence detection: FII buying + DII selling, same direction, partial divergence
  - [x]7.5 Single flow classification: BULLISH_STRONG, BULLISH, BEARISH_STRONG, BEARISH, below threshold
  - [x]7.6 Combined bias: both bullish, both bearish, divergent (CHOPPY), mixed, one neutral
  - [x]7.7 Persistence/anti-whipsaw: confirmed after N days, reset on change, unconfirmed returns NEUTRAL
  - [x]7.8 Insufficient data: empty rows, fewer than lookback_days, returns NEUTRAL with error_reason
  - [x]7.9 ORM upsert: save new result, update existing for same date
  - [x]7.10 Alert format: bias change, insufficient data warning, singular/plural grammar

## Dev Notes

### Critical Architecture Decisions

- **File location**: `backend/core/fii_dii_bias.py` (NOT in `backend/services/`). The architecture says `services/fii_dii_scraper.py` but the bias classifier is **pure business logic** — it receives data and classifies. Following the `market_regime.py` pattern, pure classifiers live in `backend/core/`.
- **Market-wide, NOT per-symbol**: FII/DII flows are aggregate market data, not stock-specific. The bias result has NO `symbol` field. One bias per day applies to ALL stocks. This differs from MarketRegime which is per-symbol.
- **Pure engine pattern**: `FIIDIIBiasClassifier.classify()` receives `list[FIIDIIData]` rows. It does NOT query the database itself. The caller fetches the last N days from `fii_dii_data` and passes them in.
- **Frozen dataclasses**: ALL config and result types MUST use `@dataclass(frozen=True)`.

### Classification Logic (PRD FR-5.2 Reconciled with Epics)

The PRD specifies 6 bias levels while the Epics specify 3. Use the PRD's more granular classification:

**Step 1 — Count consecutive days for FII and DII independently:**
```python
def _count_consecutive_positive(nets: list[Decimal]) -> int:
    """Count consecutive positive values from most recent day backward."""
    count = 0
    for val in reversed(nets):
        if val > 0:
            count += 1
        else:
            break
    return count

def _count_consecutive_negative(nets: list[Decimal]) -> int:
    """Count consecutive negative values from most recent day backward."""
    count = 0
    for val in reversed(nets):
        if val < 0:
            count += 1
        else:
            break
    return count
```

**Step 2 — Classify individual flow (FII or DII):**
```
consecutive_positive >= strong_consecutive_days AND cumulative > strong_cumulative_cr → BULLISH_STRONG
consecutive_positive >= 3 OR cumulative > 3000 Cr → BULLISH
consecutive_negative >= strong_consecutive_days AND cumulative < -strong_cumulative_cr → BEARISH_STRONG
consecutive_negative >= 3 OR cumulative < -3000 Cr → BEARISH
else → NEUTRAL
```

**Step 3 — Combine FII + DII biases:**
```
Both BULLISH/BULLISH_STRONG → take the weaker (BULLISH)
Both BEARISH/BEARISH_STRONG → take the weaker (BEARISH)
One bullish + one bearish (divergence) → CHOPPY
One has direction + other NEUTRAL → take the directed one
Both NEUTRAL → NEUTRAL
```

**Step 4 — Persistence/anti-whipsaw:**
- Track last N combined biases
- New bias must match for `persistence_days` consecutive classifications before confirmed
- Unconfirmed combined bias → effective bias = NEUTRAL (safe default)

### Data Flow

```
fii_dii_data table (Story 8.1)
    ↓ (caller queries last N days)
FIIDIIBiasClassifier.classify(rows)
    ↓ returns FIIDIIBiasResult
    ↓
save_bias_result(session, result) → fii_dii_bias_log table
    ↓
format_bias_alert() → Telegram/Discord (only on confirmed change)
```

### Config Loading Pattern (Follow Exactly)

```python
_BIAS_DB_PARAM_MAP: dict[str, str] = {
    "fii_bias_lookback_days": "lookback_days",
    "fii_bias_strong_consecutive_days": "strong_consecutive_days",
    "fii_bias_strong_cumulative_cr": "strong_cumulative_cr",
    "fii_bias_persistence_days": "persistence_days",
    "fii_bias_choppy_divergence_pct": "choppy_divergence_pct",
}
```

Module-level defaults:
```python
_DEFAULT_LOOKBACK_DAYS = 5
_DEFAULT_STRONG_CONSECUTIVE_DAYS = 5
_DEFAULT_STRONG_CUMULATIVE_CR = 5000.0
_DEFAULT_PERSISTENCE_DAYS = 2
_DEFAULT_CHOPPY_DIVERGENCE_PCT = 0.60  # 60% of lookback days showing divergence
```

Query should scope with: `AND parameter_name LIKE 'fii_bias_%%'` (per review fix M14 pattern).

### Database Table Schema

```sql
CREATE TABLE IF NOT EXISTS fii_dii_bias_log (
    id SERIAL PRIMARY KEY,
    bias_date DATE NOT NULL,
    fii_bias VARCHAR(20) NOT NULL,
    dii_bias VARCHAR(20) NOT NULL,
    combined_bias VARCHAR(20) NOT NULL,
    effective_bias VARCHAR(20) NOT NULL,
    fii_consecutive_days INTEGER NOT NULL DEFAULT 0,
    fii_cumulative_net_cr NUMERIC(14, 2),
    dii_consecutive_days INTEGER NOT NULL DEFAULT 0,
    dii_cumulative_net_cr NUMERIC(14, 2),
    is_confirmed BOOLEAN NOT NULL DEFAULT FALSE,
    error_reason VARCHAR(100),
    logged_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(bias_date)
);

CREATE INDEX IF NOT EXISTS idx_fii_dii_bias_log_date ON fii_dii_bias_log(bias_date);
```

### Seed File Config Params

Category: `fii_dii` (same category as Story 8.1 scraper config — all FII/DII related)

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('fii_bias_lookback_days', '5', 'int', 'fii_dii', 3, 10, '5', 'Number of trading days to analyze for bias classification', TRUE),
    ('fii_bias_strong_consecutive_days', '5', 'int', 'fii_dii', 3, 10, '5', 'Consecutive days for STRONG bias classification', TRUE),
    ('fii_bias_strong_cumulative_cr', '5000.0', 'float', 'fii_dii', 3000.0, 10000.0, '5000.0', 'Cumulative net threshold (Crores) for STRONG bias', TRUE),
    ('fii_bias_persistence_days', '2', 'int', 'fii_dii', 1, 5, '2', 'Days bias must hold before confirmed (anti-whipsaw)', TRUE),
    ('fii_bias_choppy_divergence_pct', '0.60', 'float', 'fii_dii', 0.30, 0.90, '0.60', 'Fraction of lookback days with FII/DII divergence for CHOPPY', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### ORM Model Pattern

```python
class FIIDIIBiasLog(Base):
    __tablename__ = "fii_dii_bias_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bias_date: Mapped[date] = mapped_column(Date, nullable=False, unique=True, index=True)
    fii_bias: Mapped[str] = mapped_column(String(20), nullable=False)
    dii_bias: Mapped[str] = mapped_column(String(20), nullable=False)
    combined_bias: Mapped[str] = mapped_column(String(20), nullable=False)
    effective_bias: Mapped[str] = mapped_column(String(20), nullable=False)
    fii_consecutive_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fii_cumulative_net_cr = mapped_column(Numeric(14, 2), nullable=True)
    dii_consecutive_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    dii_cumulative_net_cr = mapped_column(Numeric(14, 2), nullable=True)
    is_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    logged_at = mapped_column(DateTime(timezone=True), server_default=func.now())
```

Use `pg_insert` upsert on `bias_date` conflict (same pattern as Story 8.1's `save_fii_dii_result`).

### Alert Format

```
Bias change (confirmed):
"\U0001f4ca FII/DII Bias Change \u2014 {date_str}\n\n{old_bias} \u2192 {new_bias}\n\nFII: {consecutive} consecutive days, net {cumulative:+.0f} Cr\nDII: {consecutive} consecutive days, net {cumulative:+.0f} Cr"

Insufficient data:
"\u26a0\ufe0f FII/DII bias: insufficient data ({available}/{required} days). Using NEUTRAL."
```

### Interaction with Story 8.1

Story 8.2 reads FROM `fii_dii_data` table (populated by Story 8.1's scraper). The classifier expects `FIIDIIData` ORM model rows ordered by `data_date DESC`. The caller should query:

```python
rows = session.query(FIIDIIData).order_by(FIIDIIData.data_date.desc()).limit(config.lookback_days).all()
rows.reverse()  # chronological order for consecutive counting
```

### Testing Pattern

- **Mock DB rows**: Create `FIIDIIData` mock objects with known `fii_net_cr` and `dii_net_cr` values
- **Test each bias level**: 5 consecutive positive + high cumulative → BULLISH_STRONG, 3 positive → BULLISH, etc.
- **Test divergence**: FII positive + DII negative for 60%+ of days → CHOPPY
- **Test persistence**: Feed same bias for `persistence_days` → confirmed. Change bias → reset count, effective = NEUTRAL until confirmed again
- **Test edge cases**: All zeros → NEUTRAL, single day → NEUTRAL (< 3 consecutive), Decimal precision for Crore values
- **Test baseline**: 1868 tests passing. All new tests must be additive.

### Project Structure Notes

- `backend/core/fii_dii_bias.py` — NEW file. Contains `FIIDIIBias`, `FIIDIIBiasConfig`, `FIIDIIBiasResult`, `FIIDIIBiasClassifier`, `format_bias_alert()`
- `backend/models/fii_dii_bias.py` — NEW file. Contains `FIIDIIBiasLog` ORM model + `save_bias_result()` function
- `database/schemas/fii_dii_bias_log.sql` — NEW file. CREATE TABLE DDL
- `database/schemas/migrations/010_create_fii_dii_bias_log.sql` — NEW file. Idempotent migration
- `database/seeds/fii_dii_bias_config.sql` — NEW file. 5 config params
- `tests/test_fii_dii_bias_classifier.py` — NEW file. Comprehensive test suite

No existing files should be modified.

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 8 — Story 8.2]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-5.2]
- [Source: _bmad-output/planning-artifacts/architecture.md#Phase 5 FII/DII]
- [Source: _bmad-output/planning-artifacts/architecture.md#APScheduler Pre-Market]
- [Source: backend/core/market_regime.py — classification + persistence pattern]
- [Source: backend/core/stock_selector.py — frozen dataclass + _DB_PARAM_MAP pattern]
- [Source: backend/models/fii_dii_data.py — FIIDIIData ORM model (Story 8.1 dependency)]
- [Source: _bmad-output/implementation-artifacts/8-1-nse-fii-dii-data-scraper.md — Story 8.1 patterns]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None

### Completion Notes List
- All 7 tasks implemented with red-green-refactor cycle
- 59 new tests added (1905 → 1964 total, 0 regressions)
- Pure engine pattern: classifier receives FIIDIIData rows, does NOT query DB
- Market-wide bias (one per day), not per-symbol
- Anti-whipsaw persistence: bias must hold for N consecutive classifications before confirmed
- Divergence detection: FII/DII moving in opposite directions → CHOPPY
- Single flow classification with 5 levels: BULLISH_STRONG, BULLISH, NEUTRAL, BEARISH, BEARISH_STRONG
- Combined bias takes weaker of two aligned biases, CHOPPY for divergent

### Code Review Fixes (2026-03-12)
- **H1 FIXED**: `_classify_single_flow` direction confusion bug — refactored to take separate `consec_pos`/`consec_neg` params instead of conflated `consecutive`. Prevents misclassifying positive streaks as BEARISH when cumulative is negative.
- **M1 FIXED**: Added regression tests for H1 edge case (positive streak with negative cumulative, and vice versa)
- **M2 FIXED**: Extracted magic number 3000 to `_REGULAR_CUMULATIVE_CR` module-level constant
- **M3 FIXED**: Added missing test for BEARISH_STRONG + BEARISH_STRONG combined bias
- **L2 FIXED**: Extracted magic number 3 to `_REGULAR_CONSECUTIVE_DAYS` module-level constant

### Change Log
- Created `backend/core/fii_dii_bias.py` — FIIDIIBias enum, FIIDIIBiasConfig, FIIDIIBiasResult, FIIDIIBiasClassifier, format_bias_alert, format_insufficient_data_alert
- Created `backend/models/fii_dii_bias.py` — FIIDIIBiasLog ORM model, save_bias_result upsert
- Created `database/schemas/fii_dii_bias_log.sql` — CREATE TABLE DDL
- Created `database/schemas/migrations/010_create_fii_dii_bias_log.sql` — idempotent migration
- Created `database/seeds/fii_dii_bias_config.sql` — 5 config params
- Created `tests/test_fii_dii_bias_classifier.py` — 59 comprehensive tests

### File List
- backend/core/fii_dii_bias.py (NEW)
- backend/models/fii_dii_bias.py (NEW)
- database/schemas/fii_dii_bias_log.sql (NEW)
- database/schemas/migrations/010_create_fii_dii_bias_log.sql (NEW)
- database/seeds/fii_dii_bias_config.sql (NEW)
- tests/test_fii_dii_bias_classifier.py (NEW)

