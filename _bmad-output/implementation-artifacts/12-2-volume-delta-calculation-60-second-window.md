# Story 12.2: Volume Delta Calculation (60-Second Window)

Status: done

## Story

As a trading algorithm,
I want volume delta (aggressive buy vs sell) tracked over 60-second rolling windows,
so that I can see directional order flow for trade confirmation and momentum death detection.

## Acceptance Criteria

1. **Given** a `TickData` (ltp, cumulative volume, timestamp) and a `DepthData` snapshot (best bid/ask), **When** `VolumeDeltaCalculator.update(tick, depth)` is called, **Then** it computes per-tick volume as `tick.volume - previous_cumulative_volume`, classifies it as aggressive BUY or SELL by comparing ltp to bid/ask, and returns a `VolumeDeltaResult`.

2. **Given** `tick.ltp >= depth.asks[0].price` (trade at or above best ask), **When** the trade is classified, **Then** the per-tick volume is classified as **aggressive BUY** (buyer lifting the ask).

3. **Given** `tick.ltp <= depth.bids[0].price` (trade at or below best bid), **When** the trade is classified, **Then** the per-tick volume is classified as **aggressive SELL** (seller hitting the bid).

4. **Given** `tick.ltp` is between best bid and best ask (inside the spread), **When** the trade is classified, **Then** it uses mid-price `(best_bid + best_ask) / 2`: above mid → BUY, below mid → SELL, exactly at mid → SELL (conservative default for long signals).

5. **Given** classified trades are accumulated in a rolling window, **When** the result is returned, **Then** `volume_delta = aggressive_buy_volume - aggressive_sell_volume` computed over the last `window_seconds` (default 60) seconds only. Trades older than the window are excluded.

6. **Given** `volume_delta > 0`, **When** the signal is interpreted, **Then** it indicates net buying pressure (bullish). **Given** `volume_delta < 0`, **Then** net selling pressure (bearish). **Given** `volume_delta == 0`, **Then** neutral.

7. **Given** the first tick for a symbol is received, **When** there is no previous cumulative volume baseline, **Then** the tick establishes the baseline. Per-tick volume is 0 (no classification), and the result shows `tick_count=0` with zero delta.

8. **Given** `VolumeDeltaConfig` exists in `system_config` (category = `'volume_delta'`), **When** `VolumeDeltaConfig.from_database(session)` is called, **Then** it loads `volume_delta_window_seconds` (int, default 60). Fallback to hardcoded defaults on error.

9. **Given** a `VolumeDeltaResult` is returned, **When** downstream consumers inspect it, **Then** it contains: `symbol`, `timestamp`, `aggressive_buy_volume` (int), `aggressive_sell_volume` (int), `volume_delta` (int), `window_seconds` (int), `tick_count` (int) — all fields needed by Story 12.5 (Momentum Death Exit).

10. **Given** the calculator is tracking multiple symbols, **When** `update()` is called for symbol A, **Then** only symbol A's window is affected. Symbol B's state is independent.

11. **Given** `clear(symbol)` is called, **When** the window for that symbol is checked, **Then** it is empty. **Given** `clear_all()` is called, **Then** all symbol windows and baselines are purged.

## Tasks / Subtasks

