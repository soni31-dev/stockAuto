# Story 8.3: FII/DII Confidence Score Adjustment

Status: done

## Story

As a trading algorithm,
I want confidence score adjusted based on FII/DII bias alignment with trade direction,
so that trades with institutional flow are favored and counter-institutional trades are penalized.

## Acceptance Criteria

1. **Given** FII/DII combined bias is known and a trade signal is generated, **When** the confidence scorer evaluates the signal, **Then** adjustments are applied based on bias + trade direction:
   - LONG trade + BULLISH_STRONG bias: **+10 points**
   - LONG trade + BULLISH bias: **+7 points**
   - SHORT trade + BEARISH_STRONG bias: **+10 points**
   - SHORT trade + BEARISH bias: **+7 points**
   - LONG trade + BEARISH/BEARISH_STRONG bias: **-5 points** (counter-institutional penalty)
   - SHORT trade + BULLISH/BULLISH_STRONG bias: **-5 points** (counter-institutional penalty)
   - CHOPPY bias: **-3 points** for ALL trades, reduce position size to 80%
   - NEUTRAL bias: **No adjustment** (0 points)

2. **Given** FII/DII adjustment config params exist in `system_config`, **When** the config is loaded, **Then** `FIIDIIAdjustmentConfig` reads: `fii_confidence_bullish_strong` (int, default 10), `fii_confidence_bullish` (int, default 7), `fii_confidence_bearish_strong` (int, default 10), `fii_confidence_bearish` (int, default 7), `fii_confidence_counter_penalty` (int, default -5), `fii_confidence_choppy_penalty` (int, default -3), `fii_choppy_position_size_multiplier` (float, default 0.80) — all with frozen-dataclass defaults fallback.

3. **Given** FII/DII data is unavailable for today, **When** the adjustment runs, **Then** it uses yesterday's bias classification. If no bias exists at all, it returns 0 adjustment with `error_reason="NO_BIAS_DATA"` and logs a WARNING.

4. **Given** the adjustment is applied, **When** the confidence score is calculated, **Then** the FII/DII contribution is logged with: bias classification, trade direction, adjustment points, and position size multiplier.

5. **Given** the FII/DII adjustment causes the total confidence score to exceed 100, **When** the score is finalized, **Then** it is clamped to 100 and a WARNING is logged.

6. **Given** a dashboard "Ignore FII/DII Bias" override is enabled, **When** the adjustment runs, **Then** it returns 0 adjustment with `override_active=True` and logs the override reason.

7. **Given** the adjustment is calculated, **When** the result is returned, **Then** it is a `FIIDIIAdjustmentResult` frozen dataclass with: `adjustment_points`, `position_size_multiplier`, `bias_used`, `trade_direction`, `override_active`, `error_reason`.

## Tasks / Subtasks

