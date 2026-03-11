# Story 4.6: Trailing Stop-Loss at 80% of Peak Profit

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a trader,
I want stop-loss to trail at 80% of peak unrealized profit,
So that I lock in most gains while allowing room for volatility.

## Acceptance Criteria

1. **Given** an open position has unrealized profit >1R (1x initial risk), **When** unrealized profit reaches a new peak, **Then** stop-loss is moved to `entry_price + (peak_profit × 0.80)` for LONG (or `entry_price - (peak_profit × 0.80)` for SHORT)
2. **And** the broker stop-loss order is updated via FYERS `modify_order()` API
3. **And** trailing only moves stop-loss up (long) or down (short), never against the position
4. **And** SL modification only occurs when new SL > current SL + 0.3% of entry price (avoid excessive modifications)
5. **And** trailing stop updates are logged in audit trail with event_type `"TRAILING_SL_UPDATED"`
6. **And** trailing stop updates use the specific account's FYERS connection for broker order modifications (account isolation)
7. **And** trailing stop audit entries include account_id, peak_profit, new_sl_price, old_sl_price
8. **And** trailing SL parameters are configurable per account: `trailing_sl_activation_r` (default 1.0), `trailing_sl_lock_pct` (default 0.80), `trailing_sl_modification_threshold_pct` (default 0.003)

## Tasks / Subtasks

