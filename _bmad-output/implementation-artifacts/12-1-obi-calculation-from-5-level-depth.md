# Story 12.1: OBI Calculation from 5-Level Depth

Status: done

## Story

As a trading algorithm,
I want Order Book Imbalance (OBI) calculated from 5-level bid/ask depth,
so that I can measure institutional buying/selling pressure.

## Acceptance Criteria

1. **Given** 5-level market depth data is available as `DepthData` (from Story 1.5), **When** `OBICalculator.calculate(depth)` is called, **Then** it sums bid quantities (levels 0-4) and ask quantities (levels 0-4), and computes `OBI = (Bid Qty - Ask Qty) / (Bid Qty + Ask Qty)`, returning an `OBIResult` with `obi_value` in range [-1.0, +1.0].

2. **Given** OBI > +0.3, **When** the signal is classified, **Then** `signal = "STRONG_BUY"`.

3. **Given** OBI < -0.3, **When** the signal is classified, **Then** `signal = "STRONG_SELL"`.

4. **Given** -0.3 <= OBI <= +0.3, **When** the signal is classified, **Then** `signal = "NEUTRAL"` (or "BUY"/"SELL" for intermediate ranges per config).

5. **Given** `OBICalculator.calculate()` is called twice within the same second for the same symbol, **When** the depth timestamp hasn't changed, **Then** the cached result is returned (no recalculation).

6. **Given** both bid and ask total quantities are 0 (empty book), **When** OBI is calculated, **Then** `obi_value = 0.0` and `signal = "NEUTRAL"` — division by zero is handled gracefully.

7. **Given** OBI config exists in `system_config` (category = 'obi'), **When** `OBIConfig.from_database(session)` is called, **Then** it loads `obi_strong_threshold` (default 0.3) and `obi_cache_ttl_seconds` (default 1) from the database.

8. **Given** OBI config does not exist in the database, **When** `OBIConfig.from_database()` fails, **Then** it falls back to hardcoded defaults (strong_threshold=0.3, cache_ttl=1).

9. **Given** an `OBIResult` is returned, **When** downstream consumers inspect it, **Then** it contains: `symbol`, `timestamp`, `obi_value`, `signal`, `bid_total`, `ask_total` — all fields needed by Story 12.3 (OBI Gradient Scoring).

10. **Given** the OBI engine is initialized, **When** `clear_cache()` is called, **Then** all cached results are purged.

## Tasks / Subtasks

