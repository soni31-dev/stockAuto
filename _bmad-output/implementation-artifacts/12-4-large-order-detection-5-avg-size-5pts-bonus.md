# Story 12.4: Large Order Detection (>5× Avg Size, +5pts Bonus)

Status: done

## Story

As a trading algorithm,
I want large orders detected and flagged with a confidence bonus,
so that institutional block trades are recognized.

## Acceptance Criteria

1. **Given** tick data is being processed, **When** `LargeOrderDetector.process_tick(tick)` is called, **Then** it computes per-tick volume as the delta between current and previous cumulative `TickData.volume` for that symbol (first tick establishes baseline with `trade_size=0`).

2. **Given** a 5-minute rolling window of trade sizes exists for a symbol, **When** a new tick arrives, **Then** the rolling average trade size is computed from all trades within the window, and entries older than `window_seconds` (default 300) are pruned.

3. **Given** the rolling average is known and `sample_count >= min_samples` (default 10), **When** `trade_size > threshold_multiplier × avg_trade_size` (default 5.0×), **Then** the trade is flagged as `is_large_order=True`.

4. **Given** a large order is detected and its direction aligns with the signal (BUY direction for LONG signal, SELL direction for SHORT signal), **When** the result is returned, **Then** `bonus_points = bonus_points_config` (default 5), `direction_aligned=True`.

5. **Given** a large order is detected but direction does NOT align with the signal (or direction is UNKNOWN), **When** the result is returned, **Then** `bonus_points=0`, `direction_aligned=False`.

6. **Given** `LargeOrderResult` is returned, **When** downstream consumers inspect it, **Then** it contains: `symbol`, `timestamp`, `trade_size` (int), `avg_trade_size` (float), `is_large_order` (bool), `direction` (str: BUY/SELL/UNKNOWN), `signal_direction` (str: LONG/SHORT/NONE), `direction_aligned` (bool), `bonus_points` (int), `price` (float — LTP at detection), `sample_count` (int).

7. **Given** large orders have been detected, **When** `get_recent_large_orders(symbol)` is called, **Then** it returns up to `max_recent` (default 50) most recent `LargeOrderResult` objects for that symbol, ordered newest-first.

8. **Given** `LargeOrderConfig` exists in `system_config` (category `large_order`), **When** config is loaded via `from_database(session)`, **Then** it reads 5 params: `threshold_multiplier` (float, 5.0), `window_seconds` (int, 300), `bonus_points` (int, 5), `min_samples` (int, 10), `max_recent` (int, 50) — with frozen-dataclass defaults fallback.

9. **Given** the first tick for a symbol, **When** `process_tick` is called, **Then** `trade_size=0`, `is_large_order=False` — the tick establishes the cumulative volume baseline.

10. **Given** insufficient samples in the rolling window (`sample_count < min_samples`), **When** a tick arrives with any trade size, **Then** `is_large_order=False` regardless of trade size (average is unreliable).

11. **Given** `clear(symbol)` or `clear_all()` is called, **When** the next tick arrives for that symbol, **Then** all history, previous volume, and previous LTP are reset — the tick acts as a new baseline.

12. **Given** trade direction is inferred from LTP change, **When** `tick.ltp > prev_ltp`, **Then** `direction="BUY"`; **When** `tick.ltp < prev_ltp`, **Then** `direction="SELL"`; **When** `tick.ltp == prev_ltp` or no previous LTP, **Then** `direction="UNKNOWN"`.

## Tasks / Subtasks