- [x] Task 1: Create `VolumeDeltaConfig` frozen dataclass (AC: #8)
  - [x] 1.1 Module-level defaults: `_DEFAULT_VOLUME_DELTA_WINDOW_SECONDS = 60`
  - [x] 1.2 `_VOLUME_DELTA_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x] 1.3 `VolumeDeltaConfig` frozen dataclass with field: `window_seconds: int = 60`
  - [x] 1.4 `defaults()` classmethod, `from_database(session)` classmethod with try/except fallback
- [x] Task 2: Create `VolumeDeltaResult` frozen dataclass (AC: #9)
  - [x] 2.1 Fields: `symbol` (str), `timestamp` (float), `aggressive_buy_volume` (int), `aggressive_sell_volume` (int), `volume_delta` (int), `window_seconds` (int), `tick_count` (int)
- [x] Task 3: Create `VolumeDeltaCalculator` stateful engine class (AC: #1, #2, #3, #4, #5, #6, #7, #10, #11)
  - [x] 3.1 `__init__(self, config: VolumeDeltaConfig | None = None)` — stores config, initializes `_windows: dict[str, deque]` and `_prev_volumes: dict[str, int]`
  - [x] 3.2 `update(self, tick: TickData, depth: DepthData) -> VolumeDeltaResult` — main entry point
  - [x] 3.3 Per-tick volume computation: `tick_vol = tick.volume - self._prev_volumes.get(symbol, tick.volume)`, update `_prev_volumes[symbol] = tick.volume`
  - [x] 3.4 Trade classification: `_classify_trade(self, ltp: float, best_bid: float, best_ask: float) -> str` returns `"BUY"`, `"SELL"`
  - [x] 3.5 Rolling window management: append `(timestamp, buy_vol, sell_vol)` to `_windows[symbol]`, prune entries older than `window_seconds`
  - [x] 3.6 Aggregation: sum buy_vol and sell_vol across window entries, compute delta
  - [x] 3.7 First-tick baseline: if no previous volume exists, set baseline and return zero-delta result with `tick_count=0`
  - [x] 3.8 `clear(self, symbol: str)` — remove symbol from `_windows` and `_prev_volumes`
  - [x] 3.9 `clear_all(self)` — empty all tracking state
- [x] Task 4: Create database seed and migration (AC: #8)
  - [x] 4.1 `database/seeds/volume_delta_config.sql` — 1 config param in category `'volume_delta'`
  - [x] 4.2 `database/schemas/migrations/025_add_volume_delta_config.sql` — idempotent INSERT (024 taken by Story 12.1 OBI config)
- [x] Task 5: Create comprehensive tests (all ACs)
  - [x] 5.1 VolumeDeltaConfig defaults: window_seconds=60 (AC #8)
  - [x] 5.2 VolumeDeltaConfig from_database: loads param from DB mock (AC #8)
  - [x] 5.3 VolumeDeltaConfig from_database fallback: returns defaults on DB error (AC #8)
  - [x] 5.4 VolumeDeltaConfig frozen immutability
  - [x] 5.5 Classify aggressive BUY: ltp >= best_ask (AC #2)
  - [x] 5.6 Classify aggressive SELL: ltp <= best_bid (AC #3)
  - [x] 5.7 Classify mid-price: ltp inside spread, above mid → BUY, below mid → SELL (AC #4)
  - [x] 5.8 Classify mid-price exactly at mid → SELL (conservative) (AC #4)
  - [x] 5.9 First tick establishes baseline, tick_count=0, delta=0 (AC #7)
  - [x] 5.10 Second tick classified correctly with per-tick volume (AC #1)
  - [x] 5.11 Positive delta: more buy volume than sell (AC #6)
  - [x] 5.12 Negative delta: more sell volume than buy (AC #6)
  - [x] 5.13 Rolling window: trades older than 60s excluded from delta (AC #5)
  - [x] 5.14 Multiple symbols tracked independently (AC #10)
  - [x] 5.15 clear(symbol) removes symbol state (AC #11)
  - [x] 5.16 clear_all() purges all state (AC #11)
  - [x] 5.17 Result has all expected fields (AC #9)
  - [x] 5.18 Custom config: window_seconds=30 works correctly
  - [x] 5.19 Zero per-tick volume (volume unchanged between ticks) → no classification added
  - [x] 5.20 Cumulative volume decrease (rare correction) → treated as 0, not negative

## Dev Notes

### Critical Architecture Constraints

- **File location**: Create NEW `backend/core/volume_delta_engine.py`. Follows the per-engine file pattern (`obi_engine.py`, `rsi_engine.py`, `atr_engine.py`). The architecture doc mentions `order_flow_analyzer.py` as a monolith, but actual implementation splits by engine — follow the split pattern.
- **Stateful engine**: Unlike OBI (stateless per-call), `VolumeDeltaCalculator` maintains internal state: rolling window deque and previous cumulative volume per symbol. This is necessary because volume delta is computed over a time window, not a single snapshot.
- **Pure engine pattern**: Receives `TickData` + `DepthData` as parameters. Does NOT subscribe to WebSocket, query the database, or place orders. The caller provides all data.
- **Frozen dataclasses**: `VolumeDeltaConfig` and `VolumeDeltaResult` MUST use `@dataclass(frozen=True)`. The calculator class itself is NOT frozen (it has mutable internal state).
- **Imports**: `from backend.services.websocket_manager import TickData` and `from backend.services.depth_websocket_manager import DepthData`.
- **No database persistence table**: Story 12.2 only calculates volume delta. The `order_flow_log` table for persistence is a future story. Story 12.2 only adds config params to `system_config`.

### TickData Input Format (from Story 1.4)

```python
# backend/services/websocket_manager.py — already exists
@dataclass
class TickData:
    symbol: str
    ltp: float         # Last Traded Price
    volume: int        # Cumulative vol_traded_today (NOT per-tick volume)
    timestamp: float   # Unix timestamp from FYERS
    open: float
    high: float
    low: float
    close: float       # Previous close
```

**CRITICAL**: `TickData.volume` is **cumulative** daily volume, NOT per-trade quantity. Per-tick volume must be computed as:
```python
tick_vol = tick.volume - self._prev_volumes.get(tick.symbol, tick.volume)
```
- First tick: `tick_vol = 0` (baseline established, no classification)
- Subsequent ticks: `tick_vol = current_cumulative - previous_cumulative`
- If `tick_vol <= 0`: skip classification (volume unchanged or rare correction)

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
    timestamp: float
    bids: list[DepthLevel]  # 5 levels, index 0 = best bid
    asks: list[DepthLevel]  # 5 levels, index 0 = best ask
```

Best bid = `depth.bids[0].price`, Best ask = `depth.asks[0].price`.

### Trade Classification Logic

```python
def _classify_trade(self, ltp: float, best_bid: float, best_ask: float) -> str:
    """Classify trade as aggressive BUY or SELL.

    - ltp >= best_ask → aggressive BUY (buyer lifting the ask)
    - ltp <= best_bid → aggressive SELL (seller hitting the bid)
    - Inside spread: compare to mid-price
    - Exactly at mid → SELL (conservative for long signals)
    """
    if ltp >= best_ask:
        return "BUY"
    if ltp <= best_bid:
        return "SELL"

    mid = (best_bid + best_ask) / 2.0
    if ltp > mid:
        return "BUY"
    return "SELL"  # ltp <= mid (includes exactly at mid)
```

### Rolling Window Implementation

```python
from collections import deque

class VolumeDeltaCalculator:
    def __init__(self, config: VolumeDeltaConfig | None = None):
        self.config = config if config is not None else VolumeDeltaConfig.defaults()
        self._windows: dict[str, deque[tuple[float, int, int]]] = {}
        # Each entry: (timestamp, buy_volume, sell_volume)
        self._prev_volumes: dict[str, int] = {}

    def update(self, tick: TickData, depth: DepthData) -> VolumeDeltaResult:
        symbol = tick.symbol

        # First-tick baseline
        if symbol not in self._prev_volumes:
            self._prev_volumes[symbol] = tick.volume
            if symbol not in self._windows:
                self._windows[symbol] = deque()
            return VolumeDeltaResult(
                symbol=symbol,
                timestamp=tick.timestamp,
                aggressive_buy_volume=0,
                aggressive_sell_volume=0,
                volume_delta=0,
                window_seconds=self.config.window_seconds,
                tick_count=0,
            )

        # Compute per-tick volume
        tick_vol = tick.volume - self._prev_volumes[symbol]
        self._prev_volumes[symbol] = tick.volume

        if symbol not in self._windows:
            self._windows[symbol] = deque()

        # Classify and add to window
        if tick_vol > 0:
            best_bid = depth.bids[0].price if depth.bids else 0.0
            best_ask = depth.asks[0].price if depth.asks else 0.0
            side = self._classify_trade(tick.ltp, best_bid, best_ask)
            buy_vol = tick_vol if side == "BUY" else 0
            sell_vol = tick_vol if side == "SELL" else 0
            self._windows[symbol].append((tick.timestamp, buy_vol, sell_vol))

        # Prune window
        cutoff = tick.timestamp - self.config.window_seconds
        while self._windows[symbol] and self._windows[symbol][0][0] < cutoff:
            self._windows[symbol].popleft()

        # Aggregate
        total_buy = sum(entry[1] for entry in self._windows[symbol])
        total_sell = sum(entry[2] for entry in self._windows[symbol])

        return VolumeDeltaResult(
            symbol=symbol,
            timestamp=tick.timestamp,
            aggressive_buy_volume=total_buy,
            aggressive_sell_volume=total_sell,
            volume_delta=total_buy - total_sell,
            window_seconds=self.config.window_seconds,
            tick_count=len(self._windows[symbol]),
        )
```

### Per-Tick Volume Edge Cases

1. **First tick for a symbol**: Establishes baseline. Returns zero-delta result with `tick_count=0`.
2. **Volume unchanged** (`tick_vol == 0`): No new trade occurred. Skip classification. Return current window aggregation as-is.
3. **Volume decrease** (`tick_vol < 0`): Rare exchange correction. Treat as 0 — do not classify. Update baseline.
4. **Empty depth** (no bids or asks): If `depth.bids` or `depth.asks` is empty, use price 0.0 for that side. This makes classification fall through to SELL (conservative). In practice, depth should always have 5 levels during market hours.

### Config Pattern (Follow Exactly)

```python
_DEFAULT_VOLUME_DELTA_WINDOW_SECONDS = 60

_VOLUME_DELTA_DB_PARAM_MAP: dict[str, str] = {
    "volume_delta_window_seconds": "window_seconds",
}
```

Module-level defaults, `_DB_PARAM_MAP` for database loading. Query scope: `WHERE category = 'volume_delta'`.

### Seed File Config Params

Category: `volume_delta`

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('volume_delta_window_seconds', '60', 'int', 'volume_delta', 30, 300, '60', 'Rolling window size in seconds for volume delta calculation', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Migration Numbering

Actual: `025_add_volume_delta_config.sql` (024 taken by Story 12.1 OBI config, 022 by Story 11.2, 023 by Story 11.3).

### Downstream Consumers (Future Stories)

- **Story 12.5** (Momentum Death Exit): Checks if `volume_delta` flips negative (for long) or positive (for short) — this is the primary consumer. It will call `calculator.update()` on each tick and check the sign of `volume_delta`.
- **Story 12.3** (OBI Gradient Scoring): Does NOT directly use volume delta, uses OBI from 12.1.
- **Story 13.1** (6-Dimension Integration): Volume delta feeds into the 30% order_flow dimension indirectly through OBI scoring.

### Dependency on Story 12.1 (OBI Engine)

Story 12.1 creates `OBICalculator` which processes `DepthData`. Story 12.2's `VolumeDeltaCalculator` also consumes `DepthData` (for bid/ask prices) but is completely independent of OBI. They are sibling engines that share the same input source but produce different outputs. No code dependency between them.

### Existing Volume Pattern Reference

The confidence engine (`backend/core/confidence_engine.py`) uses volume ratios for scoring. Story 11.2's `ORBBreakoutDetector` checks volume >= 120% of average. Story 12.2 uses a fundamentally different approach — classifying individual trades as buy/sell and summing over a time window, not comparing to averages.

### Testing Pattern

- **Create `tests/test_volume_delta_engine.py`** — separate file.
- **Construct real `TickData` and `DepthData` objects** — use helpers like `_make_tick(ltp, volume, timestamp)` and `_make_depth(best_bid, best_ask)`.
- **Use time.time() or fixed timestamps** for reproducible window tests.
- **Test rolling window by using timestamps**: set timestamps so that some entries are inside and some outside the window.
- **Mock session for from_database tests**.
- **Existing tests must pass unchanged** — no regressions.

### Test Data Examples

```python
# Helper functions
def _make_tick(ltp=100.5, volume=1000, timestamp=1000.0, symbol="RELIANCE"):
    return TickData(symbol=symbol, ltp=ltp, volume=volume, timestamp=timestamp,
                    open=100.0, high=101.0, low=99.0, close=99.5)

def _make_depth(best_bid=100.0, best_ask=101.0, symbol="RELIANCE", timestamp=1000.0):
    from backend.services.depth_websocket_manager import DepthLevel
    bids = [DepthLevel(best_bid - i * 0.5, 100) for i in range(5)]
    asks = [DepthLevel(best_ask + i * 0.5, 100) for i in range(5)]
    return DepthData(symbol=symbol, timestamp=timestamp, bids=bids, asks=asks)

# Scenario: Aggressive BUY
tick1 = _make_tick(ltp=100.0, volume=1000, timestamp=1000.0)  # baseline
tick2 = _make_tick(ltp=101.0, volume=1500, timestamp=1001.0)  # ltp >= ask, +500 buy
depth = _make_depth(best_bid=100.0, best_ask=101.0)
# tick_vol = 1500-1000 = 500, ltp=101.0 >= ask=101.0 → BUY
# Result: buy=500, sell=0, delta=+500

# Scenario: Rolling window expiry
tick_old = _make_tick(timestamp=900.0, volume=1000)   # baseline
tick_mid = _make_tick(timestamp=935.0, volume=1200)   # inside window at t=1000
tick_new = _make_tick(timestamp=1001.0, volume=1400)  # after 60s, old entries pruned
# At t=1001, window=[935, 1001], entry at 935 stays (1001-935=66... no wait)
# cutoff = 1001-60 = 941 → entry at 935 is PRUNED, entry at 1001 stays
```

### Project Structure Notes

- `backend/core/volume_delta_engine.py` — NEW file. VolumeDeltaConfig, VolumeDeltaResult, VolumeDeltaCalculator
- `database/seeds/volume_delta_config.sql` — NEW file. 1 config param in 'volume_delta' category
- `database/schemas/migrations/025_add_volume_delta_config.sql` — NEW file. Idempotent INSERT
- `tests/test_volume_delta_engine.py` — NEW file. Comprehensive volume delta tests
- `backend/services/websocket_manager.py` — NOT MODIFIED (provides TickData input)
- `backend/services/depth_websocket_manager.py` — NOT MODIFIED (provides DepthData input)

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 12 — Story 12.2 Volume Delta requirements]
- [Source: _bmad-output/planning-artifacts/prd.md — VOLUME_DELTA_WINDOW_SECONDS config param, order_flow_log schema]
- [Source: _bmad-output/planning-artifacts/architecture.md — Order Flow Integration, 6-Dimension Scoring]
- [Source: backend/services/websocket_manager.py:24-34 — TickData (ltp, cumulative volume)]
- [Source: backend/services/depth_websocket_manager.py:20-33 — DepthData, DepthLevel (bid/ask levels)]
- [Source: _bmad-output/implementation-artifacts/12-1-obi-calculation-from-5-level-depth.md — Sibling engine pattern, OBICalculator]
- [Source: backend/core/indicators/atr_engine.py — Indicator engine Config/Result/Calculator pattern]
- [Source: _bmad-output/implementation-artifacts/11-2-breakout-detection-with-volume-confirmation.md — Volume ratio pattern reference]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None — all 25 tests passed on first implementation.

### Completion Notes List
- 29 tests in tests/test_volume_delta_engine.py covering all 11 ACs
- Stateful engine: tracks cumulative volume baseline + rolling window per symbol
- Per-tick volume from cumulative delta: tick_vol = tick.volume - prev_volumes[symbol]
- Trade classification: ltp >= ask → BUY, ltp <= bid → SELL, inside spread → mid-price comparison, at mid → SELL (conservative)
- Empty depth guard: bid=0, ask=0 → conservative SELL classification
- 60-second rolling window with deque pruning (strict < cutoff, boundary entries retained)
- First tick = baseline (trade_size=0, tick_count=0)
- Zero/negative tick_vol → skip classification (no window entry added), baseline updated
- Multi-symbol independence with clear(symbol) and clear_all()
- Migration 025 (024 taken by Story 12.1)
- 2475 regression tests pass, 0 failures
- 2471 regression tests pass, 0 failures

### Change Log
- `backend/core/volume_delta_engine.py`: NEW — VolumeDeltaConfig, VolumeDeltaResult, VolumeDeltaCalculator
- `database/seeds/volume_delta_config.sql`: NEW — 1 config param in 'volume_delta' category
- `database/schemas/migrations/025_add_volume_delta_config.sql`: NEW — idempotent INSERT
- `tests/test_volume_delta_engine.py`: NEW — 29 tests covering all ACs

#### Review Changes
- M1: Added empty depth guard in `_classify_trade` — `best_bid == 0.0 and best_ask == 0.0` → SELL (conservative). Added `TestEmptyDepthConservative` test.
- M2: Added `test_baseline_updated_after_decrease` — verifies next tick after volume decrease uses updated baseline correctly.
- M3: Added `TestRollingWindowBoundary.test_trade_at_exact_cutoff_is_kept` — verifies trade at exactly `window_seconds` ago is retained (strict `<`).
- L1: Added `TestInvalidDBValue.test_invalid_value_uses_default` — verifies non-numeric DB value falls back to default.
- L2: Accepted — classification tested through `update()` is sufficient.
- L3: Accepted — duplicate frozen test is harmless.

### File List
- backend/core/volume_delta_engine.py (NEW)
- database/seeds/volume_delta_config.sql (NEW)
- database/schemas/migrations/025_add_volume_delta_config.sql (NEW)
- tests/test_volume_delta_engine.py (NEW)
