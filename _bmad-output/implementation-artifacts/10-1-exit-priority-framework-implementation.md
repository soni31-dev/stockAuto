# Story 10.1: Exit Priority Framework Implementation

Status: done

## Story

As a position manager,
I want a 6-level exit priority system enforced,
so that exits are triggered in the correct order of importance.

## Acceptance Criteria

1. **Given** an open position exists, **When** exit conditions are evaluated on each candle, **Then** the system checks exits in this priority order: (1) Stop-Loss, (2) ATR Target, (3) S/R Zone, (4) Momentum Death, (5) Dead Trade, (6) Max Time — and the first triggered exit is executed immediately.

2. **Given** a higher-priority exit triggers, **When** the framework evaluates exits, **Then** lower-priority exits are NOT evaluated (short-circuit evaluation).

3. **Given** exit priority configuration exists in `system_config`, **When** the config is loaded, **Then** `ExitPriorityConfig` reads: `exit_priority_enabled` (bool, default true), `exit_priority_levels` (int, default 6), `exit_check_interval_seconds` (int, default 5), `exit_audit_enabled` (bool, default true) — all with frozen-dataclass defaults fallback.

4. **Given** an exit is triggered, **When** the exit reason is determined, **Then** it is one of the enum values: `STOP_LOSS`, `ATR_TARGET`, `SR_ZONE`, `MOMENTUM_DEATH`, `DEAD_TRADE`, `MAX_TIME` — logged in audit trail and stored in the position's `exit_reason` field.

5. **Given** the exit framework evaluates a position, **When** it returns a result, **Then** `ExitCheckResult` is a frozen dataclass with: `symbol`, `account_id`, `should_exit` (bool), `exit_reason` (str), `exit_priority` (int, 1-6), `exit_price` (Decimal|None), `details` (str), `checks_performed` (int, how many levels were evaluated before decision).

6. **Given** no exit condition triggers at any priority level, **When** the framework completes evaluation, **Then** it returns `should_exit=False`, `exit_reason=""`, `exit_priority=0`, `checks_performed=6`.

7. **Given** exit logic operates on positions, **When** the framework is invoked, **Then** it filters positions by `account_id` (account isolation) — each account's positions are evaluated independently.

8. **Given** the exit framework is implemented, **When** individual exit checkers are needed (Stories 10.2-10.8), **Then** the framework provides a pluggable interface where each priority level calls a dedicated checker method that returns `(should_exit: bool, exit_price: Decimal|None, details: str)`.

9. **Given** insufficient data for any exit check (e.g., no ATR value, no S/R levels), **When** that priority level is evaluated, **Then** it is skipped (returns `should_exit=False`) and the next priority level is checked — never blocks on missing data.

## Tasks / Subtasks