- [x] Task 1: Create `LargeOrderConfig` frozen dataclass (AC: #8)
  - [x] 1.1 Module-level defaults: `_DEFAULT_LARGE_ORDER_THRESHOLD_MULTIPLIER = 5.0`, `_DEFAULT_LARGE_ORDER_WINDOW_SECONDS = 300`, `_DEFAULT_LARGE_ORDER_BONUS_POINTS = 5`, `_DEFAULT_LARGE_ORDER_MIN_SAMPLES = 10`, `_DEFAULT_LARGE_ORDER_MAX_RECENT = 50`
  - [x] 1.2 `_LARGE_ORDER_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x] 1.3 `_LARGE_ORDER_TYPE_MAP` dict mapping field names to types
  - [x] 1.4 `LargeOrderConfig` frozen dataclass with 5 fields
  - [x] 1.5 `defaults()` and `from_database(session)` classmethods with per-param try/except parsing

- [x] Task 2: Create `LargeOrderResult` frozen dataclass (AC: #6)
  - [x] 2.1 Fields: `symbol` (str), `timestamp` (float), `trade_size` (int), `avg_trade_size` (float), `is_large_order` (bool), `direction` (str), `signal_direction` (str), `direction_aligned` (bool), `bonus_points` (int), `price` (float), `sample_count` (int)

- [x] Task 3: Create `LargeOrderDetector` stateful engine class (AC: #1-5, #7, #9-12)
  - [x] 3.1 `__init__(self, config: LargeOrderConfig | None = None)` — init config, `_prev_volumes: dict[str, int]`, `_prev_ltp: dict[str, float]`, `_trade_history: dict[str, deque]`, `_recent_large_orders: dict[str, deque]`
  - [x] 3.2 `process_tick(self, tick: TickData, signal_direction: str = "NONE") -> LargeOrderResult` — main entry point
  - [x] 3.3 Per-tick volume computation: `trade_size = tick.volume - prev_volume`; first tick → `trade_size=0` (baseline)
  - [x] 3.4 Direction inference from LTP: uptick → BUY, downtick → SELL, unchanged/first → UNKNOWN
  - [x] 3.5 Rolling window update: append `(timestamp, trade_size)`, prune entries older than `window_seconds`
  - [x] 3.6 Average calculation: `avg = sum(sizes) / count` when `count >= min_samples`, else `avg=0.0`
  - [x] 3.7 Large order detection: `trade_size > threshold_multiplier × avg_trade_size` AND `sample_count >= min_samples`
  - [x] 3.8 Direction alignment: BUY+LONG or SELL+SHORT → `direction_aligned=True`, `bonus_points=config.bonus_points`
  - [x] 3.9 Store large orders: append to `_recent_large_orders[symbol]` deque (maxlen=`max_recent`)
  - [x] 3.10 Skip zero/negative trade_size: `trade_size <= 0` → early return with `is_large_order=False`
  - [x] 3.11 `get_recent_large_orders(self, symbol: str) -> list[LargeOrderResult]` — return list from deque, newest first
  - [x] 3.12 `clear(symbol)` and `clear_all()` — reset all per-symbol state

- [x] Task 4: Create database seed and migration (AC: #8)
  - [x] 4.1 `database/seeds/large_order_config.sql` — 5 config params with `ON CONFLICT DO NOTHING`
  - [x] 4.2 Migration file `027_add_large_order_config.sql` — idempotent INSERT

- [x] Task 5: Create comprehensive tests (all ACs)
  - [x] 5.1 LargeOrderConfig: defaults, from_database, empty/error fallback, frozen (4 tests)
  - [x] 5.2 First tick baseline: trade_size=0, is_large_order=False (AC #1, #9)
  - [x] 5.3 Per-tick volume computation: cumulative delta correct (AC #1)
  - [x] 5.4 Zero/negative trade_size: skip (volume unchanged or correction) (AC #1)
  - [x] 5.5 Rolling window: old entries pruned past window_seconds (AC #2)
  - [x] 5.6 Average trade size: correct calculation over window (AC #2)
  - [x] 5.7 Large order detection: trade_size > 5× avg → is_large_order=True (AC #3)
  - [x] 5.8 Not large: trade_size <= 5× avg → is_large_order=False (AC #3)
  - [x] 5.9 Insufficient samples: is_large_order=False regardless (AC #10)
  - [x] 5.10 Direction aligned BUY+LONG: bonus=5 (AC #4)
  - [x] 5.11 Direction aligned SELL+SHORT: bonus=5 (AC #4)
  - [x] 5.12 Direction misaligned: bonus=0 (AC #5)
  - [x] 5.13 Direction UNKNOWN: bonus=0 (AC #5, #12)
  - [x] 5.14 Direction inference: uptick=BUY, downtick=SELL, unchanged=UNKNOWN (AC #12)
  - [x] 5.15 Result has all required fields (AC #6)
  - [x] 5.16 get_recent_large_orders: returns recent, newest-first, capped at max_recent (AC #7)
  - [x] 5.17 get_recent_large_orders: empty for symbol with no large orders (AC #7)
  - [x] 5.18 Multi-symbol independence: symbol A state separate from B (AC #1)
  - [x] 5.19 clear(symbol) and clear_all(): resets all per-symbol state (AC #11)
  - [x] 5.20 Custom config: different threshold_multiplier changes detection sensitivity
  - [x] 5.21 Case-insensitive signal_direction: "long" → "LONG" (robustness)
  - [x] 5.22 Boundary: trade_size exactly at 5× avg → NOT large (strict >, not >=)
  - [x] 5.23 Partial DB config: only some params in DB, rest use defaults

## Dev Notes

### Critical Architecture Constraints

- **File location**: Create NEW `backend/core/large_order_detector.py`. Do NOT modify `obi_engine.py`, `confidence_engine.py`, or any existing engine. This is a standalone detector for institutional trade identification.
- **Stateful engine pattern**: The detector maintains per-symbol state: previous cumulative volume, previous LTP, trade history deque, and recent large orders deque. Pattern matches `OBIGradientScorer` (Story 12.3) and planned `VolumeDeltaCalculator` (Story 12.2).
- **Frozen dataclasses**: `LargeOrderConfig` and `LargeOrderResult` MUST use `@dataclass(frozen=True)`.
- **Pure engine pattern**: Receives `TickData` via parameters. Does NOT query the database, subscribe to WebSocket, or place orders. The caller provides all data.
- **TickData.volume is cumulative**: `TickData.volume` = `vol_traded_today` from FYERS. Per-tick volume MUST be computed as `current_cumulative - previous_cumulative`. First tick for a symbol has `trade_size=0` (baseline only).
- **No DB persistence table**: This story only adds config params to `system_config`. No new tables for logging. The `order_flow_log` table is a future concern.
- **No integration**: Story 13.1 (6-Dimension Integration) will wire this detector into the confidence engine. This story only creates the standalone detector.
- **No dependency on Story 12.2**: The large order detector does NOT depend on `VolumeDeltaCalculator`. Both compute per-tick volume independently from cumulative TickData.volume. This is intentional — each can be developed and tested independently.

### TickData Input Format (from Story 1.5)

```python
# backend/services/websocket_manager.py — already exists
@dataclass
class TickData:
    """Parsed tick data from FyersDataSocket."""
    symbol: str
    ltp: float
    volume: int        # CUMULATIVE daily volume (vol_traded_today), NOT per-tick
    timestamp: float
    open: float
    high: float
    low: float
    close: float
```

### Per-Tick Volume Computation

```python
# CRITICAL: TickData.volume is cumulative
prev_vol = self._prev_volumes.get(tick.symbol)
self._prev_volumes[tick.symbol] = tick.volume

if prev_vol is None:
    trade_size = 0   # First tick — baseline established
else:
    trade_size = tick.volume - prev_vol

if trade_size <= 0:
    # Volume unchanged (no trade) or rare correction (reset)
    # Return early with is_large_order=False
    ...
```

### Trade Direction Inference

```python
# Direction from LTP change (uptick rule)
prev_ltp = self._prev_ltp.get(tick.symbol)
self._prev_ltp[tick.symbol] = tick.ltp

if prev_ltp is None or tick.ltp == prev_ltp:
    direction = "UNKNOWN"
elif tick.ltp > prev_ltp:
    direction = "BUY"      # Uptick → buyer initiated
else:
    direction = "SELL"     # Downtick → seller initiated
```

### Large Order Detection Logic

```python
# Rolling window management
if symbol not in self._trade_history:
    self._trade_history[symbol] = deque()
self._trade_history[symbol].append((tick.timestamp, trade_size))

# Prune old entries
cutoff = tick.timestamp - self.config.window_seconds
while self._trade_history[symbol] and self._trade_history[symbol][0][0] < cutoff:
    self._trade_history[symbol].popleft()

# Calculate average
hist = self._trade_history[symbol]
sample_count = len(hist)

if sample_count < self.config.min_samples:
    avg_trade_size = 0.0
    is_large = False
else:
    avg_trade_size = sum(s for _, s in hist) / sample_count
    is_large = trade_size > self.config.threshold_multiplier * avg_trade_size  # strict >

# Direction alignment
sd = signal_direction.upper()
direction_aligned = (
    (direction == "BUY" and sd == "LONG") or
    (direction == "SELL" and sd == "SHORT")
)
bonus = self.config.bonus_points if (is_large and direction_aligned) else 0
```

### Implementation Reference

```python
# backend/core/large_order_detector.py

import logging
from collections import deque
from dataclasses import dataclass

from backend.services.websocket_manager import TickData

logger = logging.getLogger(__name__)

# Module-level defaults
_DEFAULT_LARGE_ORDER_THRESHOLD_MULTIPLIER = 5.0
_DEFAULT_LARGE_ORDER_WINDOW_SECONDS = 300
_DEFAULT_LARGE_ORDER_BONUS_POINTS = 5
_DEFAULT_LARGE_ORDER_MIN_SAMPLES = 10
_DEFAULT_LARGE_ORDER_MAX_RECENT = 50

_LARGE_ORDER_DB_PARAM_MAP: dict[str, str] = {
    "large_order_threshold_multiplier": "threshold_multiplier",
    "large_order_window_seconds": "window_seconds",
    "large_order_bonus_points": "bonus_points",
    "large_order_min_samples": "min_samples",
    "large_order_max_recent": "max_recent",
}

_LARGE_ORDER_TYPE_MAP: dict[str, type] = {
    "threshold_multiplier": float,
    "window_seconds": int,
    "bonus_points": int,
    "min_samples": int,
    "max_recent": int,
}


@dataclass(frozen=True)
class LargeOrderConfig:
    """Configuration for large order detection."""

    threshold_multiplier: float = _DEFAULT_LARGE_ORDER_THRESHOLD_MULTIPLIER
    window_seconds: int = _DEFAULT_LARGE_ORDER_WINDOW_SECONDS
    bonus_points: int = _DEFAULT_LARGE_ORDER_BONUS_POINTS
    min_samples: int = _DEFAULT_LARGE_ORDER_MIN_SAMPLES
    max_recent: int = _DEFAULT_LARGE_ORDER_MAX_RECENT

    @classmethod
    def defaults(cls) -> "LargeOrderConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "LargeOrderConfig":
        from sqlalchemy import text

        try:
            rows = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'large_order'"
                )
            ).fetchall()
            params = {r.parameter_name: r.parameter_value for r in rows}
        except Exception:
            logger.warning("Failed to load large order config from DB, using defaults")
            return cls()

        if not params:
            return cls()

        kwargs: dict[str, object] = {}
        for db_name, field_name in _LARGE_ORDER_DB_PARAM_MAP.items():
            raw = params.get(db_name)
            if raw is not None:
                try:
                    target_type = _LARGE_ORDER_TYPE_MAP[field_name]
                    kwargs[field_name] = target_type(raw)
                except (ValueError, TypeError):
                    logger.warning("Invalid value for %s: %r", db_name, raw)
        return cls(**kwargs)
