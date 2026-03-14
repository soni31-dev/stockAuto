# Story 12.3: OBI Gradient Scoring (>0.3 = +15pts, Max 30pts)

Status: done

## Story

As a trading algorithm,
I want OBI gradient to contribute up to 30 points in confidence scoring,
so that order flow is the highest-weighted dimension in trade decisions.

## Acceptance Criteria

1. **Given** the current OBI value and trade direction are known, **When** `OBIGradientScorer.score()` is called with `obi_value >= strong_threshold` (default 0.3) for a LONG signal (or `obi_value <= -strong_threshold` for SHORT), **Then** the base score of 15 pts is awarded.

2. **Given** OBI history exists for the symbol over the last `gradient_lookback_seconds` (default 5), **When** the OBI gradient is increasing (positive delta) for a LONG signal or decreasing (negative delta) for a SHORT signal, **Then** a gradient score of +10 pts is awarded.

3. **Given** the OBI value exceeds the extreme threshold (`|obi_value| >= extreme_threshold`, default 0.6), **When** it also confirms the trade direction, **Then** an additional +5 pts extreme bonus is awarded.

4. **Given** all scoring components are computed, **When** the total is calculated, **Then** it is capped at `max_score` (default 30 pts) — the highest weight in the 6-dimension confidence engine.

5. **Given** scoring is complete, **When** `OBIGradientResult` is returned, **Then** it contains: `symbol`, `obi_value`, `trade_direction`, `base_score`, `gradient_score`, `extreme_score`, `total_score`, `obi_confirms_direction`, `gradient_confirms`, `is_extreme`, `gradient_value`, `reason` — for full auditability and confidence breakdown tracking.

6. **Given** the OBI does NOT confirm the trade direction (e.g., OBI < 0.3 for LONG), **When** scoring runs, **Then** base_score=0, gradient_score=0, extreme_score=0, total_score=0, `reason="no_direction_match"`.

7. **Given** insufficient OBI history for gradient calculation (fewer than 2 data points spanning the lookback window), **When** scoring runs, **Then** base_score and extreme_score are still awarded if applicable, but gradient_score=0, `gradient_confirms=False`.

8. **Given** `OBIGradientConfig` exists in `system_config`, **When** config is loaded, **Then** it reads 7 params (category `obi_scoring`): `strong_threshold` (float, 0.3), `extreme_threshold` (float, 0.6), `base_points` (int, 15), `gradient_points` (int, 10), `extreme_points` (int, 5), `max_score` (int, 30), `gradient_lookback_seconds` (int, 5) — with frozen-dataclass defaults fallback.

9. **Given** `trade_direction` is `"NONE"`, empty, or invalid (not LONG/SHORT), **When** scoring runs, **Then** total_score=0, `reason="invalid_direction"`.

10. **Given** the scorer is stateful (maintains OBI history per symbol), **When** `update_and_score()` is called for symbol A, **Then** only symbol A's history is affected; symbol B is independent.

11. **Given** `clear(symbol)` or `clear_all()` is called, **When** next scoring runs, **Then** the history for the cleared symbol(s) is empty.

## Tasks / Subtasks