- [x] Task 1: Create `ExitReason` string constants and `ExitPriorityConfig` frozen dataclass (AC: #3, #4)
  - [x] 1.1 Define `EXIT_REASON_*` module-level constants: `STOP_LOSS`, `ATR_TARGET`, `SR_ZONE`, `MOMENTUM_DEATH`, `DEAD_TRADE`, `MAX_TIME`
  - [x] 1.2 Define priority mapping: `EXIT_PRIORITY_MAP` dict mapping each reason to its priority (1-6)
  - [x] 1.3 `ExitPriorityConfig` with fields: `enabled`, `priority_levels`, `check_interval_seconds`, `audit_enabled`
  - [x] 1.4 `_EXIT_PRIORITY_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x] 1.5 `defaults()` classmethod, `from_database(session, account_id=None)` classmethod with per-param try/except and per-account override support
- [x] Task 2: Create `ExitCheckResult` frozen dataclass (AC: #5, #6)
  - [x] 2.1 Fields: `symbol`, `account_id`, `should_exit`, `exit_reason`, `exit_priority`, `exit_price`, `details`, `checks_performed`
  - [x] 2.2 Factory method `no_exit(symbol, account_id)` returning default non-exit result with `checks_performed=6`
- [x] Task 3: Create `ExitPriorityChecker` engine class (AC: #1, #2, #7, #8, #9)
  - [x] 3.1 `__init__(self, config: ExitPriorityConfig | None = None)` storing config
  - [x] 3.2 `evaluate(self, position, market_data: dict) -> ExitCheckResult` — core method that iterates priority levels 1-6 with short-circuit
  - [x] 3.3 Define checker method interface: `_check_stop_loss`, `_check_atr_target`, `_check_sr_zone`, `_check_momentum_death`, `_check_dead_trade`, `_check_max_time` — each returns `tuple[bool, Decimal|None, str]`
  - [x] 3.4 Priority 1 — `_check_stop_loss(position, market_data)`: checks if current price <= sl_price (long) or >= sl_price (short). Uses position's `sl_price` and `direction` fields
  - [x] 3.5 Priority 2-6 — Stub implementations: return `(False, None, "")` — actual logic implemented in Stories 10.2-10.7
  - [x] 3.6 Short-circuit: iterate checkers in priority order, return immediately on first `True`
  - [x] 3.7 Account isolation: `evaluate_account(account_id, positions, market_data) -> list[ExitCheckResult]` filters positions by account_id
  - [x] 3.8 Guard clause: if `config.enabled is False`, return `no_exit` immediately
  - [x] 3.9 Null handling: if position has None sl_price or missing fields, skip that check gracefully (AC #9)
- [x] Task 4: Implement Stop-Loss checker (Priority 1) fully (AC: #1, #4)
  - [x] 4.1 `_check_stop_loss(position, market_data)`: compare `market_data["current_price"]` with `position.sl_price`
  - [x] 4.2 Long position: trigger if `current_price <= sl_price`
  - [x] 4.3 Short position: trigger if `current_price >= sl_price`
  - [x] 4.4 Return `(True, current_price, f"SL hit at {current_price}, SL was {sl_price}")` or `(False, None, "")`
  - [x] 4.5 Guard: if `sl_price is None`, return `(False, None, "no_sl_set")`
- [x] Task 5: Create database seed and migration for config params (AC: #3)
  - [x] 5.1 `database/seeds/exit_priority_config.sql` — 4 config params with `ON CONFLICT DO NOTHING`
  - [x] 5.2 Migration numbered 013 (after 012_add_vwap_pullback_config) — `013_add_exit_priority_config.sql`
  - [x] 5.3 Idempotent INSERT for config params
- [x] Task 6: Create comprehensive tests in `tests/test_exit_priority_framework.py` (all ACs)
  - [x] 6.1 Config tests: defaults, from_database, partial DB values, DB error fallback, frozen immutability, per-account override
  - [x] 6.2 Result tests: ExitCheckResult creation, no_exit factory, frozen immutability
  - [x] 6.3 Priority order tests: verify stop-loss (P1) evaluated before ATR target (P2), short-circuit on first trigger
  - [x] 6.4 Stop-loss tests: long position SL hit, short position SL hit, SL not hit, None SL graceful skip
  - [x] 6.5 Stub tests: priorities 2-6 return no-exit (stubs), all 6 levels checked when none triggers
  - [x] 6.6 Account isolation tests: evaluate_account filters by account_id, different accounts get independent results
  - [x] 6.7 Disabled framework test: config.enabled=False returns no_exit immediately with checks_performed=0
  - [x] 6.8 Missing data tests: None current_price, missing market_data keys → graceful skip (AC #9)
  - [x] 6.9 Exit reason tests: verify correct EXIT_REASON constant and priority number returned for each trigger
  - [x] 6.10 Edge cases: price exactly at SL level triggers exit, multiple positions same account

## Dev Notes

### Critical Architecture Constraints

- **File location**: `backend/core/exit_manager.py` — NEW file. This is the central exit management module per the architecture document (`core/exit_manager.py`).
- **Pure engine pattern**: `ExitPriorityChecker.evaluate()` receives a position object and market data dict. It does NOT query the database or place orders. The caller (trade_manager/orchestrator) handles DB writes and order placement.
- **Frozen dataclasses**: ALL config and result types MUST use `@dataclass(frozen=True)`.
- **Pluggable checker interface**: Each priority level has its own `_check_*` method. Stories 10.2-10.8 will replace stub implementations with real logic. The framework itself does NOT change — only the individual checker methods get implemented.
- **Stop-Loss is the ONLY fully implemented checker in this story**: Priority 1 (Stop-Loss) has real logic since it's straightforward and already has the data (position.sl_price). Priorities 2-6 are stubs returning `(False, None, "")`.

### Dependency on Existing Code

**Position model** (`backend/models/position.py`):
- `account_id`: int (FK to accounts table)
- `symbol`: str
- `timeframe`: str
- `direction`: str ("LONG" or "SHORT")
- `entry_price`: Decimal
- `quantity`: int
- `sl_price`: Decimal (nullable)
- `exit_price`: Decimal (nullable)
- `exit_reason`: str (nullable, max 50 chars)
- `status`: str (default "OPEN")
- `closed_at`: DateTime (nullable)
- `trailing_sl_active`: bool (default False)
- `peak_profit`: Decimal (default 0)
- `initial_sl_distance`: Decimal (nullable)
- `opened_at`: DateTime

**Risk Manager** (`backend/core/risk_manager.py`):
- Already implements stop-loss calculation (`calculate_stop_loss()`) and trailing stop (`evaluate_trailing_stop()`)
- The exit framework's `_check_stop_loss` is a simpler check: just compare current price against position.sl_price (the SL order is already placed by risk_manager)
- Do NOT duplicate risk_manager logic — the exit framework checks if SL has been *hit*, not calculating where SL should be

**Exit Window** (`backend/core/execution/exit_window.py`):
- Already implements max-time exit checking
- Story 10.7 will integrate `ExitWindowChecker` into priority level 6
- This story's stub for `_check_max_time` returns `(False, None, "")` — Story 10.7 replaces it

### Exit Priority System Design

```python
# Priority constants
EXIT_REASON_STOP_LOSS = "STOP_LOSS"          # Priority 1
EXIT_REASON_ATR_TARGET = "ATR_TARGET"        # Priority 2
EXIT_REASON_SR_ZONE = "SR_ZONE"              # Priority 3
EXIT_REASON_MOMENTUM_DEATH = "MOMENTUM_DEATH"  # Priority 4
EXIT_REASON_DEAD_TRADE = "DEAD_TRADE"        # Priority 5
EXIT_REASON_MAX_TIME = "MAX_TIME"            # Priority 6

EXIT_PRIORITY_MAP = {
    EXIT_REASON_STOP_LOSS: 1,
    EXIT_REASON_ATR_TARGET: 2,
    EXIT_REASON_SR_ZONE: 3,
    EXIT_REASON_MOMENTUM_DEATH: 4,
    EXIT_REASON_DEAD_TRADE: 5,
    EXIT_REASON_MAX_TIME: 6,
}

# Checker dispatch — ordered list of (reason, checker_method) tuples
_PRIORITY_CHECKERS = [
    (EXIT_REASON_STOP_LOSS, "_check_stop_loss"),
    (EXIT_REASON_ATR_TARGET, "_check_atr_target"),
    (EXIT_REASON_SR_ZONE, "_check_sr_zone"),
    (EXIT_REASON_MOMENTUM_DEATH, "_check_momentum_death"),
    (EXIT_REASON_DEAD_TRADE, "_check_dead_trade"),
    (EXIT_REASON_MAX_TIME, "_check_max_time"),
]
```

### Core Evaluate Method

```python
def evaluate(self, position, market_data: dict) -> ExitCheckResult:
    """
    Evaluate exit conditions for a position in priority order.

    Args:
        position: Position model instance (or any object with symbol, account_id,
                  sl_price, direction, entry_price fields)
        market_data: Dict with at minimum {"current_price": Decimal}.
                    Future stories add: "atr_value", "sr_levels", "rsi",
                    "volume_delta", "confidence_score", "candles_elapsed", etc.

    Returns:
        ExitCheckResult with should_exit=True on first trigger,
        or should_exit=False if no exit conditions met.
    """
    if not self.config.enabled:
        return ExitCheckResult(
            symbol=position.symbol, account_id=position.account_id,
            should_exit=False, exit_reason="", exit_priority=0,
            exit_price=None, details="exit_framework_disabled",
            checks_performed=0,
        )

    for i, (reason, method_name) in enumerate(_PRIORITY_CHECKERS, start=1):
        checker = getattr(self, method_name)
        try:
            should_exit, exit_price, details = checker(position, market_data)
        except Exception as exc:
            logger.warning("Exit check %s failed for %s: %s", reason, position.symbol, exc)
            continue  # Skip failed checks, don't block exits

        if should_exit:
            return ExitCheckResult(
                symbol=position.symbol, account_id=position.account_id,
                should_exit=True, exit_reason=reason,
                exit_priority=EXIT_PRIORITY_MAP[reason],
                exit_price=exit_price, details=details,
                checks_performed=i,
            )

    return ExitCheckResult.no_exit(position.symbol, position.account_id)
```

### Market Data Dict Contract

The `market_data` parameter is a dict to allow future stories to add fields without changing the framework signature:

```python
# Story 10.1 (this story) — minimum required:
market_data = {
    "current_price": Decimal("1050.00"),  # Current market price
}

# Story 10.4 adds:
market_data["atr_value"] = Decimal("25.50")  # ATR for target calc

# Story 10.5 adds:
market_data["sr_levels"] = [Decimal("1060.00"), Decimal("1020.00")]

# Story 10.6 adds:
market_data["confidence_score"] = 38  # Re-evaluated confidence
market_data["candles_elapsed"] = 5    # Candles since entry
market_data["max_candles"] = 8        # Max for this timeframe

# Story 10.4 adds (Momentum Death — actually Story 12.5):
market_data["rsi"] = 78.5
market_data["volume_delta"] = -0.15
```

### Per-Account Config Override Pattern

Follow `RiskConfig.from_database()` pattern from `risk_manager.py`:

```python
@classmethod
def from_database(cls, session, account_id: int | None = None) -> "ExitPriorityConfig":
    """Load config with per-account override support."""
    # 1. Load system_config defaults (category='exit_priority')
    # 2. If account_id provided, check account_config for overrides
    # 3. Account values take precedence over system defaults
```

### Config Seed Values

Category: `exit_priority`

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('exit_priority_enabled', 'true', 'bool', 'exit_priority', NULL, NULL, 'true', 'Enable/disable 6-level exit priority framework', TRUE),
    ('exit_priority_levels', '6', 'int', 'exit_priority', 1, 6, '6', 'Number of exit priority levels to evaluate', TRUE),
    ('exit_check_interval_seconds', '5', 'int', 'exit_priority', 1, 60, '5', 'Interval between exit condition checks (seconds)', TRUE),
    ('exit_audit_enabled', 'true', 'bool', 'exit_priority', NULL, NULL, 'true', 'Enable audit logging for all exit decisions', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Migration Numbering

Next migration after 011 is `012_add_exit_priority_config.sql`. Same idempotent INSERT pattern.

### Project Structure Notes

- `backend/core/exit_manager.py` — NEW file. Contains `ExitPriorityConfig`, `ExitCheckResult`, `ExitPriorityChecker`, exit reason constants
- `database/seeds/exit_priority_config.sql` — NEW file. 4 config params
- `database/schemas/migrations/012_add_exit_priority_config.sql` — NEW file. Idempotent seed insert
- `tests/test_exit_priority_framework.py` — NEW file. Comprehensive test suite

No existing files should be modified (this is a self-contained new feature). Stories 10.2-10.8 will modify `exit_manager.py` to replace stub checker methods with real implementations.

### Testing Pattern

- **Import Position from `backend.models.position`**: For creating test position objects. Alternatively, use a simple mock/namespace object with the required attributes (symbol, account_id, sl_price, direction, entry_price, status) to avoid DB dependency in unit tests.
- **Use `Decimal` for all prices**: Follow risk_manager test pattern.
- **Test all priority levels**: Verify order of evaluation, short-circuit behavior.
- **Test stop-loss thoroughly**: Long and short directions, exact boundary, None SL.
- **Test account isolation**: Multiple accounts, independent evaluation.
- **Test graceful degradation**: Missing market_data keys, None values, disabled framework.
- **Frozen dataclass**: Both config and result must be immutable.
- **Test baseline**: Current tests: ~2034 passed. All new tests must be additive.

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 10 — Story 10.1]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-7.1]
- [Source: _bmad-output/planning-artifacts/architecture.md#Phase 7 Dynamic Exit System]
- [Source: backend/core/risk_manager.py — existing SL/trailing SL patterns]
- [Source: backend/core/execution/exit_window.py — existing exit window checker pattern]
- [Source: backend/models/position.py — position model with exit-related fields]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
- Migration numbered 013 (not 012 as story originally specified) since 012 was taken by Story 9.3 vwap_pullback_config

### Completion Notes List
- All 6 tasks implemented and verified
- 33 tests written: 8 config, 3 constants, 3 result, 3 priority order, 6 stop-loss, 1 stubs, 3 account isolation, 1 disabled, 3 missing data, 2 exit reason
- All 35 tests pass (33 original + 2 code review fixes)
- Full regression: 2132 passed, 2 skipped (pre-existing)
- Code review fixes: evaluate() now respects priority_levels config, exception-handling path properly tested
- Pure engine pattern: checker receives position + market_data dict, does NOT query DB
- Frozen dataclasses for Config and Result
- from_database() with per-param try/except, per-account override support
- 6-level priority dispatch via _PRIORITY_CHECKERS list with short-circuit
- Stop-Loss (P1) fully implemented; P2-P6 are stubs returning (False, None, "")
- Exception handling in evaluate(): failed checkers logged at WARNING and skipped

### Change Log
- Created `backend/core/exit_manager.py` — EXIT_REASON constants, EXIT_PRIORITY_MAP, ExitPriorityConfig, ExitCheckResult, ExitPriorityChecker
- Created `tests/test_exit_priority_framework.py` — 35 comprehensive tests
- Code review: evaluate() now slices _PRIORITY_CHECKERS by config.priority_levels (M1)
- Code review: Exception-handling test now actually triggers try/except path with caplog verification (M2)
- Code review: Added priority_levels config test and empty positions edge case test
- Created `database/seeds/exit_priority_config.sql` — 4 config params (category: exit_priority)
- Created `database/schemas/migrations/013_add_exit_priority_config.sql` — idempotent INSERT

### File List
- `backend/core/exit_manager.py` (NEW)
- `tests/test_exit_priority_framework.py` (NEW)
- `database/seeds/exit_priority_config.sql` (NEW)
- `database/schemas/migrations/013_add_exit_priority_config.sql` (NEW)