```

```python
@dataclass(frozen=True)
class LargeOrderResult:
    """Result of large order detection for a single tick."""

    symbol: str = ""
    timestamp: float = 0.0
    trade_size: int = 0
    avg_trade_size: float = 0.0
    is_large_order: bool = False
    direction: str = "UNKNOWN"          # "BUY", "SELL", "UNKNOWN"
    signal_direction: str = "NONE"      # "LONG", "SHORT", "NONE"
    direction_aligned: bool = False
    bonus_points: int = 0
    price: float = 0.0                  # LTP at detection
    sample_count: int = 0
```

```python
class LargeOrderDetector:
    """Detects institutional-size trades from tick data."""

    def __init__(self, config: LargeOrderConfig | None = None) -> None:
        self.config = config if config is not None else LargeOrderConfig.defaults()
        self._prev_volumes: dict[str, int] = {}
        self._prev_ltp: dict[str, float] = {}
        self._trade_history: dict[str, deque] = {}
        self._recent_large_orders: dict[str, deque] = {}

    def process_tick(self, tick: TickData, signal_direction: str = "NONE") -> LargeOrderResult:
        sd = signal_direction.upper()
        base = dict(symbol=tick.symbol, timestamp=tick.timestamp, price=tick.ltp, signal_direction=sd)

        # 1. Compute per-tick volume from cumulative
        prev_vol = self._prev_volumes.get(tick.symbol)
        self._prev_volumes[tick.symbol] = tick.volume
        if prev_vol is None:
            trade_size = 0  # First tick — baseline
        else:
            trade_size = tick.volume - prev_vol

        # 2. Infer direction from LTP change
        prev_ltp = self._prev_ltp.get(tick.symbol)
        self._prev_ltp[tick.symbol] = tick.ltp
        if prev_ltp is None or tick.ltp == prev_ltp:
            direction = "UNKNOWN"
        elif tick.ltp > prev_ltp:
            direction = "BUY"
        else:
            direction = "SELL"

        base["direction"] = direction

        # 3. Skip if no trade volume
        if trade_size <= 0:
            return LargeOrderResult(**base, trade_size=0)

        # 4. Update rolling window
        if tick.symbol not in self._trade_history:
            self._trade_history[tick.symbol] = deque()
        self._trade_history[tick.symbol].append((tick.timestamp, trade_size))

        # Prune old entries
        cutoff = tick.timestamp - self.config.window_seconds
        while self._trade_history[tick.symbol] and self._trade_history[tick.symbol][0][0] < cutoff:
            self._trade_history[tick.symbol].popleft()

        # 5. Calculate average
        hist = self._trade_history[tick.symbol]
        sample_count = len(hist)

        if sample_count < self.config.min_samples:
            avg_trade_size = 0.0
            is_large = False
        else:
            avg_trade_size = sum(s for _, s in hist) / sample_count
            is_large = trade_size > self.config.threshold_multiplier * avg_trade_size

        # 6. Direction alignment
        direction_aligned = (
            (direction == "BUY" and sd == "LONG") or
            (direction == "SELL" and sd == "SHORT")
        )
        bonus = self.config.bonus_points if (is_large and direction_aligned) else 0

        result = LargeOrderResult(
            **base,
            trade_size=trade_size,
            avg_trade_size=avg_trade_size,
            is_large_order=is_large,
            direction_aligned=direction_aligned,
            bonus_points=bonus,
            sample_count=sample_count,
        )

        # 7. Store if large
        if is_large:
            if tick.symbol not in self._recent_large_orders:
                self._recent_large_orders[tick.symbol] = deque(maxlen=self.config.max_recent)
            self._recent_large_orders[tick.symbol].appendleft(result)

        return result

    def get_recent_large_orders(self, symbol: str) -> list[LargeOrderResult]:
        """Return recent large orders for symbol, newest first."""
        dq = self._recent_large_orders.get(symbol)
        return list(dq) if dq else []

    def clear(self, symbol: str) -> None:
        """Reset all state for a symbol."""
        self._prev_volumes.pop(symbol, None)
        self._prev_ltp.pop(symbol, None)
        self._trade_history.pop(symbol, None)
        self._recent_large_orders.pop(symbol, None)

    def clear_all(self) -> None:
        """Reset all state for all symbols."""
        self._prev_volumes.clear()
        self._prev_ltp.clear()
        self._trade_history.clear()
        self._recent_large_orders.clear()