- [x] Task 1: TrailingStopResult frozen dataclass + trailing SL config params (AC: #1, #8)
  - [x] 1.1 Define `TrailingStopResult` frozen dataclass in `backend/core/risk_manager.py` with fields: symbol, account_id, entry_price, current_price, direction, current_sl, new_sl, peak_profit, unrealized_pnl, r_multiple, activation_r, lock_pct, should_update, update_reason
  - [x] 1.2 Add trailing SL defaults: `DEFAULT_TRAILING_SL_ACTIVATION_R = 1.0`, `DEFAULT_TRAILING_SL_LOCK_PCT = 0.80`, `DEFAULT_TRAILING_SL_MODIFICATION_THRESHOLD_PCT = 0.003`
  - [x] 1.3 Add trailing SL fields to `RiskConfig`: `trailing_sl_activation_r` (float, 1.0), `trailing_sl_lock_pct` (float, 0.80), `trailing_sl_modification_threshold_pct` (float, 0.003)
  - [x] 1.4 Add `_DB_PARAM_MAP` entries for trailing SL fields (`is_percentage=False` — these are multipliers/ratios, not percentages)
  - [x] 1.5 Add SQL seeds for trailing SL params to `risk_config.sql` and `account_config_defaults.sql` with PRD-specified min/max ranges: `trailing_sl_activation_r` [0.5-2.0], `trailing_sl_lock_pct` [0.50-0.95], `trailing_sl_modification_threshold_pct` [0.001-0.01]
  - [x] 1.6 Register trailing SL params in `ConfigResolver.PER_ACCOUNT_PARAMETERS`

- [x] Task 2: evaluate_trailing_sl() method on RiskManager (AC: #1, #3, #4)
  - [x] 2.1 Method signature: `evaluate_trailing_sl(self, entry_price: Decimal, current_price: Decimal, direction: str, sl_distance: Decimal, peak_profit: Decimal, current_sl: Decimal, symbol: str = "", account_id: str = "", config: RiskConfig | None = None) -> TrailingStopResult`
  - [x] 2.2 Calculate unrealized P&L: LONG → `current_price - entry_price`, SHORT → `entry_price - current_price`
  - [x] 2.3 Calculate R-multiple: `unrealized_pnl / sl_distance` (where sl_distance = initial risk per share)
  - [x] 2.4 Activation check: if `r_multiple < config.trailing_sl_activation_r` → `should_update=False`, reason="NOT_ACTIVATED"
  - [x] 2.5 Update peak_profit: `new_peak = max(peak_profit, unrealized_pnl)` — caller provides current peak, method returns updated peak in result
  - [x] 2.6 Calculate new SL: LONG → `entry_price + (new_peak × config.trailing_sl_lock_pct)`, SHORT → `entry_price - (new_peak × config.trailing_sl_lock_pct)`
  - [x] 2.7 Direction guard: LONG → new_sl must be > current_sl (only move up), SHORT → new_sl must be < current_sl (only move down). If not → `should_update=False`, reason="NO_IMPROVEMENT"
  - [x] 2.8 Modification threshold: only update if `abs(new_sl - current_sl) > entry_price × config.trailing_sl_modification_threshold_pct`. If not → `should_update=False`, reason="BELOW_THRESHOLD"
  - [x] 2.9 All checks pass → `should_update=True`, reason=""
  - [x] 2.10 Guard: `entry_price <= 0` or `sl_distance <= 0` → `should_update=False`, reason="INVALID_INPUT"
  - [x] 2.11 Safety check: if computed new_sl would move against direction (bug), clamp to current_sl and log warning — per PRD: "SL moved against position: Revert to previous SL, log critical error"
  - [x] 2.12 Peak profit error defense: if `peak_profit < 0`, clamp to `Decimal("0")` — per PRD: "Use last valid peak, log warning"
  - [x] 2.13 Per-account config via optional `config` parameter (same pattern as Stories 4.3-4.5)

- [x] Task 3: FYERS modify_order() method (AC: #2, #6)
  - [x] 3.1 Add `modify_order()` method to `FyersAuthManager`: `async def modify_order(self, order_data: dict) -> OrderResponse`
  - [x] 3.2 Calls `self._fyers_model.update_order(data=order_data)` (FYERS SDK method name is `update_order`, NOT `modify_order`)
  - [x] 3.3 Parse response: `{"s": "ok"}` → success, `{"s": "error", "message": "..."}` → failure
  - [x] 3.4 Guard: raise `AuthenticationError` if `_fyers_model is None`
  - [x] 3.5 Retry logic: retry 2 times on failure before returning failed OrderResponse (per PRD error handling)
  - [x] 3.6 Log all modify attempts with order_id and new stopPrice for debugging

- [x] Task 4: Position model trailing SL fields (AC: #1, #7)
  - [x] 4.1 Add columns to `Position` model: `trailing_sl_active` (Boolean, default False), `peak_profit` (Numeric(12,4), default 0), `initial_sl_distance` (Numeric(12,4), nullable — the 1R risk amount per share)
  - [x] 4.2 Add corresponding columns to `positions.sql` schema with defaults
  - [x] 4.3 Create migration SQL: `database/schemas/migrations/add_trailing_sl_columns.sql`

- [x] Task 5: Trailing SL audit logging (AC: #5, #7)
  - [x] 5.1 Add `audit_trailing_sl_event()` async function in `risk_manager.py`
  - [x] 5.2 Accepts `TrailingStopResult` + `OrderResponse | None` — logs based on outcome
  - [x] 5.3 Event types: `"TRAILING_SL_UPDATED"` (order modified successfully), `"TRAILING_SL_UPDATE_FAILED"` (modify_order failed)
  - [x] 5.4 Include: symbol, account_id, old_sl, new_sl, peak_profit, r_multiple
  - [x] 5.5 No event when `should_update=False` (not activated, no improvement, below threshold)
  - [x] 5.6 Wrap in try/except — never crash the system

- [x] Task 6: Comprehensive tests (AC: all)
  - [x] 6.1 `TestTrailingStopResult`: frozen dataclass defaults, immutability, custom values
  - [x] 6.2 `TestRiskConfigTrailingSL`: default fields, custom values, from_dict loading
  - [x] 6.3 `TestEvaluateTrailingSL`: not activated (profit < 1R), activated (profit >= 1R), new peak updates, direction guard (no backward movement), modification threshold, LONG and SHORT directions, invalid inputs, negative peak_profit clamped, safety check against-direction clamp
  - [x] 6.4 `TestEvaluateTrailingSLPerAccount`: config override with different lock_pct/activation_r, None fallback, account isolation
  - [x] 6.5 `TestFyersModifyOrder`: mock `_fyers_model.update_order()`, success response, failure response, not-authenticated guard, retry on failure
  - [x] 6.6 `TestPositionModelTrailingFields`: new columns exist with correct defaults
  - [x] 6.7 `TestAuditTrailingSlEvent`: TRAILING_SL_UPDATED logged, TRAILING_SL_UPDATE_FAILED logged, no crash on failure, no event when should_update=False
  - [x] 6.8 Verify all existing tests still pass (zero regressions)

## Dev Notes

### Technical Requirements

- **Trailing SL Activation:** When unrealized P&L per share exceeds `sl_distance × trailing_sl_activation_r` (default 1R = 1× initial risk), trailing SL becomes active. `sl_distance` is the initial SL distance (risk per share) calculated in Story 4.5
- **Peak Profit Tracking:** The caller provides `peak_profit` (highest unrealized P&L per share seen so far). The method updates it: `new_peak = max(peak_profit, unrealized_pnl)`. The caller stores the returned peak for next evaluation
- **Trailing SL Formula:**
  - LONG: `new_sl = entry_price + (peak_profit × trailing_sl_lock_pct)` — locks 80% of best seen profit
  - SHORT: `new_sl = entry_price - (peak_profit × trailing_sl_lock_pct)` — mirror for short positions
- **Direction Guard:** For LONG, new_sl must be > current_sl. For SHORT, new_sl must be < current_sl. SL never moves against the position direction
- **Modification Threshold:** Only modify broker order if price change > 0.3% of entry price. This prevents excessive API calls (PRD: >20 modifications per position = throttle warning)
- **R-Multiple:** `r_multiple = unrealized_pnl / sl_distance`. Used to determine activation (default: activate at 1R)
- **In-Memory Pattern:** Like Stories 4.1-4.5, the caller provides all state (entry_price, current_price, peak_profit, current_sl, sl_distance). This story does NOT create a position tracker or tick-processing loop — it builds the evaluation function
- **FYERS modify_order API:** Uses `self._fyers_model.update_order(data=dict)` from fyers_apiv3 SDK. Note: the SDK method is `update_order`, not `modify_order`. Order data dict includes `{"id": "order_id", "type": 3, "stopPrice": new_sl_price}`
- **Retry on Modify Failure:** Per PRD, retry 2 times. If all fail, keep existing SL and return `OrderResponse(success=False)`. The caller decides what to do (log error, alert)

### Architecture Compliance

- **Module Locations:**
  - Trailing SL calculation: `backend/core/risk_manager.py` (pure business logic, no service imports)
  - Order modification: `backend/services/fyers_client.py` (broker service layer)
  - Position model updates: `backend/models/position.py`
  - Position schema migration: `database/schemas/migrations/`
- **Frozen Dataclass Pattern:** `TrailingStopResult` follows `@dataclass(frozen=True)` with all fields defaulted, same as `StopLossResult`, `PositionSizeResult`, etc.
- **Dependency Flow:** `api/ → core/ → services/ → models/`. Trailing SL calculation stays in `core/` and never imports from `api/` or `services/`
- **Per-Account Config:** `evaluate_trailing_sl()` accepts optional `config: RiskConfig | None` parameter (same pattern as Stories 4.3-4.5)
- **Audit Pattern:** `audit_trailing_sl_event()` uses lazy import of `audit_trade_decision` wrapped in try/except (same as all previous audit functions)
- **Independent Building Blocks:** `evaluate_trailing_sl()` is pure calculation (returns `TrailingStopResult`). `modify_order()` is pure broker interaction (returns `OrderResponse`). Future position tracker/trade_manager orchestrates: call `evaluate_trailing_sl()` on each tick, if `should_update=True`, call `modify_order()`, then call `audit_trailing_sl_event()` with both results

### Library & Framework Requirements

- **Python 3.11+** — `x | None` not `Optional[x]`, `list[x]` not `List[x]`
- **pytest + pytest-asyncio** — `@pytest.mark.asyncio` for async tests
- **fyers_apiv3** — `FyersModel.update_order(data=dict)` for order modification. SDK response format: `{"s": "ok"/"error", "message": "..."}`
- **SQLAlchemy 2.0+** — For Position model column additions, use `Mapped` and `mapped_column()`
- **No new dependencies** — this story uses only existing project dependencies

### File Structure Requirements

```
MODIFIED FILES:
  backend/core/risk_manager.py          # Add TrailingStopResult, evaluate_trailing_sl(), trailing SL config, audit_trailing_sl_event()
  backend/services/fyers_client.py      # Add modify_order() method
  backend/models/position.py            # Add trailing_sl_active, peak_profit, initial_sl_distance columns
  database/schemas/positions.sql        # Add trailing SL columns to schema
  database/seeds/risk_config.sql        # Add trailing SL config seed entries
  database/seeds/account_config_defaults.sql  # Add per-account trailing SL defaults
  backend/services/config_resolver.py   # Register trailing SL params in PER_ACCOUNT_PARAMETERS

NEW FILES:
  database/schemas/migrations/add_trailing_sl_columns.sql  # Migration for existing positions tables
  tests/test_trailing_sl.py             # Trailing SL tests (separate file, same pattern as test_stop_loss.py)

DO NOT CREATE:
  - No position_tracker.py — in-memory position tracking/tick loop is a future story
  - No trade_manager.py — trade orchestration is a future story
  - No tick-processing loop — the caller (future position tracker) calls evaluate_trailing_sl() on each tick
  - No WebSocket integration — position updates come from existing order WS (Story 1.6)
  - No dashboard endpoints for trailing SL state
  - No partial profit logic (Story 10.2) — trailing after partial exit is Story 10.8
  - No time-based exit logic (Story 4.7)
  - No kill switch logic (Story 4.8)
```

### Testing Requirements

- **Test file:** `tests/test_trailing_sl.py` (new file — trailing SL is its own concern, same pattern as `test_stop_loss.py`)
- **Test categories:**
  1. **Unit tests** for `TrailingStopResult` — frozen dataclass, defaults, immutability
  2. **Unit tests** for `evaluate_trailing_sl()` — activation check, peak update, new SL calculation (LONG and SHORT), direction guard, modification threshold, invalid inputs
  3. **Per-account tests** — different trailing configs per account
  4. **Unit tests** for `modify_order()` — mock `_fyers_model.update_order()`, success/failure, auth guard, retry
  5. **Position model tests** — new columns exist with correct defaults
  6. **Audit tests** — mock `audit_trade_decision`, verify event types, no crash on failure
  7. **Regression:** Run full `pytest tests/` to verify zero breakage
- **TDD approach:** Write tests first (RED), implement (GREEN), refactor
- **Mock targets:** `backend.utils.audit.audit_trade_decision` for audit tests; `_fyers_model.update_order` for modify_order tests

### Project Structure Notes

- Alignment with unified project structure: `core/` for business logic, `services/` for broker, `models/` for ORM
- `evaluate_trailing_sl()` stays on `RiskManager` class — it needs access to `self.config` for trailing SL parameters
- `TrailingStopResult` is defined in `risk_manager.py` alongside other result dataclasses
- `modify_order()` is added to `FyersAuthManager` in `fyers_client.py` alongside existing `place_order()`
- No variances from established patterns

### Previous Story Intelligence

**Learnings from Story 4.5 (Stop-Loss Calculation and Order Placement):**

1. **Pattern SL direction validation (HIGH code review finding):** Story 4.5 code review found that pattern SL wasn't validated for correct direction (LONG SL must be below entry, SHORT above). Apply same thinking: trailing SL direction guard must ensure SL only moves in the favorable direction

2. **Position model FK and Numeric types (MEDIUM code review findings):** Story 4.5 code review fixed Position model: added `ForeignKey("accounts.id", ondelete="CASCADE")` and changed `Float` to `Numeric(12,4)` for prices. New trailing SL columns must use `Numeric(12,4)` for financial values and follow same model patterns

3. **SQL CHECK constraints (MEDIUM code review finding):** Story 4.5 added CHECK constraints to positions.sql (entry_price > 0, quantity > 0, sl_price > 0, direction IN ('LONG','SHORT')). New columns should have appropriate defaults

4. **Independent building blocks pattern:** Story 4.5 established that `calculate_stop_loss()` (pure calc) and `place_order()` (pure broker) are independent. Apply same: `evaluate_trailing_sl()` (pure calc) and `modify_order()` (pure broker) are independent building blocks

5. **Test file structure:** Story 4.5 used `tests/test_stop_loss.py` (separate from `test_risk_manager.py`). Follow same pattern: `tests/test_trailing_sl.py`

6. **OrderResponse reuse:** Story 4.5 created `OrderResponse` in `broker_api.py`. Reuse it for `modify_order()` return type — don't create a new response type

7. **ATR multiplier config pattern:** Story 4.5 added config params with `is_percentage=False` in `_DB_PARAM_MAP`. Apply same for trailing SL params

8. **ConfigResolver update + test fix:** Story 4.5 added params to `PER_ACCOUNT_PARAMETERS` and had to update existing test `test_get_per_account_parameters_returns_expected_list`. Must update this test again for trailing SL params

9. **Audit function pattern:** All audit functions follow: lazy import of `audit_trade_decision`, try/except, early return when no event needed. Follow same for `audit_trailing_sl_event()`

10. **41 tests in test_stop_loss.py, 1113 total passing:** Full regression baseline before Story 4.6

### Git Intelligence

**Recent commit patterns:**
```
6bb92ed - feat: Story 3.5 - Base Confidence Score Calculation
e718f45 - feat: Story 3.4 - Timeframe-Specific EMA Configuration
2d815f2 - feat: Story 3.3 - Timeframe-Specific Exit Windows
```

**Conventions to follow:**
- Commit message format: `feat: Story 4.6 - Trailing Stop-Loss at 80% of Peak Profit`
- Code review fixes use: `fix: Story 4.6 code review - <description>`

**Codebase state:**
- `risk_manager.py` currently ~1100+ lines with: `RiskConfig` (12 fields), `PositionSizeResult`, `DailyLossResult`, `OpenPositionsResult`, `StopLossResult`, `SymbolAllocationResult`, `DailyPnLTracker`, `RiskManager` (7 methods), 5 audit functions
- `test_risk_manager.py` has 140 tests, `test_stop_loss.py` has 41 tests
- `broker_api.py` has `OrderResponse`, `AuthResult`, `BrokerAPI` abstract class, `AuthenticationError`, `BrowserAuthRequired`
- `fyers_client.py` has `FyersAuthManager` with `authenticate()`, `place_order()`, `validate_token()`, etc.
- `Position` model has: id, account_id (FK), symbol, timeframe, direction, entry_price (Numeric), quantity, sl_price (Numeric), sl_order_id, status, opened_at, closed_at
- `positions.sql` has CHECK constraints: entry_price > 0, quantity > 0, sl_price > 0, direction IN ('LONG','SHORT')
- `ConfigResolver.PER_ACCOUNT_PARAMETERS` has 8 params (including 3 ATR multipliers from Story 4.5)
- 1113 tests total passing, 2 skipped

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story-4.6] — Trailing SL acceptance criteria, 80% peak profit, 1R activation, account isolation
- [Source: _bmad-output/planning-artifacts/prd.md#FR-0.4.6] — Trailing SL mechanism: activation at 1R, formula, modification threshold 0.3%, config params, modify_order API, error handling (retry 2x)
- [Source: _bmad-output/planning-artifacts/prd.md#Configuration-Parameters] — TRAILING_SL_ACTIVATION_R [0.5-2.0], TRAILING_SL_LOCK_PCT [0.50-0.95], TRAILING_SL_MODIFICATION_THRESHOLD_PCT [0.001-0.01]
- [Source: _bmad-output/planning-artifacts/architecture.md#PositionState] — trailing_sl_active, peak_profit_seen fields on PositionState dataclass
- [Source: _bmad-output/planning-artifacts/architecture.md#PositionManager] — _update_trailing_sl(position) method reference
- [Source: _bmad-output/planning-artifacts/prd.md#FYERS-API] — POST /api/v2/modify_order for trailing SL price updates
- [Source: backend/core/risk_manager.py] — Existing result dataclasses, RiskConfig, _DB_PARAM_MAP, audit functions
- [Source: backend/services/fyers_client.py] — Existing place_order() method, _fyers_model usage
- [Source: backend/services/broker_api.py] — OrderResponse frozen dataclass (reuse for modify_order)
- [Source: backend/models/position.py] — Position model with Numeric columns, ForeignKey pattern
- [Source: database/schemas/positions.sql] — Existing positions table with CHECK constraints
- [Source: backend/services/config_resolver.py#PER_ACCOUNT_PARAMETERS] — 8 existing params
- [Source: _bmad-output/implementation-artifacts/4-5-stop-loss-calculation-and-order-placement.md] — Previous story learnings, code review findings

### Latest Tech Information

- **fyers_apiv3 SDK** — `FyersModel.update_order(data=dict)` modifies existing orders. Data dict: `{"id": "order_id_string", "type": 3, "stopPrice": new_sl_price}`. Response: `{"s": "ok"/"error", "message": "..."}`
- **FYERS Modify Order API:** `POST https://api.fyers.in/api/v2/modify_order` — requires order_id, new stopPrice. Cannot change order type or symbol. Only price/quantity modifications allowed on open orders
- **Python 3.11+ stdlib** — no new libraries needed
- **SQLAlchemy 2.0** — Use `Mapped` type hints and `mapped_column()` for new Position columns

### Anti-Pattern Prevention

- **DO NOT** create `position_tracker.py` — in-memory position tracking/tick loop is NOT in this story
- **DO NOT** create `trade_manager.py` — trade orchestration is NOT in this story
- **DO NOT** implement tick-processing loop — the caller provides current state, this story builds the evaluation function
- **DO NOT** create a `TrailingStopManager` class — add `evaluate_trailing_sl()` method to existing `RiskManager` class
- **DO NOT** create new `ModifyOrderResponse` — reuse existing `OrderResponse` from `broker_api.py`
- **DO NOT** import from `api/` or `services/` in `risk_manager.py` — trailing SL calculation is pure `core/` business logic
- **DO NOT** use `Optional[X]` syntax — use `X | None` (Python 3.11+)
- **DO NOT** hardcode trailing SL parameters — always read from `config.trailing_sl_activation_r`, etc.
- **DO NOT** implement partial profit trailing (tighter at 2R) — that's Story 10.8
- **DO NOT** implement time-based exit — that's Story 4.7
- **DO NOT** implement dead trade detection — that's Story 10.6
- **DO NOT** modify existing `calculate_stop_loss()` or `place_order()` — they are complete from Story 4.5
- **DO NOT** break the 1113 existing tests — trailing SL additions are new methods, no refactoring of existing methods
- **DO NOT** use Float for new Position columns — use `Numeric(12,4)` per Story 4.5 code review findings
- **DO NOT** use `modify_order` as the fyers SDK method — the correct SDK method name is `update_order`

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — all tests passed on first GREEN run.

### Completion Notes List

- All 6 tasks completed via TDD (RED → GREEN)
- 38 new tests in test_trailing_sl.py, all passing
- Full regression: 1151 passed, 2 skipped, 0 failed (38 new + 1113 baseline)
- Updated test_account_config.py expected PER_ACCOUNT_PARAMETERS list (8 → 11 params)
- Migration SQL created as 003_add_trailing_sl_columns.sql

### Change Log

- Task 1: Added TrailingStopResult frozen dataclass (14 fields), 3 trailing SL defaults, 3 RiskConfig fields, 3 _DB_PARAM_MAP entries, SQL seeds, ConfigResolver registration
- Task 2: Added evaluate_trailing_sl() method on RiskManager with activation check, peak update, direction guard, modification threshold, safety clamp, invalid input guard
- Task 3: Added modify_order() method on FyersAuthManager with retry logic (1+2 retries on exception), auth guard, logging
- Task 4: Added trailing_sl_active (Boolean), peak_profit (Numeric(12,4)), initial_sl_distance (Numeric(12,4)) to Position model and positions.sql
- Task 5: Added audit_trailing_sl_event() with TRAILING_SL_UPDATED/TRAILING_SL_UPDATE_FAILED event types, try/except wrapper
- Task 6: 39 tests covering all acceptance criteria (38 initial + 1 from code review)
- Code Review: F1 [HIGH] fixed — added direction validation in evaluate_trailing_sl() (LONG/SHORT only, same as calculate_stop_loss)
- Code Review: F2 [MEDIUM] fixed — added account_id to safety check warning logs
- Code Review: F3 [MEDIUM] fixed — strengthened Position column default assertions (verify actual values)
- Code Review: F4 [LOW] fixed — added test_invalid_direction test (4 invalid direction values)

### File List

Modified:
- backend/core/risk_manager.py — TrailingStopResult, evaluate_trailing_sl(), trailing SL config, audit_trailing_sl_event()
- backend/services/fyers_client.py — modify_order() method
- backend/models/position.py — trailing_sl_active, peak_profit, initial_sl_distance columns
- backend/services/config_resolver.py — 3 new PER_ACCOUNT_PARAMETERS
- database/schemas/positions.sql — trailing SL columns
- database/seeds/risk_config.sql — trailing SL config seeds
- database/seeds/account_config_defaults.sql — per-account trailing SL defaults
- tests/test_account_config.py — updated expected PER_ACCOUNT_PARAMETERS list

New:
- tests/test_trailing_sl.py — 38 tests
- database/schemas/migrations/003_add_trailing_sl_columns.sql — migration for existing tables