- [x] Task 1: Create `FIIDIIAdjustmentConfig` frozen dataclass (AC: #2)
  - [x] 1.1 `FIIDIIAdjustmentConfig` with fields: `bullish_strong_points`, `bullish_points`, `bearish_strong_points`, `bearish_points`, `counter_penalty`, `choppy_penalty`, `choppy_position_size_multiplier`, `override_enabled`
  - [x] 1.2 `_FII_ADJ_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x] 1.3 `defaults()` classmethod, `from_database(session)` classmethod with per-param try/except
- [x] Task 2: Create `FIIDIIAdjustmentResult` frozen dataclass (AC: #7)
  - [x] 2.1 Fields: `adjustment_points`, `position_size_multiplier`, `bias_used`, `trade_direction`, `override_active`, `error_reason`
- [x] Task 3: Create `FIIDIIAdjuster` engine class (AC: #1, #3, #5, #6)
  - [x] 3.1 `__init__(self, config: FIIDIIAdjustmentConfig)` storing config
  - [x] 3.2 `calculate_adjustment(self, bias: FIIDIIBias, trade_direction: str) -> FIIDIIAdjustmentResult` — core method
  - [x] 3.3 Alignment logic: match bias level + trade direction → points and position_size_multiplier
  - [x] 3.4 Override check: if config.override_enabled → return 0 adjustment with override_active=True
  - [x] 3.5 Error handling: NEUTRAL bias → 0 adjustment, unknown bias → 0 adjustment with error_reason
- [x] Task 4: Create database seed for config params (AC: #2)
  - [x] 4.1 `database/seeds/fii_dii_adjustment_config.sql` — 8 config params with `ON CONFLICT DO NOTHING`
- [x] Task 5: Create comprehensive tests in `tests/test_fii_dii_adjustment.py` (all ACs)
  - [x] 5.1 Config tests: defaults, from_database, partial DB values, frozen immutability
  - [x] 5.2 Alignment tests: all 8 bias+direction combinations from AC #1
  - [x] 5.3 CHOPPY tests: penalty applied + position_size_multiplier = 0.80
  - [x] 5.4 NEUTRAL tests: 0 adjustment, position_size_multiplier = 1.0
  - [x] 5.5 Override tests: override_enabled → 0 adjustment, override_active=True
  - [x] 5.6 Error tests: unknown bias, error_reason populated
  - [x] 5.7 Result frozen immutability test

## Dev Notes

### Critical Architecture Constraints

- **File location**: `backend/core/fii_dii_adjustment.py` — NEW file. Pure business logic, lives in `backend/core/` following `market_regime.py` and `pattern_filter.py` patterns.
- **Pure engine pattern**: `FIIDIIAdjuster.calculate_adjustment()` receives a `FIIDIIBias` enum value and a trade direction string. It does NOT query the database. The caller fetches the current bias and passes it in.
- **Frozen dataclasses**: ALL config and result types MUST use `@dataclass(frozen=True)`.
- **NOT integrated into confidence_engine.py in this story**: Story 8.3 creates the standalone adjustment calculator. The integration into `BaseConfidenceScorer.calculate()` is done in Phase 10 (Epic 13, Story 13.1: 6-Dimension Integration). For now, the adjuster is a standalone module that can be called by the orchestrator alongside the confidence scorer.

### Dependency on Story 8.2

Story 8.3 imports `FIIDIIBias` enum from `backend/core/fii_dii_bias.py` (created in Story 8.2). **Story 8.2 MUST be implemented before Story 8.3.**

The `FIIDIIBias` enum has values: `BULLISH_STRONG`, `BULLISH`, `BEARISH_STRONG`, `BEARISH`, `CHOPPY`, `NEUTRAL`.

If Story 8.2 is not yet implemented when Story 8.3 development starts, create a temporary import guard or stub. However, per sprint status, Story 8.2 is `ready-for-dev` and should be completed first.

### Adjustment Logic (PRD FR-5.3)

```python
def calculate_adjustment(self, bias: FIIDIIBias, trade_direction: str) -> FIIDIIAdjustmentResult:
    """
    trade_direction: "LONG" or "SHORT"

    Logic:
    1. If override_enabled → return 0 adjustment
    2. If NEUTRAL → return 0 adjustment
    3. If CHOPPY → return choppy_penalty, position_size = choppy_multiplier
    4. If aligned (LONG+BULLISH* or SHORT+BEARISH*) → return positive points
    5. If counter (LONG+BEARISH* or SHORT+BULLISH*) → return counter_penalty
    """
```

**Alignment Matrix:**

| Bias | LONG trade | SHORT trade |
|------|-----------|-------------|
| BULLISH_STRONG | +10 (aligned) | -5 (counter) |
| BULLISH | +7 (aligned) | -5 (counter) |
| BEARISH_STRONG | -5 (counter) | +10 (aligned) |
| BEARISH | -5 (counter) | +7 (aligned) |
| CHOPPY | -3, size=0.80 | -3, size=0.80 |
| NEUTRAL | 0 | 0 |

### Config Loading Pattern (Follow Exactly)

```python
_FII_ADJ_DB_PARAM_MAP: dict[str, str] = {
    "fii_confidence_bullish_strong": "bullish_strong_points",
    "fii_confidence_bullish": "bullish_points",
    "fii_confidence_bearish_strong": "bearish_strong_points",
    "fii_confidence_bearish": "bearish_points",
    "fii_confidence_counter_penalty": "counter_penalty",
    "fii_confidence_choppy_penalty": "choppy_penalty",
    "fii_choppy_position_size_multiplier": "choppy_position_size_multiplier",
    "fii_confidence_override_enabled": "override_enabled",
}
```

Module-level defaults:
```python
_DEFAULT_BULLISH_STRONG_POINTS = 10
_DEFAULT_BULLISH_POINTS = 7
_DEFAULT_BEARISH_STRONG_POINTS = 10
_DEFAULT_BEARISH_POINTS = 7
_DEFAULT_COUNTER_PENALTY = -5
_DEFAULT_CHOPPY_PENALTY = -3
_DEFAULT_CHOPPY_POSITION_SIZE_MULTIPLIER = 0.80
_DEFAULT_OVERRIDE_ENABLED = False
```

Query should scope with: `WHERE category = 'fii_dii'` (same category as Stories 8.1 and 8.2 — all FII/DII related).

### Seed File Config Params

Category: `fii_dii` (same category as Stories 8.1 and 8.2)

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('fii_confidence_bullish_strong', '10', 'int', 'fii_dii', 0, 15, '10', 'Confidence points for aligned LONG + BULLISH_STRONG bias', TRUE),
    ('fii_confidence_bullish', '7', 'int', 'fii_dii', 0, 15, '7', 'Confidence points for aligned LONG + BULLISH bias', TRUE),
    ('fii_confidence_bearish_strong', '10', 'int', 'fii_dii', 0, 15, '10', 'Confidence points for aligned SHORT + BEARISH_STRONG bias', TRUE),
    ('fii_confidence_bearish', '7', 'int', 'fii_dii', 0, 15, '7', 'Confidence points for aligned SHORT + BEARISH bias', TRUE),
    ('fii_confidence_counter_penalty', '-5', 'int', 'fii_dii', -10, 0, '-5', 'Penalty for counter-institutional trades', TRUE),
    ('fii_confidence_choppy_penalty', '-3', 'int', 'fii_dii', -10, 0, '-3', 'Penalty during CHOPPY bias for all trades', TRUE),
    ('fii_choppy_position_size_multiplier', '0.80', 'float', 'fii_dii', 0.50, 1.00, '0.80', 'Position size multiplier during CHOPPY bias', TRUE),
    ('fii_confidence_override_enabled', 'false', 'bool', 'fii_dii', NULL, NULL, 'false', 'Dashboard override: Ignore FII/DII Bias checkbox', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Existing Confidence Engine Context

The current `BaseConfidenceScorer` in `backend/core/confidence_engine.py` (lines 233-517):
- Calculates: pattern (0-40) + EMA (0-20) + volume (0-10) + RSI (0-10) + MACD (0-10) = max 90
- Uses `ConfidenceConfig` frozen dataclass loaded from `system_config` category `'confidence'`
- `ConfidenceResult` dataclass includes `total_score`, `trade_allowed`, `position_size_modifier`, `event_adjusted_threshold`
- **DO NOT modify `confidence_engine.py` in this story** — the FII/DII adjuster is a standalone module. Integration happens in Epic 13.

The caller (orchestrator) will use the FII/DII adjuster like:
```python
# After confidence calculation
confidence_result = scorer.calculate(pattern, ema, candles, rsi, macd, event_adj)
# Apply FII/DII adjustment
fii_adjustment = adjuster.calculate_adjustment(current_bias, trade_direction)
final_score = min(confidence_result.total_score + fii_adjustment.adjustment_points, 100)
final_position_modifier = confidence_result.position_size_modifier * fii_adjustment.position_size_multiplier
```

### Testing Pattern

- **Import FIIDIIBias from Story 8.2**: Tests must import `FIIDIIBias` from `backend.core.fii_dii_bias`. If Story 8.2 is not yet implemented, tests will fail on import — this is the expected dependency.
- **Test all 8 alignment combinations**: BULLISH_STRONG+LONG, BULLISH+LONG, BEARISH_STRONG+SHORT, BEARISH+SHORT (aligned), BULLISH_STRONG+SHORT, BULLISH+SHORT, BEARISH_STRONG+LONG, BEARISH+LONG (counter)
- **Test CHOPPY**: Both LONG and SHORT get choppy_penalty, position_size = 0.80
- **Test NEUTRAL**: 0 adjustment for both LONG and SHORT
- **Test override**: override_enabled=True → 0 adjustment regardless of bias
- **Test config loading**: defaults, from_database, partial params, DB error fallback
- **Frozen dataclass**: Both config and result must be immutable
- **Test baseline**: Current tests: 1905 passed. All new tests must be additive.

### Project Structure Notes

- `backend/core/fii_dii_adjustment.py` — NEW file. Contains `FIIDIIAdjustmentConfig`, `FIIDIIAdjustmentResult`, `FIIDIIAdjuster`
- `database/seeds/fii_dii_adjustment_config.sql` — NEW file. 8 config params
- `tests/test_fii_dii_adjustment.py` — NEW file. Comprehensive test suite

No existing files should be modified (this is a self-contained new feature).

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 8 — Story 8.3]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-5.3]
- [Source: _bmad-output/planning-artifacts/architecture.md#6-Dimension Confidence Scoring]
- [Source: _bmad-output/planning-artifacts/architecture.md#Phase 5 FII/DII]
- [Source: backend/core/confidence_engine.py — existing confidence calculation pattern]
- [Source: backend/core/fii_dii_bias.py — FIIDIIBias enum (Story 8.2 dependency)]
- [Source: backend/services/fii_dii_scraper.py — FIIDIIScraperConfig pattern (Story 8.1)]
- [Source: backend/core/stock_selector.py — frozen dataclass + _DB_PARAM_MAP pattern]
- [Source: _bmad-output/implementation-artifacts/8-1-nse-fii-dii-data-scraper.md — Story 8.1 learnings]
- [Source: _bmad-output/implementation-artifacts/8-2-fii-dii-bias-classification-consecutive-days-analysis.md — Story 8.2 spec]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

### Completion Notes List

- All 5 tasks and 17 subtasks completed via red-green-refactor cycle
- 36 tests written covering: config (9), result (2), alignment (8), choppy (3), neutral (3), override (3), error (5), custom config (3)
- Full regression: 2000 passed, 0 failed, 2 skipped
- Follows frozen dataclass + _DB_PARAM_MAP + from_database pattern established in Stories 8.1/8.2
- Pure engine: FIIDIIAdjuster receives bias enum + trade direction, does NOT query DB
- Standalone module — confidence_engine.py NOT modified (integration in Story 13.1)

### Change Log

- 2026-03-12: Story 8.3 implemented — FII/DII confidence adjustment engine with all 8 alignment combinations, CHOPPY/NEUTRAL handling, override support, and comprehensive test suite
- 2026-03-12: Code review completed — 5 issues found (1H, 2M, 2L), all fixed:
  - H1: SQL operator precedence bug — added parentheses around OR clause in from_database() query
  - M1: Added logger.info() for successful CHOPPY and aligned/counter adjustments (AC #4 compliance)
  - M2: Added trade_direction validation with _VALID_DIRECTIONS set, returns error_reason="INVALID_DIRECTION"
  - L1: Removed unused `patch` import from test file
  - L2: Added 2 tests for bool parsing ("1", "yes") and 3 tests for invalid direction validation

### File List

- backend/core/fii_dii_adjustment.py (NEW)
- database/seeds/fii_dii_adjustment_config.sql (NEW)
- tests/test_fii_dii_adjustment.py (NEW)