```

### Seed File Config Params

Category: `large_order`

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('large_order_threshold_multiplier', '5.0', 'float', 'large_order', 2.0, 20.0, '5.0', 'Multiplier for average trade size to flag as large order', TRUE),
    ('large_order_window_seconds', '300', 'integer', 'large_order', 60, 900, '300', 'Rolling window in seconds for average trade size calculation', TRUE),
    ('large_order_bonus_points', '5', 'integer', 'large_order', 0, 15, '5', 'Confidence bonus points when large order aligns with signal direction', TRUE),
    ('large_order_min_samples', '10', 'integer', 'large_order', 5, 50, '10', 'Minimum trades in window before large order detection activates', TRUE),
    ('large_order_max_recent', '50', 'integer', 'large_order', 10, 200, '50', 'Maximum recent large orders to retain per symbol for dashboard display', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Migration Numbering

Check `database/schemas/migrations/` at implementation time for the next available number. Current latest: 024. Stories 12.2 and 12.3 may add migrations before 12.4 if implemented first.

### Edge Cases to Handle

1. **First tick baseline**: `prev_vol` is None → `trade_size=0`. Must NOT count as a sample in the rolling window.
2. **Zero trade_size**: Volume unchanged between ticks → skip, don't add to window.
3. **Negative trade_size**: Rare volume correction/reset → treat as zero, skip.
4. **Insufficient samples**: `sample_count < min_samples` → never flag as large. Average is unreliable with few samples.
5. **Boundary at 5× exactly**: `trade_size == 5 × avg` → NOT large (uses strict `>`, not `>=`). This prevents the average trade from being its own "large order" in edge cases.
6. **Direction UNKNOWN**: LTP unchanged or first tick → `direction_aligned=False`, `bonus_points=0`. No bonus without clear direction.
7. **Case-insensitive signal_direction**: `"long"` → `.upper()` → `"LONG"`. Normalize early.
8. **Multi-symbol isolation**: Each symbol has independent state for prev_volume, prev_ltp, trade_history, and recent_large_orders.
9. **Recent large orders overflow**: `deque(maxlen=max_recent)` naturally drops oldest when full.
10. **Volume reset at market open**: If new day starts, first tick cumulative < previous → negative delta → skipped. Next tick establishes new baseline.

### How Large Order Detection Fits the Pipeline

```
TickData (from WebSocket)
     ↓
