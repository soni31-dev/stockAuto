# Story 4.5: Stop-Loss Calculation and Order Placement

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a trading algorithm,
I want stop-loss automatically calculated and placed with every entry order,
So that downside risk is always defined.

## Acceptance Criteria

1. **Given** a trade entry is approved with a detected pattern, **When** the entry order is prepared, **Then** stop-loss price is calculated at pattern-specific level (e.g., below Hammer low, above Shooting Star high) or ATR-based distance
2. **And** stop-loss price is validated: distance >= 0.5% and <= 5% of entry price (configurable via `sl_min_distance_pct`, `sl_max_distance_pct`)
3. **And** stop-loss is placed as a broker SL-M order via FYERS API (not just tracked in code)
4. **And** stop-loss order ID is stored in the `positions` table linked to the position record
5. **And** stop-loss placement failures (order rejection) trigger ERROR-level logging and `OrderResponse.success=False` is returned to the caller (actual position closure is the caller's responsibility — future trade_manager)
6. **And** stop-loss orders are placed via the specific account's FYERS connection (account isolation)
7. **And** the positions record includes `account_id`, `sl_price`, `sl_order_id`
8. **And** all stop-loss events are logged to audit trail with event_type `"SL_ORDER_PLACED"` or `"SL_ORDER_FAILED"`

## Tasks / Subtasks

- [x] Task 1: StopLossResult frozen dataclass + SL ATR config params (AC: #1, #2)
  - [x] 1.1 Add `BLOCK_SL_CALCULATION_FAILED = "SL_CALCULATION_FAILED"` constant alongside existing block reasons (line ~41)
  - [x] 1.2 Define `StopLossResult` in `backend/core/risk_manager.py` with fields: symbol, account_id, entry_price, sl_price, sl_distance, sl_distance_pct, direction, timeframe, sl_method, atr_value, atr_multiplier, valid, block_reason
  - [x] 1.3 All fields have defaults following frozen dataclass pattern from Stories 4.1-4.4
  - [x] 1.4 Add ATR multiplier fields to `RiskConfig`: `sl_atr_multiplier_5m` (1.5), `sl_atr_multiplier_15m` (1.5), `sl_atr_multiplier_1h` (2.0)
  - [x] 1.5 Add `_DB_PARAM_MAP` entries for ATR multiplier fields (`is_percentage=False`, convert as `float`)
  - [x] 1.6 Add SQL seeds for ATR multipliers to `risk_config.sql` and `account_config_defaults.sql`
  - [x] 1.7 Register ATR multiplier params in `ConfigResolver.PER_ACCOUNT_PARAMETERS`

- [x] Task 2: calculate_stop_loss() method on RiskManager (AC: #1, #2)
  - [x] 2.1 Method signature: `calculate_stop_loss(self, entry_price: Decimal, direction: str, timeframe: str, atr_value: Decimal | None = None, pattern_sl_level: Decimal | None = None, account_id: str = "", config: RiskConfig | None = None) -> StopLossResult`
  - [x] 2.2 ATR-based calculation: LONG → `entry - (atr × multiplier)`, SHORT → `entry + (atr × multiplier)`
  - [x] 2.3 Pattern-based: use `pattern_sl_level` directly when provided and produces valid distance
  - [x] 2.4 Priority: if `pattern_sl_level` is provided and produces valid distance (within min/max bounds), use it; else fall back to ATR-based; if neither available, block
  - [x] 2.5 Validate SL distance against `config.sl_min_distance_pct` and `config.sl_max_distance_pct` — reuse existing block reasons `BLOCK_SL_TOO_TIGHT`, `BLOCK_SL_TOO_WIDE`
  - [x] 2.6 Guard: `entry_price <= 0` → blocked with `BLOCK_SL_CALCULATION_FAILED`, direction not in `("LONG", "SHORT")` → blocked
  - [x] 2.7 Per-account config via optional `config` parameter (same pattern as Stories 4.3/4.4)

- [x] Task 3: FYERS order placement methods (AC: #3, #5, #6)
  - [x] 3.1 Add `OrderResponse` frozen dataclass to `broker_api.py`: order_id (str), status (str), message (str), success (bool)
  - [x] 3.2 Skipped abstract method on BrokerAPI — place_order() added directly to FyersAuthManager (Zerodha is archived)
  - [x] 3.3 Implement `place_order()` on `FyersAuthManager`: calls `self._fyers_model.place_order(data=order_data)`
  - [x] 3.4 SL-M order format: `type=3`, `productType="INTRADAY"`, `side=-1` for LONG SL (sell), `side=1` for SHORT SL (buy), `stopPrice=sl_price`
  - [x] 3.5 Parse FYERS response: `{"s": "ok", "id": "order123"}` → success; `{"s": "error", "message": "..."}` → failure
  - [x] 3.6 Guard: raise `AuthenticationError` if `_fyers_model is None` (not authenticated)
  - [x] 3.7 Log all order placement attempts and results

- [x] Task 4: Positions table schema + Position model (AC: #4, #7)
  - [x] 4.1 Create `database/schemas/positions.sql` with columns: id, account_id (UUID FK), symbol, timeframe, direction, entry_price, quantity, sl_price, sl_order_id, status (default 'OPEN'), opened_at, closed_at
  - [x] 4.2 Create `backend/models/position.py`: SQLAlchemy model following `audit_log.py` pattern with `Mapped` type hints and `mapped_column()`
  - [x] 4.3 Add indexes on account_id, symbol, and status for fast queries
  - [x] 4.4 Columns use appropriate types (Float, Integer, String with lengths)

- [x] Task 5: Stop-loss audit logging (AC: #8)
  - [x] 5.1 Add `audit_stop_loss_event()` async function in `risk_manager.py`
  - [x] 5.2 Accepts `StopLossResult` + `OrderResponse | None` — logs based on order outcome
  - [x] 5.3 Event types: `"SL_ORDER_PLACED"` (when `order_response.success` is True), `"SL_ORDER_FAILED"` (when `order_response.success` is False)
  - [x] 5.4 Include: symbol, account_id, entry_price, sl_price, sl_distance, order_id (if placed), error message (if failed)
  - [x] 5.5 Wrap in try/except — never crash the system
  - [x] 5.6 No audit event for calculation-only operations (order_response is None → early return)

- [x] Task 6: Comprehensive tests (AC: all)
  - [x] 6.1 `TestStopLossResult`: frozen dataclass defaults, immutability, custom values (3 tests)
  - [x] 6.2 `TestCalculateStopLoss`: ATR-based LONG/SHORT for all 3 timeframes, pattern-based, distance validation, edge cases (16 tests)
  - [x] 6.3 `TestCalculateStopLossPerAccount`: config override, None fallback, account isolation (3 tests)
  - [x] 6.4 `TestOrderResponse`: frozen dataclass defaults, custom values, immutability (3 tests)
  - [x] 6.5 `TestFyersPlaceOrder`: success, failure, not-authenticated guard (3 tests)
  - [x] 6.6 `TestPositionModel`: instantiation, tablename (2 tests)
  - [x] 6.7 `TestAuditStopLossEvent`: SL_ORDER_PLACED, SL_ORDER_FAILED, crash swallowed, no event without order (4 tests)
  - [x] 6.8 Full regression: 1110 passed, 2 skipped, 0 failed (38 new Story 4.5 + 1072 existing)

## Dev Notes

### Technical Requirements

- **SL Calculation Methods:** Two supported methods:
  - **(a) Pattern-based:** Use `pattern_sl_level` (the pattern's swing low/high) as SL price. Caller provides this from pattern detection (Epic 2)
  - **(b) ATR-based:** `entry_price ± (atr_value × timeframe_multiplier)`. Caller provides `atr_value` (ATR computation is NOT in this story)
- **Method Priority:** If `pattern_sl_level` is provided and produces valid distance (within min/max bounds), use it with `sl_method="PATTERN"`. Otherwise fall back to ATR-based with `sl_method="ATR"`. If neither available (no pattern_sl_level AND no atr_value), block with `BLOCK_SL_CALCULATION_FAILED`
- **Direction:** `"LONG"` → SL below entry (sell side), `"SHORT"` → SL above entry (buy side)
- **In-Memory Pattern:** Like Stories 4.1-4.4, the caller provides ATR value and pattern SL level. This story does NOT compute ATR or run pattern detection
- **SL Validation:** Reuse existing `sl_min_distance_pct` (0.5%) and `sl_max_distance_pct` (5.0%) from RiskConfig. Distance = `abs(entry_price - sl_price)`. Block with `BLOCK_SL_TOO_TIGHT` or `BLOCK_SL_TOO_WIDE` if outside bounds
- **ATR Multipliers (per-timeframe):** 5M=1.5, 15M=1.5, 1H=2.0 (stored in DB, loaded via RiskConfig). Multiplier selection: use `sl_atr_multiplier_{timeframe.lower()}` (e.g., `config.sl_atr_multiplier_5m` for `timeframe="5M"`)
- **FYERS Order Placement:** Uses `self._fyers_model.place_order(data=dict)` from fyers_apiv3 SDK. SL-M order uses `type=3`. The `_fyers_model` is already initialized during authentication (line 206 of fyers_client.py)
- **FYERS Symbol Format:** `"NSE:{SYMBOL}-EQ"` (e.g., `"NSE:SBIN-EQ"`). Symbols may need conversion from internal format
- **Positions Table:** Minimal schema for SL tracking. Full position lifecycle management comes in later stories. No in-memory PositionManager yet — just DB persistence for audit/recovery
- **Trade Flow Ordering:** Future trade_manager will call: `calculate_stop_loss()` → `calculate_position_size()` → place entry order → place SL order → save position. This story builds steps 1, 4, 5
- **Integration Between Components:** `calculate_stop_loss()` is pure calculation (returns `StopLossResult`). `place_order()` is pure broker interaction (returns `OrderResponse`). These are INDEPENDENT building blocks — the caller (future trade_manager) orchestrates: call `calculate_stop_loss()` to get SL price, then call `fyers_client.place_order()` to place the order, then call `audit_stop_loss_event()` with both results. This story does NOT create the orchestrator — it builds the pieces
- **Symbol Format Responsibility:** The `place_order()` method accepts order data dict with FYERS-format symbol (e.g., `"NSE:SBIN-EQ"`). Symbol format conversion is the caller's responsibility, not `place_order()`'s

### Architecture Compliance

- **Module Locations:**
  - SL calculation: `backend/core/risk_manager.py` (pure business logic, no service imports)
  - Order placement: `backend/services/broker_api.py` + `backend/services/fyers_client.py` (broker service layer)
  - Position model: `backend/models/position.py` (ORM model)
  - Position schema: `database/schemas/positions.sql`
- **Frozen Dataclass Pattern:** `StopLossResult` follows `@dataclass(frozen=True)` with all fields defaulted, same as `PositionSizeResult`, `DailyLossResult`, `SymbolAllocationResult`, `OpenPositionsResult`
- **Block Reason Constants:** Add `BLOCK_SL_CALCULATION_FAILED = "SL_CALCULATION_FAILED"` for when neither ATR nor pattern SL is available. Reuse existing `BLOCK_SL_TOO_TIGHT` and `BLOCK_SL_TOO_WIDE` for distance validation failures
- **Dependency Flow:** `api/ → core/ → services/ → models/`. SL calculation stays in `core/` and never imports from `api/` or `services/`. Order placement stays in `services/`
- **Per-Account Config:** `calculate_stop_loss()` accepts optional `config: RiskConfig | None` parameter (same as 4.3/4.4 pattern)
- **Audit Pattern:** `audit_stop_loss_event()` uses lazy import of `audit_trade_decision` wrapped in try/except (same as all previous audit functions)
- **Column Naming:** snake_case: `sl_price`, `sl_order_id`, `entry_price`, `account_id` (per architecture naming conventions)
- **Table Naming:** plural, snake_case: `positions` (per architecture conventions)
- **Model Pattern:** Follow `AuditLog` model in `backend/models/audit_log.py`: `Mapped` type hints, `mapped_column()`, import `Base` from `backend.models.base`

### Library & Framework Requirements

- **Python 3.11+** — `x | None` not `Optional[x]`, `list[x]` not `List[x]`
- **pytest + pytest-asyncio** — `@pytest.mark.asyncio` for audit and order placement test functions
- **fyers_apiv3** — Already installed. `FyersModel.place_order(data=dict)` for order placement. SDK docs: response format `{"s": "ok"/"error", "id": "order_id", "message": "..."}`
- **SQLAlchemy 2.0+** — For Position model, follow existing patterns in `backend/models/audit_log.py` using `Mapped`, `mapped_column()`
- **No new dependencies** — this story uses only existing project dependencies

### File Structure Requirements

```
MODIFIED FILES:
  backend/core/risk_manager.py          # Add StopLossResult, calculate_stop_loss(), SL ATR config params, BLOCK_SL_CALCULATION_FAILED, audit_stop_loss_event()
  backend/services/broker_api.py        # Add OrderResponse frozen dataclass, abstract place_order() method
  backend/services/fyers_client.py      # Implement place_order() for FYERS API
  database/seeds/risk_config.sql        # Add SL ATR multiplier seed entries
  database/seeds/account_config_defaults.sql  # Add per-account SL ATR multiplier defaults
  backend/services/config_resolver.py   # Register SL ATR multiplier params in PER_ACCOUNT_PARAMETERS

NEW FILES:
  database/schemas/positions.sql        # Positions table schema
  backend/models/position.py           # SQLAlchemy Position model
  tests/test_stop_loss.py              # SL calculation + order placement tests

DO NOT CREATE:
  - No trade_manager.py — trade orchestration is a future story
  - No position_tracker.py — in-memory position management is a future story
  - No ATR calculation engine — caller provides ATR value (in-memory pattern)
  - No pattern detection changes — caller provides pattern_sl_level
  - No frontend changes
  - No dashboard endpoints for positions (Story 14.1)
  - No trailing stop-loss logic (Story 4.6)
  - No SL-to-breakeven logic (Story 10.3)
  - No SL breach / exit logic — exit management is Epic 10
  - No SL slippage tracking — monitoring concern for later
  - No position queue feature (excluded from MVP per PRD)
```

### Testing Requirements

- **Test file:** `tests/test_stop_loss.py` (new file — SL logic crosses risk_manager + broker services, deserves its own test file)
- **Test categories:**
  1. **Unit tests** for `StopLossResult` — frozen dataclass, defaults, immutability, custom values
  2. **Unit tests** for `calculate_stop_loss()` — ATR-based (all 3 timeframes, both LONG and SHORT), pattern-based (both directions), distance validation (too tight/too wide), no SL data (blocked)
  3. **Per-account tests** — different ATR multipliers for different accounts
  4. **Edge cases** — zero entry_price, zero ATR value, negative ATR, invalid direction string, entry_price equals pattern_sl_level (zero distance)
  5. **Unit tests** for `OrderResponse` — frozen dataclass, defaults, custom values
  6. **Order placement tests** — mock `_fyers_model.place_order()` with success/failure dict responses, not-authenticated guard
  7. **Position model tests** — instantiation with required fields
  8. **Audit tests** — mock `audit_trade_decision`, verify SL_ORDER_PLACED / SL_ORDER_FAILED event types, no crash on failure
  9. **Regression:** Run full `pytest tests/` to verify zero breakage of existing 140+ tests
- **TDD approach:** Write tests first (RED), implement (GREEN), refactor
- **Mock targets:** `backend.utils.audit.audit_trade_decision` for audit tests; `_fyers_model.place_order` attribute for order tests (NOT the real FYERS API)

### Project Structure Notes

- Alignment with unified project structure: `core/` for business logic, `services/` for broker, `models/` for ORM
- `calculate_stop_loss()` method stays on `RiskManager` class — it needs access to `self.config` for ATR multipliers and SL bounds
- `StopLossResult` is defined in `risk_manager.py` alongside other result dataclasses
- `OrderResponse` is defined in `broker_api.py` alongside other broker abstractions (`AuthResult`, `AuthenticationError`)
- `Position` model in `backend/models/position.py` following existing model patterns (see `audit_log.py` for `Mapped`/`mapped_column()` style)
- No variances from established patterns

### Previous Story Intelligence

**Learnings from Story 4.4 (Max Open Positions Limit):**

1. **Clean frozen dataclass pattern:** Story 4.4's `OpenPositionsResult` was the simplest result type (5 fields). `StopLossResult` will have more fields (~13) but follows same `@dataclass(frozen=True)` pattern with all fields defaulted

2. **Per-account config override:** Optional `config: RiskConfig | None` parameter — apply same to `calculate_stop_loss()`

3. **Defensive clamping:** Story 4.4 clamped negative `current_open_count` to 0. For SL: guard `entry_price <= 0`, validate direction enum, handle zero/negative ATR

4. **Audit only on meaningful events:** Story 4.4 only logged on block, not pass-through. For SL: log on order placement (SL_ORDER_PLACED) and failure (SL_ORDER_FAILED), but NOT on every SL calculation

5. **Code review pattern:** Expect 2-3 LOW findings around boundary tests and audit assertion completeness

**Learnings from Story 4.3 (Per-Stock Allocation Limit):**

6. **Entry price guard:** Story 4.3 code review added `entry_price <= 0` guard. Apply same in `calculate_stop_loss()`

7. **Decimal precision:** Use `Decimal(str(float_value))` for config float-to-Decimal conversion in SL calculations. Example: `Decimal(str(config.sl_atr_multiplier_5m))`

**Learnings from Story 4.1 (Position Sizing):**

8. **SL distance validation already exists:** `calculate_position_size()` (lines 426-452) validates `sl_distance` against `sl_min_distance_pct` and `sl_max_distance_pct`. The `calculate_stop_loss()` method should apply the SAME validation logic so callers get early feedback before position sizing

9. **Config from_dict pattern:** New ATR multiplier params must be added to `_DB_PARAM_MAP` with `is_percentage=False` (they're multipliers like 1.5, not percentages). The `from_dict()` code handles non-integer, non-percentage floats via `float(raw)` in the else branch (line 99)

10. **Existing SL block reasons:** Reuse `BLOCK_SL_TOO_TIGHT` and `BLOCK_SL_TOO_WIDE` (lines 32-33) for distance validation. Only add `BLOCK_SL_CALCULATION_FAILED` as new constant

### Git Intelligence

**Recent commit patterns:**
```
6bb92ed - feat: Story 3.5 - Base Confidence Score Calculation
e718f45 - feat: Story 3.4 - Timeframe-Specific EMA Configuration
2d815f2 - feat: Story 3.3 - Timeframe-Specific Exit Windows
6f5db88 - fix: Story 3.2 code review - remove unused imports, add per-symbol error handling
802b2b0 - feat: Story 3.2 - Timeframe Priority Hierarchy Enforcement
```

**Conventions to follow:**
- Commit message format: `feat: Story 4.5 - Stop-Loss Calculation and Order Placement`
- Code review fixes use: `fix: Story 4.5 code review - <description>`

**Codebase state:**
- `risk_manager.py` currently ~923 lines with: `RiskConfig` (9 fields), `PositionSizeResult`, `DailyLossResult`, `OpenPositionsResult`, `SymbolAllocationResult`, `DailyPnLTracker`, `RiskManager`, 4 audit functions
- `test_risk_manager.py` has 140 tests across 21 test classes
- `broker_api.py` currently ~82 lines with abstract `BrokerAPI`, `AuthResult`, `AuthenticationError`, `BrowserAuthRequired`
- `fyers_client.py` currently ~350 lines with `FyersAuthManager` (authentication only, no order placement)
- `_fyers_model` instance (`FyersModel` from fyers_apiv3) created during authentication (line 206)
- No existing `Position` model, no `positions` table, no order placement methods
- Existing SL distance validation in `calculate_position_size()` (lines 426-452)
- Existing SL config: `sl_min_distance_pct` (0.005), `sl_max_distance_pct` (0.05) in RiskConfig
- Existing SL block reasons: `BLOCK_SL_TOO_TIGHT`, `BLOCK_SL_TOO_WIDE`, `BLOCK_POSITION_SIZE_ZERO` (lines 32-34)

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic-4-Story-4.5] — Stop-loss acceptance criteria, pattern-specific levels, broker SL order, order ID tracking
- [Source: _bmad-output/planning-artifacts/prd.md#FR-0.4.5] — SL calculation methods (ATR/SR/pattern), ATR multipliers (5M=1.5, 15M=1.5, 1H=2.0), SL distance validation (0.5%-5%), SL-M order placement, breach logging
- [Source: _bmad-output/planning-artifacts/prd.md#Configuration-Parameters] — SL_ATR_MULTIPLIER ranges (5M: [1.0-3.0], 15M: [1.0-3.0], 1H: [1.5-4.0]), SL_MIN_DISTANCE_PCT (0.5%), SL_MAX_DISTANCE_PCT (5.0%)
- [Source: _bmad-output/planning-artifacts/architecture.md#Position-Management] — PositionState dataclass fields (sl_price, trailing_sl_active), PositionManager class pattern
- [Source: _bmad-output/planning-artifacts/architecture.md#Database-Schema] — positions/trades table conventions, column naming (snake_case), DECIMAL(10,2) for prices
- [Source: _bmad-output/planning-artifacts/architecture.md#Trade-Lifecycle-Flow] — Signal → confidence → risk → broker → position → alert flow
- [Source: _bmad-output/planning-artifacts/architecture.md#Order-Placement] — OPS rate limiting, broker API abstraction, error response format
- [Source: backend/core/risk_manager.py#L26-29] — Existing SL defaults: sl_min_distance_pct=0.005, sl_max_distance_pct=0.05
- [Source: backend/core/risk_manager.py#L32-34] — Existing SL block reasons: BLOCK_SL_TOO_TIGHT, BLOCK_SL_TOO_WIDE, BLOCK_POSITION_SIZE_ZERO
- [Source: backend/core/risk_manager.py#L426-452] — Existing SL distance validation in calculate_position_size()
- [Source: backend/core/risk_manager.py#L46-55] — Existing _DB_PARAM_MAP pattern
- [Source: backend/services/fyers_client.py#L206-211] — _fyers_model initialization, FyersModel usage
- [Source: backend/services/broker_api.py#L17-26] — AuthResult dataclass pattern, BrokerAPI abstract class
- [Source: backend/models/audit_log.py] — SQLAlchemy model pattern: Mapped types, mapped_column(), Base import
- [Source: backend/services/config_resolver.py#L18-24] — PER_ACCOUNT_PARAMETERS list
- [Source: database/seeds/risk_config.sql] — Existing risk config seed format with ON CONFLICT
- [Source: database/seeds/account_config_defaults.sql] — Existing per-account defaults seed format
- [Source: _bmad-output/implementation-artifacts/4-4-max-open-positions-limit-3-concurrent.md] — Previous story dev notes, code review findings

### Latest Tech Information

- **fyers_apiv3 SDK** — `FyersModel.place_order(data=dict)` returns dict: success `{"s": "ok", "id": "order_id_string"}`, failure `{"s": "error", "message": "error description", "code": error_code}`
- **FYERS Order Types:** type=1 (Limit), type=2 (Market), type=3 (SL-Market), type=4 (SL-Limit). Use type=3 for stop-loss
- **FYERS Product Types:** `"INTRADAY"` for intraday, `"CNC"` for delivery. Use `"INTRADAY"` for this system
- **FYERS Side:** `1` = Buy, `-1` = Sell. For LONG position SL (sell to close): side=-1. For SHORT position SL (buy to close): side=1
- **FYERS Symbol Format:** `"NSE:{SYMBOL}-EQ"` for equity (e.g., `"NSE:SBIN-EQ"`)
- **FYERS SL-M Order Data:** `{"symbol": "NSE:SBIN-EQ", "qty": 100, "type": 3, "side": -1, "productType": "INTRADAY", "limitPrice": 0, "stopPrice": 492.16, "validity": "DAY", "disclosedQty": 0, "offlineOrder": False}`
- **Python 3.11+ stdlib** — no new libraries needed
- **SQLAlchemy 2.0** — Use `Mapped` type hints and `mapped_column()` style (matching existing `audit_log.py` model)

### Anti-Pattern Prevention

- **DO NOT** compute ATR in this story — caller provides `atr_value` (ATR engine comes in Epic 6 or TA-Lib usage later)
- **DO NOT** run pattern detection — caller provides `pattern_sl_level` (pattern detection is Epic 2, already implemented)
- **DO NOT** create `trade_manager.py` — trade orchestration is a future concern
- **DO NOT** create `position_tracker.py` — in-memory position management is a future concern
- **DO NOT** implement trailing stop-loss — that's Story 4.6
- **DO NOT** implement SL-to-breakeven — that's Story 10.3
- **DO NOT** implement SL breach / exit logic — exit management is Epic 10
- **DO NOT** implement SL slippage tracking — monitoring concern for later
- **DO NOT** call real FYERS API in tests — mock `_fyers_model.place_order()`
- **DO NOT** import from `api/` or `services/` in `risk_manager.py` — SL calculation is pure `core/` business logic
- **DO NOT** break the 140 existing risk_manager tests — SL additions are new methods, no refactoring of existing methods
- **DO NOT** use `Optional[X]` syntax — use `X | None` (Python 3.11+)
- **DO NOT** hardcode ATR multipliers — always read from `config.sl_atr_multiplier_{timeframe}`
- **DO NOT** create a separate `StopLossCalculator` class — add `calculate_stop_loss()` method to existing `RiskManager` class per architecture
- **DO NOT** create `OrderPlacement` service class — add `place_order()` method to existing `FyersAuthManager` class
- **DO NOT** add S/R-based SL method — S/R zones are Epic 9 (VWAP with S/R confluence), not yet implemented

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None

### Completion Notes List

- TDD approach: 38 tests written first (RED), then implementation (GREEN)
- All 41 Story 4.5 tests pass (38 original + 3 code review); full regression: 1113 passed, 2 skipped, 0 failed
- Added `StopLossResult` frozen dataclass with 13 fields (all defaulted)
- Added `BLOCK_SL_CALCULATION_FAILED = "SL_CALCULATION_FAILED"` constant
- Added 3 ATR multiplier fields to `RiskConfig` + `_DB_PARAM_MAP` + SQL seeds
- Registered ATR multiplier params in `ConfigResolver.PER_ACCOUNT_PARAMETERS`
- Implemented `calculate_stop_loss()` with pattern-based priority, ATR-based fallback, distance validation
- Added `OrderResponse` frozen dataclass to `broker_api.py`
- Implemented `place_order()` on `FyersAuthManager` with auth guard and response parsing
- Created `Position` model (`backend/models/position.py`) and schema (`database/schemas/positions.sql`)
- Added `audit_stop_loss_event()` with SL_ORDER_PLACED/SL_ORDER_FAILED event types
- Updated existing test `test_get_per_account_parameters_returns_expected_list` to include ATR multiplier params
- Skipped abstract `place_order()` on BrokerAPI base class (Zerodha is archived, only FYERS active)
- No new dependencies added
- Code review: 1 HIGH, 3 MEDIUM, 3 LOW findings — all HIGH and MEDIUM fixed:
  - F1 (HIGH): Added pattern SL direction validation — LONG SL must be below entry, SHORT above entry; wrong-side falls back to ATR + 3 new tests
  - F2 (MEDIUM): Added ForeignKey("accounts.id", ondelete="CASCADE") to Position model account_id
  - F3 (MEDIUM): Added CHECK constraints to positions.sql (entry_price > 0, quantity > 0, sl_price > 0, direction IN ('LONG','SHORT'))
  - F4 (MEDIUM): Changed Position model price columns from Float to Numeric(12,4) and SQL from DOUBLE PRECISION to NUMERIC(12,4)

### Change Log

- `backend/core/risk_manager.py`: Added `BLOCK_SL_CALCULATION_FAILED` constant; added ATR multiplier defaults + `_DB_PARAM_MAP` entries + `RiskConfig` fields; added `StopLossResult` frozen dataclass; added `calculate_stop_loss()` method on `RiskManager`; added `audit_stop_loss_event()` async function
- `backend/services/broker_api.py`: Added `OrderResponse` frozen dataclass
- `backend/services/fyers_client.py`: Added `place_order()` method with auth guard, FYERS response parsing, error handling
- `backend/services/config_resolver.py`: Added `sl_atr_multiplier_5m`, `sl_atr_multiplier_15m`, `sl_atr_multiplier_1h` to `PER_ACCOUNT_PARAMETERS`
- `database/seeds/risk_config.sql`: Added ATR multiplier seed entries (3 rows)
- `database/seeds/account_config_defaults.sql`: Added per-account ATR multiplier defaults (3 rows)
- `database/schemas/positions.sql`: New positions table schema with indexes
- `backend/models/position.py`: New SQLAlchemy Position model
- `tests/test_stop_loss.py`: New test file with 38 tests across 9 test classes
- `tests/test_account_config.py`: Updated per-account parameters expected list to include ATR multipliers

### File List

- `backend/core/risk_manager.py` (modified)
- `backend/services/broker_api.py` (modified)
- `backend/services/fyers_client.py` (modified)
- `backend/services/config_resolver.py` (modified)
- `database/seeds/risk_config.sql` (modified)
- `database/seeds/account_config_defaults.sql` (modified)
- `database/schemas/positions.sql` (new)
- `backend/models/position.py` (new)
- `tests/test_stop_loss.py` (new)
- `tests/test_account_config.py` (modified)