- [x] Task 1: Create `OBIGradientConfig` frozen dataclass (AC: #8)
  - [x] 1.1 Module-level defaults: `_DEFAULT_OBI_SCORING_STRONG_THRESHOLD = 0.3`, `_DEFAULT_OBI_SCORING_EXTREME_THRESHOLD = 0.6`, `_DEFAULT_OBI_SCORING_BASE_POINTS = 15`, `_DEFAULT_OBI_SCORING_GRADIENT_POINTS = 10`, `_DEFAULT_OBI_SCORING_EXTREME_POINTS = 5`, `_DEFAULT_OBI_SCORING_MAX_SCORE = 30`, `_DEFAULT_OBI_SCORING_GRADIENT_LOOKBACK_SECONDS = 5`
  - [x] 1.2 `_OBI_SCORING_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x] 1.3 `OBIGradientConfig` frozen dataclass with 7 fields
  - [x] 1.4 `defaults()` and `from_database(session)` classmethods with per-param try/except parsing

- [x] Task 2: Create `OBIGradientResult` frozen dataclass (AC: #5)
  - [x] 2.1 Fields: `symbol` (str), `obi_value` (float), `trade_direction` (str), `base_score` (int), `gradient_score` (int), `extreme_score` (int), `total_score` (int), `obi_confirms_direction` (bool), `gradient_confirms` (bool), `is_extreme` (bool), `gradient_value` (float), `reason` (str)

- [x] Task 3: Create `OBIGradientScorer` stateful engine class (AC: #1-4, #6-7, #9-11)
  - [x] 3.1 `__init__(self, config: OBIGradientConfig | None = None)` — init config + `_history: dict[str, deque]`
  - [x] 3.2 `update_and_score(self, symbol: str, obi_value: float, timestamp: float, trade_direction: str) -> OBIGradientResult` — main entry point: appends to history, prunes window, computes score
  - [x] 3.3 Guard: invalid `trade_direction` → return zero-score result with `reason="invalid_direction"`
  - [x] 3.4 Direction check: LONG requires `obi_value >= strong_threshold`, SHORT requires `obi_value <= -strong_threshold`; if not met → `reason="no_direction_match"`
  - [x] 3.5 Base score: `base_points` (15) when direction matches
  - [x] 3.6 Gradient computation: compare current OBI to earliest OBI in lookback window; gradient = `obi_value - oldest_obi_value`
  - [x] 3.7 Gradient score: LONG requires `gradient > 0`, SHORT requires `gradient < 0` → `gradient_points` (10)
  - [x] 3.8 Extreme bonus: `|obi_value| >= extreme_threshold` AND direction matches → `extreme_points` (5)
  - [x] 3.9 Total score: `min(base + gradient + extreme, max_score)`
  - [x] 3.10 `clear(symbol)` and `clear_all()` methods

- [x] Task 4: Create database seed and migration (AC: #8)
  - [x] 4.1 `database/seeds/obi_scoring_config.sql` — 7 config params with `ON CONFLICT DO NOTHING`
  - [x] 4.2 Migration file `026_add_obi_scoring_config.sql` — idempotent INSERT (025 taken by Story 12.2)

- [x] Task 5: Create comprehensive tests (all ACs)
  - [x] 5.1 OBIGradientConfig: defaults, from_database, empty/error fallback, frozen (4 tests)
  - [x] 5.2 LONG base score: OBI >= 0.3 → 15 pts (AC #1)
  - [x] 5.3 SHORT base score: OBI <= -0.3 → 15 pts (AC #1)
  - [x] 5.4 LONG no match: OBI < 0.3 → 0 pts, reason="no_direction_match" (AC #6)
  - [x] 5.5 SHORT no match: OBI > -0.3 → 0 pts (AC #6)
  - [x] 5.6 Gradient confirms LONG: OBI increasing → +10 pts (AC #2)
  - [x] 5.7 Gradient confirms SHORT: OBI decreasing → +10 pts (AC #2)
  - [x] 5.8 Gradient does NOT confirm → 0 gradient pts (AC #2)
  - [x] 5.9 OBI extreme LONG: OBI >= 0.6 → +5 pts (AC #3)
  - [x] 5.10 OBI extreme SHORT: OBI <= -0.6 → +5 pts (AC #3)
  - [x] 5.11 Total score capped at 30 (AC #4)
  - [x] 5.12 Result has all required fields (AC #5)
  - [x] 5.13 Insufficient history → gradient_score=0 but base/extreme still awarded (AC #7)
  - [x] 5.14 Invalid trade direction → 0 score, reason="invalid_direction" (AC #9)
  - [x] 5.15 Multi-symbol independence (AC #10)
  - [x] 5.16 Clear and clear_all operations (AC #11)
  - [x] 5.17 Custom config thresholds work correctly
  - [x] 5.18 Boundary: OBI exactly at strong_threshold (0.3) → base score awarded
  - [x] 5.19 Boundary: OBI exactly at extreme_threshold (0.6) → extreme bonus awarded
  - [x] 5.20 Case-insensitive trade_direction ("long" → "LONG")

## Dev Notes

### Critical Architecture Constraints

- **File location**: Create NEW `backend/core/obi_gradient_scorer.py`. Do NOT modify `confidence_engine.py`, `obi_engine.py`, or any existing scorer. This is a standalone scorer for OBI-based confidence points.
- **Stateful engine pattern**: Unlike pure stateless scorers (EMA gradient, VWAP pullback), this scorer maintains a per-symbol history deque of `(timestamp, obi_value)` tuples for gradient computation. Pattern matches `VolumeDeltaCalculator` in `volume_delta_engine.py` (Story 12.2).
- **Frozen dataclasses**: `OBIGradientConfig` and `OBIGradientResult` MUST use `@dataclass(frozen=True)`.
- **Decoupled from OBIResult**: The scorer accepts `obi_value: float` directly, NOT `OBIResult`. The caller extracts `obi_value` from `OBIResult` (Story 12.1) before passing it. This decouples the scorer from the OBI engine and simplifies testing.
- **No DB persistence**: This story only adds config params to `system_config`. No new tables. The `order_flow_log` table is a future concern.
- **No integration**: Story 13.1 (6-Dimension Integration) will wire this scorer into the confidence engine. This story only creates the standalone scorer.

### How OBI Gradient Scoring Fits the Pipeline

```
Story 12.1: OBICalculator.calculate(depth) → OBIResult (obi_value)
     ↓
Story 12.3 (this): OBIGradientScorer.update_and_score(symbol, obi_value, timestamp, direction) → OBIGradientResult
     ↓
Story 13.1 (future): ConfidenceEngine integrates OBIGradientResult.total_score into 6D scoring (30% order_flow weight)
```

### Scoring Logic

```python
# Direction check
if direction == "LONG":
    direction_matches = obi_value >= config.strong_threshold  # >= 0.3
elif direction == "SHORT":
    direction_matches = obi_value <= -config.strong_threshold  # <= -0.3

if not direction_matches:
    return OBIGradientResult(total_score=0, reason="no_direction_match")

# Base score: 15 pts for direction match
base_score = config.base_points  # 15

# Gradient score: 10 pts if OBI trend confirms
gradient = current_obi - oldest_obi_in_window  # over last 5 seconds
gradient_confirms = (direction == "LONG" and gradient > 0) or \
                    (direction == "SHORT" and gradient < 0)
gradient_score = config.gradient_points if gradient_confirms else 0  # 10 or 0

# Extreme bonus: 5 pts for strong OBI
is_extreme = abs(obi_value) >= config.extreme_threshold  # >= 0.6
extreme_score = config.extreme_points if is_extreme else 0  # 5 or 0

# Cap total
total_score = min(base_score + gradient_score + extreme_score, config.max_score)  # max 30
```

### Implementation Reference

```python
# backend/core/obi_gradient_scorer.py

import logging
from collections import deque
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# Module-level defaults
_DEFAULT_OBI_SCORING_STRONG_THRESHOLD = 0.3
_DEFAULT_OBI_SCORING_EXTREME_THRESHOLD = 0.6
_DEFAULT_OBI_SCORING_BASE_POINTS = 15
_DEFAULT_OBI_SCORING_GRADIENT_POINTS = 10
_DEFAULT_OBI_SCORING_EXTREME_POINTS = 5
_DEFAULT_OBI_SCORING_MAX_SCORE = 30
_DEFAULT_OBI_SCORING_GRADIENT_LOOKBACK_SECONDS = 5

_OBI_SCORING_DB_PARAM_MAP: dict[str, str] = {
    "obi_scoring_strong_threshold": "strong_threshold",
    "obi_scoring_extreme_threshold": "extreme_threshold",
    "obi_scoring_base_points": "base_points",
    "obi_scoring_gradient_points": "gradient_points",
    "obi_scoring_extreme_points": "extreme_points",
    "obi_scoring_max_score": "max_score",
    "obi_scoring_gradient_lookback_seconds": "gradient_lookback_seconds",
}

_OBI_SCORING_TYPE_MAP: dict[str, type] = {
    "strong_threshold": float,
    "extreme_threshold": float,
    "base_points": int,
    "gradient_points": int,
    "extreme_points": int,
    "max_score": int,
    "gradient_lookback_seconds": int,
}

@dataclass(frozen=True)
class OBIGradientConfig:
    strong_threshold: float = _DEFAULT_OBI_SCORING_STRONG_THRESHOLD
    extreme_threshold: float = _DEFAULT_OBI_SCORING_EXTREME_THRESHOLD
    base_points: int = _DEFAULT_OBI_SCORING_BASE_POINTS
    gradient_points: int = _DEFAULT_OBI_SCORING_GRADIENT_POINTS
    extreme_points: int = _DEFAULT_OBI_SCORING_EXTREME_POINTS
    max_score: int = _DEFAULT_OBI_SCORING_MAX_SCORE
    gradient_lookback_seconds: int = _DEFAULT_OBI_SCORING_GRADIENT_LOOKBACK_SECONDS

    @classmethod
    def defaults(cls) -> "OBIGradientConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "OBIGradientConfig":
        from sqlalchemy import text
        try:
            rows = session.execute(
                text("SELECT parameter_name, parameter_value FROM system_config WHERE category = 'obi_scoring'")
            ).fetchall()
            params = {r.parameter_name: r.parameter_value for r in rows}
        except Exception:
            logger.warning("Failed to load OBI scoring config, using defaults")
            return cls()

        if not params:
            return cls()

        kwargs: dict[str, object] = {}
        for db_name, field_name in _OBI_SCORING_DB_PARAM_MAP.items():
            raw = params.get(db_name)
            if raw is not None:
                try:
                    target_type = _OBI_SCORING_TYPE_MAP[field_name]
                    kwargs[field_name] = target_type(raw)
                except (ValueError, TypeError):
                    logger.warning("Invalid value for %s: %r", db_name, raw)
        return cls(**kwargs)
```

```python
@dataclass(frozen=True)
class OBIGradientResult:
    symbol: str = ""
    obi_value: float = 0.0
    trade_direction: str = ""
    base_score: int = 0
    gradient_score: int = 0
    extreme_score: int = 0
    total_score: int = 0
    obi_confirms_direction: bool = False
    gradient_confirms: bool = False
    is_extreme: bool = False
    gradient_value: float = 0.0
    reason: str = ""
```

```python
class OBIGradientScorer:
    def __init__(self, config: OBIGradientConfig | None = None) -> None:
        self.config = config if config is not None else OBIGradientConfig.defaults()
        self._history: dict[str, deque] = {}

    def update_and_score(
        self, symbol: str, obi_value: float, timestamp: float, trade_direction: str,
    ) -> OBIGradientResult:
        td = trade_direction.upper()
        base = dict(symbol=symbol, obi_value=obi_value, trade_direction=td)

        # Guard: invalid direction
        if td not in ("LONG", "SHORT"):
            return OBIGradientResult(**base, reason="invalid_direction")

        # Direction check
        if td == "LONG":
            direction_matches = obi_value >= self.config.strong_threshold
        else:
            direction_matches = obi_value <= -self.config.strong_threshold

        if not direction_matches:
            return OBIGradientResult(**base, reason="no_direction_match")

        # Update history
        if symbol not in self._history:
            self._history[symbol] = deque()
        self._history[symbol].append((timestamp, obi_value))

        # Prune old entries
        cutoff = timestamp - self.config.gradient_lookback_seconds
        while self._history[symbol] and self._history[symbol][0][0] < cutoff:
            self._history[symbol].popleft()

        # Base score
        base_score = self.config.base_points

        # Gradient
        gradient_value = 0.0
        gradient_confirms = False
        hist = self._history[symbol]
        if len(hist) >= 2:
            oldest_obi = hist[0][1]
            gradient_value = obi_value - oldest_obi
            gradient_confirms = (td == "LONG" and gradient_value > 0) or \
                                (td == "SHORT" and gradient_value < 0)
        gradient_score = self.config.gradient_points if gradient_confirms else 0

        # Extreme bonus
        is_extreme = abs(obi_value) >= self.config.extreme_threshold
        extreme_score = self.config.extreme_points if is_extreme else 0

        # Cap total
        total_score = min(base_score + gradient_score + extreme_score, self.config.max_score)

        return OBIGradientResult(
            symbol=symbol, obi_value=obi_value, trade_direction=td,
            base_score=base_score, gradient_score=gradient_score, extreme_score=extreme_score,
            total_score=total_score, obi_confirms_direction=True, gradient_confirms=gradient_confirms,
            is_extreme=is_extreme, gradient_value=gradient_value, reason="scored",
        )

    def clear(self, symbol: str) -> None:
        self._history.pop(symbol, None)

    def clear_all(self) -> None:
        self._history.clear()
```

### Seed File Config Params

Category: `obi_scoring`

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('obi_scoring_strong_threshold', '0.3', 'float', 'obi_scoring', 0.1, 0.9, '0.3', 'OBI threshold for base scoring (direction match)', TRUE),
    ('obi_scoring_extreme_threshold', '0.6', 'float', 'obi_scoring', 0.3, 1.0, '0.6', 'OBI threshold for extreme bonus', TRUE),
    ('obi_scoring_base_points', '15', 'integer', 'obi_scoring', 0, 30, '15', 'Points awarded for OBI direction match', TRUE),
    ('obi_scoring_gradient_points', '10', 'integer', 'obi_scoring', 0, 20, '10', 'Points awarded for confirming OBI gradient', TRUE),
    ('obi_scoring_extreme_points', '5', 'integer', 'obi_scoring', 0, 10, '5', 'Bonus points for extreme OBI', TRUE),
    ('obi_scoring_max_score', '30', 'integer', 'obi_scoring', 10, 50, '30', 'Maximum total OBI gradient score', TRUE),
    ('obi_scoring_gradient_lookback_seconds', '5', 'integer', 'obi_scoring', 1, 30, '5', 'Seconds of OBI history for gradient calculation', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Migration Numbering

Actual: `026_add_obi_scoring_config.sql` (024 taken by Story 12.1, 025 by Story 12.2).

### Edge Cases to Handle

1. **No direction match**: OBI positive for SHORT or negative for LONG → total_score=0. Do NOT compute gradient or extreme.
2. **Insufficient history**: Only 1 data point (first call) → base score + extreme awarded, gradient=0. This is valid — gradient is unknown, not negative.
3. **OBI exactly at threshold**: `obi_value == 0.3` for LONG → base score awarded (uses `>=`). Same for `obi_value == 0.6` extreme.
4. **OBI = 0.0**: No direction match for either LONG or SHORT → total=0.
5. **Gradient = 0.0**: OBI unchanged over window → gradient does NOT confirm (requires strict `> 0` for LONG, `< 0` for SHORT).
6. **Case-insensitive direction**: `"long"` → `.upper()` → `"LONG"`. Normalize early.
7. **Max score overflow**: If base(15) + gradient(10) + extreme(5) = 30 = max_score, no overflow. But with custom config, `min()` cap applies.

### Existing Scorer Patterns to Follow

| Scorer | File | State | Max Pts |
|--------|------|-------|---------|
| EMA Gradient | `backend/core/indicators/ema_gradient.py` | Stateless | 25 |
| VWAP Pullback | `backend/core/indicators/vwap_pullback_scorer.py` | Stateless | 15 |
| Base Confidence | `backend/core/confidence_engine.py` | Stateless | 90 |
| **OBI Gradient** | `backend/core/obi_gradient_scorer.py` | **Stateful** | **30** |

Key differences: OBI Gradient Scorer is in `backend/core/` (NOT `backend/core/indicators/`) because it's an order-flow scorer, not a technical indicator. It's stateful like `VolumeDeltaCalculator`.

### Testing Pattern

- Create `tests/test_obi_gradient_scorer.py` (new file).
- **Helpers**: `_make_scorer()` to create with default config, `_ts(offset)` to create timestamps relative to a base.
- **Test gradient by calling `update_and_score` multiple times** with different OBI values and timestamps to build up history.
- **Mock session** for `from_database` tests (use `SimpleNamespace` for rows).
- Use `pytest.approx` for float comparisons on gradient_value.
- Run full regression after: `python -m pytest --tb=short -q`.

### Project Structure Notes

- `backend/core/obi_gradient_scorer.py` — NEW file. OBIGradientConfig, OBIGradientResult, OBIGradientScorer
- `database/seeds/obi_scoring_config.sql` — NEW file. 7 config params in 'obi_scoring' category
- `database/schemas/migrations/NNN_add_obi_scoring_config.sql` — NEW file. Idempotent INSERT
- `tests/test_obi_gradient_scorer.py` — NEW file. ~20 tests
- `backend/core/obi_engine.py` — NOT MODIFIED (Story 12.1, may not exist yet)
- `backend/core/confidence_engine.py` — NOT MODIFIED (Story 13.1 integrates later)

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 12 — Story 12.3 requirements]
- [Source: _bmad-output/planning-artifacts/architecture.md — 6-Dimension Scoring: Order Flow 30%]
- [Source: _bmad-output/implementation-artifacts/12-1-obi-calculation-from-5-level-depth.md — OBIResult definition]
- [Source: _bmad-output/implementation-artifacts/12-2-volume-delta-calculation-60-second-window.md — Stateful engine pattern, rolling window deque]
- [Source: backend/core/indicators/ema_gradient.py — EMAGradientScorer pattern (Config/Result/Scorer)]
- [Source: backend/core/indicators/vwap_pullback_scorer.py — VWAPPullbackScorer pattern]
- [Source: backend/core/confidence_engine.py — BaseConfidenceScorer, ConfidenceResult breakdown]
- [Source: database/seeds/orb_risk_config.sql — Seed file pattern]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None — all 28 tests passed on first implementation.

### Completion Notes List
- 32 tests in tests/test_obi_gradient_scorer.py covering all 11 ACs
- 3-component scoring: base (15pts) + gradient (10pts) + extreme (5pts) = 30pts max
- Stateful scorer with per-symbol OBI history deque (5-second lookback)
- Decoupled from OBIResult — accepts obi_value: float directly
- Direction check: LONG requires OBI >= 0.3, SHORT requires OBI <= -0.3
- Gradient: current OBI - oldest OBI in window; LONG needs > 0, SHORT needs < 0
- Extreme bonus: |OBI| >= 0.6
- Total capped at max_score (30)
- 7 config params in 'obi_scoring' category
- Migration 026 (024=12.1, 025=12.2)
- 2503 regression tests pass, 0 failures

### Change Log
- `backend/core/obi_gradient_scorer.py`: NEW — OBIGradientConfig, OBIGradientResult, OBIGradientScorer
- `database/seeds/obi_scoring_config.sql`: NEW — 7 config params in 'obi_scoring' category
- `database/schemas/migrations/026_add_obi_scoring_config.sql`: NEW — idempotent INSERT
- `tests/test_obi_gradient_scorer.py`: NEW — 32 tests covering all ACs

#### Review Changes
- H1/H2: Moved history pruning BEFORE direction check so stale entries are cleaned on every call (not just match paths). Prevents stale gradient data accumulation.
- M3: Added `TestLookbackWindowExpiry` (2 tests) — verifies old entries pruned beyond 5-second lookback.
- H2 test: Added `TestStaleHistoryPruned` — verifies prune runs on non-match paths.
- Added `TestPartialDBConfig` — verifies partial DB params with defaults for rest.
- L5/L6/L7: Accepted — seed/migration duplication is project pattern, bare except is acceptable with warning log, test count is sufficient.

### File List
- backend/core/obi_gradient_scorer.py (NEW)
- database/seeds/obi_scoring_config.sql (NEW)
- database/schemas/migrations/026_add_obi_scoring_config.sql (NEW)
- tests/test_obi_gradient_scorer.py (NEW)