Story 12.4 (this): LargeOrderDetector.process_tick(tick, signal_direction) → LargeOrderResult
     ↓
Story 13.1 (future): ConfidenceEngine integrates bonus_points into order_flow dimension (30% weight)
                      Dashboard reads get_recent_large_orders() for display
```

### Existing Engine Patterns to Follow

| Engine | File | State | Pattern |
|--------|------|-------|---------|
| OBI Calculator | `backend/core/obi_engine.py` | Cache per symbol | Config/Result/Calculator |
| OBI Gradient | `backend/core/obi_gradient_scorer.py` | History deque | Config/Result/Scorer |
| Volume Delta | `backend/core/volume_delta_engine.py` | Cumulative tracking | Config/Result/Calculator |
| **Large Order** | `backend/core/large_order_detector.py` | **Cumulative + history** | **Config/Result/Detector** |

Key difference from other engines: Large Order Detector maintains BOTH cumulative volume tracking (like Volume Delta) AND a rolling history window (like OBI Gradient), plus a recent-results buffer for dashboard queries.

### Testing Pattern

- Create `tests/test_large_order_detector.py` (new file).
- **Helpers**: `_make_tick(symbol, ltp, volume, timestamp)` to create TickData with defaults for open/high/low/close. `_feed_ticks(detector, ticks, signal_direction)` to process a list of ticks.
- **Build up state by calling `process_tick` multiple times** with incrementing cumulative volumes and timestamps.
- **Mock session** for `from_database` tests (use `SimpleNamespace` for rows).
- Use `pytest.approx` for float comparisons on `avg_trade_size`.
- Run full regression after: `python -m pytest --tb=short -q`.

### Test Data Examples

```python
# Helper for creating TickData
def _make_tick(symbol="RELIANCE", ltp=100.0, volume=1000, timestamp=1000.0):
    return TickData(symbol=symbol, ltp=ltp, volume=volume, timestamp=timestamp,
                    open=100.0, high=100.0, low=100.0, close=100.0)