- [x] Task 1: Create `OBIConfig` frozen dataclass (AC: #7, #8)
  - [x] 1.1 Module-level defaults: `DEFAULT_OBI_STRONG_THRESHOLD = 0.3`, `DEFAULT_OBI_CACHE_TTL_SECONDS = 1`
  - [x] 1.2 `_DB_PARAM_MAP`: `{"obi_strong_threshold": "strong_threshold", "obi_cache_ttl_seconds": "cache_ttl_seconds"}`
  - [x] 1.3 `OBIConfig` fields: `strong_threshold: float = 0.3`, `cache_ttl_seconds: int = 1`
  - [x] 1.4 `defaults()` classmethod returns `cls()`
  - [x] 1.5 `from_database(session)` classmethod — category `'obi'`, try/except with fallback
- [x] Task 2: Create `OBIResult` frozen dataclass (AC: #9)
  - [x] 2.1 Fields: `symbol: str`, `timestamp: float`, `obi_value: float`, `signal: str`, `bid_total: int`, `ask_total: int`
- [x] Task 3: Create `OBICalculator` class (AC: #1, #2, #3, #4, #5, #6, #10)
  - [x] 3.1 `__init__(self, config: OBIConfig | None = None)` — stores config, initializes `_cache: dict[str, tuple[float, OBIResult]]`
  - [x] 3.2 `calculate(self, depth: DepthData) -> OBIResult` — sum bids, sum asks, compute OBI, classify signal, cache result
  - [x] 3.3 Division-by-zero guard: if `bid_total + ask_total == 0` → `obi_value = 0.0`, `signal = "NEUTRAL"`
  - [x] 3.4 Caching: key = `depth.symbol`, check if `depth.timestamp == cached_timestamp` → return cached
  - [x] 3.5 Signal classification: `>= strong_threshold` → STRONG_BUY, `<= -strong_threshold` → STRONG_SELL, else NEUTRAL
  - [x] 3.6 `clear_cache(self)` — empties `_cache` dict
- [x] Task 4: Create database seed and migration (AC: #7)
  - [x] 4.1 `database/seeds/obi_config.sql` — 2 config params in category `'obi'`
  - [x] 4.2 `database/schemas/migrations/024_add_obi_config.sql` — idempotent INSERT
- [x] Task 5: Create comprehensive tests (all ACs)
  - [x] 5.1 OBIConfig defaults: strong_threshold=0.3, cache_ttl=1 (AC #8)
  - [x] 5.2 OBIConfig from_database: loads params from DB mock (AC #7)
  - [x] 5.3 OBIConfig from_database fallback: returns defaults on DB error (AC #8)
  - [x] 5.4 Calculate OBI: balanced book → obi_value ≈ 0.0 (AC #1)
  - [x] 5.5 Calculate OBI: heavy bids → obi_value > 0 (AC #1)
  - [x] 5.6 Calculate OBI: heavy asks → obi_value < 0 (AC #1)
  - [x] 5.7 Signal STRONG_BUY: OBI > +0.3 (AC #2)
  - [x] 5.8 Signal STRONG_SELL: OBI < -0.3 (AC #3)
  - [x] 5.9 Signal NEUTRAL: -0.3 <= OBI <= +0.3 (AC #4)
  - [x] 5.10 Caching: same timestamp returns cached result (AC #5)
  - [x] 5.11 Caching: new timestamp recalculates (AC #5)
  - [x] 5.12 Division by zero: empty book → obi_value=0.0, NEUTRAL (AC #6)
  - [x] 5.13 OBIResult fields: all required fields present (AC #9)
  - [x] 5.14 clear_cache: empties cache dict (AC #10)
  - [x] 5.15 Boundary: OBI exactly +0.3 → STRONG_BUY (inclusive)
  - [x] 5.16 Boundary: OBI exactly -0.3 → STRONG_SELL (inclusive)
  - [x] 5.17 Custom config: threshold=0.5 changes signal boundaries
  - [x] 5.18 Existing depth_websocket tests pass (no regression)

## Dev Notes

### Critical Architecture Constraints

- **File location**: Create NEW `backend/core/obi_engine.py`. Follows the per-engine file pattern (`rsi_engine.py`, `atr_engine.py`, `vwap_engine.py`). Stories 12.2-12.4 will add separate files or extend this one.
- **Pure engine pattern**: `OBICalculator` receives `DepthData`, returns `OBIResult`. Does NOT query the database, subscribe to WebSocket, or place orders. The caller provides all data.
- **Frozen dataclass**: `OBIConfig` and `OBIResult` use `@dataclass(frozen=True)`.
- **Import DepthData from service layer**: `from backend.services.depth_websocket_manager import DepthData, DepthLevel`. These are NOT frozen — they're regular dataclasses used as input.
- **No database persistence table**: Story 12.1 only calculates OBI. The `order_flow_log` table for persistence will be created in a later story (12.3 scoring). Story 12.1 only adds config params to `system_config`.
- **Caching per symbol by timestamp**: Depth updates arrive ~100/sec but OBI is meaningful per second. Cache by `(symbol, timestamp)` to avoid redundant calculation.

### DepthData Input Format (from Story 1.5)

```python
# backend/services/depth_websocket_manager.py — already exists
@dataclass
class DepthLevel:
    price: float
    quantity: int

@dataclass
class DepthData:
    symbol: str
    timestamp: float          # Unix timestamp from FYERS
    bids: list[DepthLevel]    # Always 5 levels, index 0 = best bid
    asks: list[DepthLevel]    # Always 5 levels, index 0 = best ask
```

### OBI Formula

```
bid_total = sum(level.quantity for level in depth.bids)  # 5 levels
ask_total = sum(level.quantity for level in depth.asks)  # 5 levels

if bid_total + ask_total == 0:
    obi_value = 0.0
else:
    obi_value = (bid_total - ask_total) / (bid_total + ask_total)

# Range: -1.0 (all asks) to +1.0 (all bids)
```

### Signal Classification

```python
if obi_value >= config.strong_threshold:     # >= 0.3
    signal = "STRONG_BUY"
elif obi_value <= -config.strong_threshold:  # <= -0.3
    signal = "STRONG_SELL"
else:
    signal = "NEUTRAL"
```

### Implementation Reference

```python
# backend/core/obi_engine.py

import logging
from dataclasses import dataclass
from backend.services.depth_websocket_manager import DepthData

logger = logging.getLogger(__name__)

DEFAULT_OBI_STRONG_THRESHOLD = 0.3
DEFAULT_OBI_CACHE_TTL_SECONDS = 1

_DB_PARAM_MAP: dict[str, str] = {
    "obi_strong_threshold": "strong_threshold",
    "obi_cache_ttl_seconds": "cache_ttl_seconds",
}

@dataclass(frozen=True)
class OBIConfig:
    strong_threshold: float = DEFAULT_OBI_STRONG_THRESHOLD
    cache_ttl_seconds: int = DEFAULT_OBI_CACHE_TTL_SECONDS

    @classmethod
    def defaults(cls) -> "OBIConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "OBIConfig":
        from sqlalchemy import text
        try:
            result = session.execute(
                text("SELECT parameter_name, parameter_value, data_type "
                     "FROM system_config WHERE category = 'obi'")
            ).fetchall()
        except Exception:
            logger.warning("Failed to load OBI config from DB, using defaults")
            return cls.defaults()
        if not result:
            return cls.defaults()
        kwargs = {}
        for row in result:
            field = _DB_PARAM_MAP.get(row.parameter_name)
            if field == "strong_threshold":
                kwargs["strong_threshold"] = float(row.parameter_value)
            elif field == "cache_ttl_seconds":
                kwargs["cache_ttl_seconds"] = int(row.parameter_value)
        return cls(**kwargs)

@dataclass(frozen=True)
class OBIResult:
    symbol: str
    timestamp: float
    obi_value: float
    signal: str       # "STRONG_BUY", "STRONG_SELL", "NEUTRAL"
    bid_total: int
    ask_total: int

class OBICalculator:
    def __init__(self, config: OBIConfig | None = None) -> None:
        self.config = config if config is not None else OBIConfig.defaults()
        self._cache: dict[str, tuple[float, OBIResult]] = {}

    def calculate(self, depth: DepthData) -> OBIResult:
        # Check cache
        cached = self._cache.get(depth.symbol)
        if cached and cached[0] == depth.timestamp:
            return cached[1]

        bid_total = sum(level.quantity for level in depth.bids)
        ask_total = sum(level.quantity for level in depth.asks)

        if bid_total + ask_total == 0:
            obi_value = 0.0
        else:
            obi_value = (bid_total - ask_total) / (bid_total + ask_total)

        # Classify signal
        if obi_value >= self.config.strong_threshold:
            signal = "STRONG_BUY"
        elif obi_value <= -self.config.strong_threshold:
            signal = "STRONG_SELL"
        else:
            signal = "NEUTRAL"

        result = OBIResult(
            symbol=depth.symbol,
            timestamp=depth.timestamp,
            obi_value=obi_value,
            signal=signal,
            bid_total=bid_total,
            ask_total=ask_total,
        )
        self._cache[depth.symbol] = (depth.timestamp, result)
        return result

    def clear_cache(self) -> None:
        self._cache.clear()
```

### Seed File Config Params

Category: `obi`

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('obi_strong_threshold', '0.3', 'float', 'obi', 0.1, 0.9, '0.3', 'OBI threshold for strong buy/sell pressure signal', TRUE),
    ('obi_cache_ttl_seconds', '1', 'int', 'obi', 1, 10, '1', 'Seconds to cache OBI result per symbol before recalculating', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Migration Numbering

Actual: `024_add_obi_config.sql` (022 taken by Story 11.2, 023 by Story 11.3). Same content as seed file with idempotent INSERT.

### Testing Pattern

- **Create `tests/test_obi_engine.py`** — separate file for OBI tests.
- **Construct `DepthData` directly** — use `DepthData(symbol=..., timestamp=..., bids=[DepthLevel(...)]*5, asks=[DepthLevel(...)]*5)`.
- **Test exact OBI values**: e.g., bids total=700, asks total=300 → OBI = 400/1000 = 0.4 → STRONG_BUY.
- **Test caching with same/different timestamps**.
- **Mock session for from_database tests** — use `MagicMock()` with `.execute().fetchall()`.
- **Existing depth WS tests** (32 tests in `test_depth_websocket_manager.py`) must pass unchanged.

### Test Data Examples

```python
# Balanced book: OBI = 0.0, NEUTRAL
bids = [DepthLevel(100.0, 100)] * 5  # total = 500
asks = [DepthLevel(101.0, 100)] * 5  # total = 500
# OBI = (500-500)/(500+500) = 0.0

# Strong buy pressure: OBI = 0.6, STRONG_BUY
bids = [DepthLevel(100.0, 200)] * 5  # total = 1000
asks = [DepthLevel(101.0, 50)] * 5   # total = 250
# OBI = (1000-250)/(1000+250) = 750/1250 = 0.6

# Strong sell pressure: OBI = -0.6, STRONG_SELL
bids = [DepthLevel(100.0, 50)] * 5   # total = 250
asks = [DepthLevel(101.0, 200)] * 5  # total = 1000
# OBI = (250-1000)/(250+1000) = -750/1250 = -0.6

# Empty book: OBI = 0.0, NEUTRAL (division by zero guard)
bids = [DepthLevel(0.0, 0)] * 5
asks = [DepthLevel(0.0, 0)] * 5
```

### Edge Cases to Handle

1. **Division by zero**: Both totals = 0 → `obi_value = 0.0`, `signal = "NEUTRAL"`.
2. **Boundary at ±0.3**: Inclusive (`>=` / `<=`) — OBI of exactly 0.3 → STRONG_BUY.
3. **Cache miss on new symbol**: First calculation always runs, caches result.
4. **Cache invalidation on new timestamp**: Same symbol, different timestamp → recalculate.
5. **Config strong_threshold = 0**: Everything becomes STRONG_BUY or STRONG_SELL. Allow — validation is at DB level.

### Downstream Consumers (Future Stories)

- **Story 12.3** (OBI Gradient Scoring): Will consume `OBIResult.obi_value` to compute gradient over 5-second window and award up to 30 confidence points.
- **Story 12.5** (Momentum Death Exit): Uses volume delta (12.2), not OBI directly.
- **Story 13.1** (6-Dimension Integration): OBI score feeds into 30% order_flow dimension.

### Project Structure Notes

- `backend/core/obi_engine.py` — NEW file. OBIConfig, OBIResult, OBICalculator
- `database/seeds/obi_config.sql` — NEW file. 2 config params in 'obi' category
- `database/schemas/migrations/024_add_obi_config.sql` — NEW file. Idempotent INSERT
- `tests/test_obi_engine.py` — NEW file. Comprehensive OBI tests
- `backend/services/depth_websocket_manager.py` — NOT MODIFIED (provides DepthData input)

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 12 — Story 12.1 OBI Calculation]
- [Source: _bmad-output/planning-artifacts/architecture.md — Order Flow Integration, 6-Dimension Scoring]
- [Source: backend/services/depth_websocket_manager.py — DepthData, DepthLevel (Story 1.5)]
- [Source: backend/core/indicators/rsi_engine.py — Config/Result/Calculator pattern reference]
- [Source: backend/core/indicators/atr_engine.py — Indicator engine pattern reference]
- [Source: database/schemas/system_config.sql — system_config table for OBI params]
- [Source: tests/test_depth_websocket_manager.py — 32 existing depth tests (no regression)]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None — all 19 tests passed on first implementation.

### Completion Notes List
- 21 tests in tests/test_obi_engine.py covering all 10 ACs
- Pure engine: receives DepthData, returns OBIResult with obi_value, signal, totals
- OBI = (Bid Qty - Ask Qty) / (Bid Qty + Ask Qty), range [-1.0, +1.0]
- Signal classification: >= 0.3 → STRONG_BUY, <= -0.3 → STRONG_SELL, else NEUTRAL
- Caching by (symbol, timestamp) — same timestamp returns cached result
- Division-by-zero guard: empty book → obi_value=0.0, NEUTRAL
- Added _OBI_TYPE_MAP for type-safe from_database parsing with try/except per-param
- Migration 024 (022 taken by Story 11.2, 023 by Story 11.3)
- 2446 regression tests pass, 0 failures

### Change Log
- `backend/core/obi_engine.py`: NEW — OBIConfig, OBIResult, OBICalculator
- `database/seeds/obi_config.sql`: NEW — 2 config params in 'obi' category
- `database/schemas/migrations/024_add_obi_config.sql`: NEW — idempotent INSERT
- `tests/test_obi_engine.py`: NEW — 21 tests covering all ACs

#### Review Changes
- M1: Added comment clarifying `cache_ttl_seconds` is for orchestrator-level cache invalidation timing (not used internally by calculator)
- M2: Fixed stale migration number references in Dev Notes (022 → 024)
- M3: Added 2 tests for partial DB config (only threshold present, only cache_ttl present)
- L1: Accepted — shared DepthLevel references in boundary tests are harmless
- L2: Accepted — implementation correctly uses `_OBI_TYPE_MAP` instead of querying `data_type` column

### File List
- backend/core/obi_engine.py (NEW)
- database/seeds/obi_config.sql (NEW)
- database/schemas/migrations/024_add_obi_config.sql (NEW)
- tests/test_obi_engine.py (NEW)