# Baseline: first tick
tick1 = _make_tick(volume=1000, timestamp=1.0)        # baseline, trade_size=0

# Normal trades (avg=100)
tick2 = _make_tick(volume=1100, ltp=101.0, timestamp=2.0)  # trade_size=100, BUY
tick3 = _make_tick(volume=1200, ltp=100.5, timestamp=3.0)  # trade_size=100, SELL
# ... repeat to reach min_samples (10)

# Large order: 600 >> 5×100=500
tick_large = _make_tick(volume=1800+600, ltp=102.0, timestamp=12.0)  # trade_size=600, BUY
# is_large_order=True, direction=BUY, if signal=LONG → bonus=5
```

### Project Structure Notes

- `backend/core/large_order_detector.py` — NEW file. LargeOrderConfig, LargeOrderResult, LargeOrderDetector
- `database/seeds/large_order_config.sql` — NEW file. 5 config params in 'large_order' category
- `database/schemas/migrations/NNN_add_large_order_config.sql` — NEW file. Idempotent INSERT
- `tests/test_large_order_detector.py` — NEW file. ~23 tests
- `backend/services/websocket_manager.py` — NOT MODIFIED (provides TickData input)
- `backend/core/obi_engine.py` — NOT MODIFIED
- `backend/core/confidence_engine.py` — NOT MODIFIED (Story 13.1 integrates later)

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 12 — Story 12.4 Large Order Detection]
- [Source: _bmad-output/planning-artifacts/architecture.md — Order Flow Integration, 6-Dimension Scoring]
- [Source: backend/services/websocket_manager.py — TickData (cumulative volume field)]
- [Source: _bmad-output/implementation-artifacts/12-2-volume-delta-calculation-60-second-window.md — Per-tick volume from cumulative, rolling window deque pattern]
- [Source: _bmad-output/implementation-artifacts/12-1-obi-calculation-from-5-level-depth.md — Config/Result/Calculator pattern]
- [Source: _bmad-output/implementation-artifacts/12-3-obi-gradient-scoring-0-3-15pts-max-30pts.md — Stateful scorer with history deque]
- [Source: database/schemas/system_config.sql — system_config table for config params]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

### Completion Notes List

- All 30 tests pass (GREEN phase complete)
- Full regression: 2537 passed, 2 skipped
- Migration numbered 027 (follows 026 from Story 12.3)

### Review Changes

- M2: Added `TestNegativeTradeNotInWindow` — verifies negative volume delta not added to rolling window
- M3: Added `TestInvalidDBValue` — verifies non-numeric DB value falls back to default
- L1: Removed unused `_build_history` helper
- Tests: 30 → 32, Regression: 2539 passed

### Change Log

- Created `backend/core/large_order_detector.py` — LargeOrderConfig, LargeOrderResult, LargeOrderDetector
- Created `database/seeds/large_order_config.sql` — 5 config params
- Created `database/schemas/migrations/027_add_large_order_config.sql` — idempotent INSERT
- Created `tests/test_large_order_detector.py` — 30 tests covering all 12 ACs

### File List

- `backend/core/large_order_detector.py` (NEW)
- `database/seeds/large_order_config.sql` (NEW)
- `database/schemas/migrations/027_add_large_order_config.sql` (NEW)
- `tests/test_large_order_detector.py` (NEW)
