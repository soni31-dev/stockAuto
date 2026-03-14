# Story 10.2: 1R Profit Detection and Partial Exit

Status: done

## Story

As a trader,
I want 50% of the position closed when profit reaches 1R,
so that I lock in partial gains while letting the rest run.

## Acceptance Criteria

1. **Given** an open position with known entry and stop-loss, **When** unrealized profit reaches 1R (Risk = |Entry - StopLoss|, Profit = 1×Risk), **Then** the system detects that 1R has been reached and returns a partial exit signal.

2. **Given** a 1R profit signal is detected, **When** the partial exit executes, **Then** 50% of the position quantity is marked for exit at market price. For odd quantities, use `floor(quantity / 2)` to determine exit quantity.

3. **Given** partial exit configuration exists in `system_config`, **When** the config is loaded, **Then** `OneRProfitConfig` reads: `one_r_profit_enabled` (bool, default true), `one_r_profit_target_r` (float, default 1.0), `one_r_partial_exit_pct` (float, default 50.0) — all with frozen-dataclass defaults fallback.

4. **Given** a partial exit is triggered, **When** the positions table is updated, **Then** the columns `partial_exit_qty`, `partial_exit_price`, `partial_exit_time` are populated and the position `status` changes from `OPEN` to `PARTIAL_EXIT`.

5. **Given** a partial exit result is returned, **When** the checker evaluates a position, **Then** `OneRProfitResult` is a frozen dataclass with: `symbol`, `account_id`, `should_exit`, `exit_quantity`, `remaining_quantity`, `exit_price` (Decimal|None), `r_multiple` (Decimal), `unrealized_pnl` (Decimal), `details` (str).

6. **Given** a partial exit is triggered, **When** the exit is logged, **Then** the Telegram alert reads: "Partial exit: 1R achieved on [symbol]" with entry price, exit price, quantity exited, and profit realized.

7. **Given** exit logic operates on positions, **When** the 1R checker is invoked, **Then** it filters positions by `account_id` (account isolation) — each account's positions are evaluated independently.

8. **Given** the position has already had a partial exit (`status == PARTIAL_EXIT`), **When** the 1R checker re-evaluates, **Then** it returns `should_exit=False` (no double partial exit).

9. **Given** insufficient data (None sl_price, None entry_price, or position already closed), **When** the checker evaluates, **Then** it returns `should_exit=False` with appropriate details — never errors on missing data.

## Tasks / Subtasks

- [x] Task 1: Add partial exit columns to Position model and create migration (AC: #4)
  - [x] 1.1 Add columns to `backend/models/position.py`: `partial_exit_qty` (Integer, nullable), `partial_exit_price` (Numeric(12,4), nullable), `partial_exit_time` (DateTime, nullable)
  - [x] 1.2 Create migration `database/schemas/migrations/014_add_partial_exit_columns.sql` — ALTER TABLE positions ADD COLUMN for each new column (014 not 012, as 012-013 already taken)
  - [x] 1.3 Verify existing position queries still work with new nullable columns
- [x] Task 2: Create `OneRProfitConfig` frozen dataclass (AC: #3)
  - [x] 2.1 Module-level defaults: `_DEFAULT_ONE_R_ENABLED = True`, `_DEFAULT_ONE_R_TARGET_R = 1.0`, `_DEFAULT_ONE_R_PARTIAL_EXIT_PCT = 50.0`
  - [x] 2.2 `_ONE_R_PROFIT_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x] 2.3 `OneRProfitConfig` frozen dataclass with fields: `enabled`, `target_r`, `partial_exit_pct`
  - [x] 2.4 `defaults()` classmethod, `from_database(session, account_id=None)` classmethod with per-account override support and per-param try/except
- [x] Task 3: Create `OneRProfitResult` frozen dataclass (AC: #5)
  - [x] 3.1 Fields: `symbol`, `account_id`, `should_exit`, `exit_quantity`, `remaining_quantity`, `exit_price`, `r_multiple`, `unrealized_pnl`, `details`
  - [x] 3.2 All Decimal fields use `Decimal` type for financial precision
  - [x] 3.3 Factory method `no_exit(symbol, account_id)` returning default non-exit result
- [x] Task 4: Create `OneRProfitChecker` engine class (AC: #1, #2, #7, #8, #9)
  - [x] 4.1 `__init__(self, config: OneRProfitConfig | None = None)` storing config
  - [x] 4.2 `check(self, position, current_price: Decimal) -> OneRProfitResult` — core method
  - [x] 4.3 1R calculation: `sl_distance = abs(entry_price - sl_price)`, `unrealized_pnl = current_price - entry_price` (LONG) or `entry_price - current_price` (SHORT), `r_multiple = unrealized_pnl / sl_distance`
  - [x] 4.4 Trigger: `r_multiple >= config.target_r`
  - [x] 4.5 Exit quantity: `floor(position.quantity * config.partial_exit_pct / 100)`
  - [x] 4.6 Guard: if `config.enabled is False`, return `no_exit` immediately
  - [x] 4.7 Guard: if position has `status == "PARTIAL_EXIT"` or `partial_exit_qty is not None`, return `no_exit` (AC #8)
  - [x] 4.8 Guard: if `sl_price is None` or `entry_price is None` or `status != "OPEN"`, return `no_exit` (AC #9)
  - [x] 4.9 Guard: if `sl_distance == 0`, return `no_exit` (prevent division by zero)
  - [x] 4.10 `check_account(self, account_id, positions, current_prices: dict[str, Decimal]) -> list[OneRProfitResult]` — batch check with account isolation (AC #7)
- [x] Task 5: Create database seed and migration for config params (AC: #3)
  - [x] 5.1 `database/seeds/one_r_profit_config.sql` — 3 config params with `ON CONFLICT DO NOTHING`
  - [x] 5.2 `database/schemas/migrations/015_add_one_r_profit_config.sql` — idempotent INSERT for config params (015 not 013, as 013 already taken)
- [x] Task 6: Create comprehensive tests in `tests/test_one_r_profit.py` (all ACs)
  - [x] 6.1 Config tests: defaults, from_database, partial DB values, DB error fallback, frozen immutability, per-account override
  - [x] 6.2 Result tests: OneRProfitResult creation, no_exit factory, frozen immutability
  - [x] 6.3 1R detection tests: LONG position at exactly 1R, above 1R, below 1R
  - [x] 6.4 1R detection tests: SHORT position at exactly 1R, above 1R, below 1R
  - [x] 6.5 Exit quantity tests: even quantity (100 → 50), odd quantity (101 → 50 via floor), minimum quantity (1 → 0)
  - [x] 6.6 Guard clause tests: disabled config, already partial-exited, None sl_price, None entry_price, closed position, zero sl_distance
  - [x] 6.7 Account isolation tests: check_account filters by account_id
  - [x] 6.8 Custom config tests: different R-multiple (e.g., 1.5R), different exit percentage (e.g., 25%)
  - [x] 6.9 R-multiple precision tests: verify Decimal precision for financial calculations
  - [x] 6.10 Edge cases: quantity=1 yields exit_qty=0 (should_exit=False), very large r_multiple

## Dev Notes

### Critical Architecture Constraints

- **File location**: `backend/core/one_r_profit.py` — NEW file. The 1R profit detection is a SEPARATE mechanism from the 6-priority exit framework in `exit_manager.py`. The exit framework handles FULL position exits (SL, ATR Target, S/R Zone, etc.). The 1R profit checker handles PARTIAL exits — a distinct concern that runs alongside the exit framework, not inside it.
- **Pure engine pattern**: `OneRProfitChecker.check()` receives a position object and current price. It does NOT query the database or place orders. The caller handles DB writes, order placement, and notification.
- **Frozen dataclasses**: ALL config and result types MUST use `@dataclass(frozen=True)`.
- **NOT integrated into exit_manager.py**: The exit priority framework (Story 10.1) handles full position exits. Story 10.2 creates a standalone partial exit checker. The orchestrator (trade_manager) would call both the exit priority checker AND the 1R profit checker separately.
- **Financial precision**: Use `Decimal` for ALL price and P&L calculations. Never use `float` for money.

### 1R Profit Detection Logic

```python
def check(self, position, current_price: Decimal) -> OneRProfitResult:
    """
    Logic:
    1. Guard: config.enabled, position.status == "OPEN", no prior partial exit
    2. Guard: sl_price and entry_price not None, sl_distance != 0
    3. Calculate: sl_distance = abs(entry_price - sl_price)
    4. Calculate: unrealized_pnl = current_price - entry_price (LONG)
                                 = entry_price - current_price (SHORT)
    5. Calculate: r_multiple = unrealized_pnl / sl_distance
    6. If r_multiple >= config.target_r (default 1.0):
       - exit_quantity = floor(quantity * config.partial_exit_pct / 100)
       - if exit_quantity == 0: return no_exit (can't exit zero shares)
       - remaining_quantity = quantity - exit_quantity
       - return should_exit=True with all details
    7. Else: return should_exit=False
    """
```

**1R Calculation Example:**
- Entry: ₹1000, SL: ₹980 → sl_distance = ₹20 = 1R
- At price ₹1020 → unrealized_pnl = ₹20 = 1R → trigger partial exit
- Quantity: 100 → exit 50 (50%), keep 50

### Per-Account Config Override Pattern

Follow `RiskConfig.from_database()` pattern from `risk_manager.py`:

```python
@classmethod
def from_database(cls, session, account_id: str | None = None) -> "OneRProfitConfig":
    """Load config with per-account override support.

    1. Load system_config defaults (category='one_r_profit')
    2. If account_id provided, check account_config for overrides
    3. Account values take precedence over system defaults
    """
    from sqlalchemy import text

    try:
        # System defaults
        system_result = session.execute(
            text("SELECT parameter_name, parameter_value "
                 "FROM system_config WHERE category = 'one_r_profit'")
        ).fetchall()
        params = {r.parameter_name: r.parameter_value for r in system_result}

        # Per-account overrides
        if account_id is not None:
            acct_result = session.execute(
                text("SELECT parameter_name, parameter_value "
                     "FROM account_config WHERE account_id = :aid"),
                {"aid": account_id},
            ).fetchall()
            for r in acct_result:
                if r.parameter_name in _ONE_R_PROFIT_DB_PARAM_MAP:
                    params[r.parameter_name] = r.parameter_value

        # Parse with per-param try/except...
    except Exception:
        logger.warning("Failed to load 1R config, using defaults")
        return cls.defaults()
```

### Position Model Context

The position object needs these fields (from `backend/models/position.py`):
- `account_id`: str (UUID)
- `symbol`: str
- `direction`: str ("LONG" or "SHORT")
- `entry_price`: Decimal
- `quantity`: int
- `sl_price`: Decimal (nullable)
- `status`: str ("OPEN", "PARTIAL_EXIT", "CLOSED")
- `partial_exit_qty`: int (nullable) — NEW, added by this story
- `partial_exit_price`: Decimal (nullable) — NEW, added by this story
- `partial_exit_time`: DateTime (nullable) — NEW, added by this story

### Migration 012: Add Partial Exit Columns

```sql
-- Migration 012: Add partial exit columns to positions table (Story 10.2)
-- Idempotent: uses IF NOT EXISTS column check

ALTER TABLE positions ADD COLUMN IF NOT EXISTS partial_exit_qty INTEGER;
ALTER TABLE positions ADD COLUMN IF NOT EXISTS partial_exit_price NUMERIC(12,4);
ALTER TABLE positions ADD COLUMN IF NOT EXISTS partial_exit_time TIMESTAMPTZ;
```

### Config Seed Values

Category: `one_r_profit`

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('one_r_profit_enabled', 'true', 'bool', 'one_r_profit', NULL, NULL, 'true', 'Enable/disable 1R partial profit exit', TRUE),
    ('one_r_profit_target_r', '1.0', 'float', 'one_r_profit', 0.5, 5.0, '1.0', 'R-multiple threshold to trigger partial exit (1.0 = 1R)', TRUE),
    ('one_r_partial_exit_pct', '50.0', 'float', 'one_r_profit', 10.0, 75.0, '50.0', 'Percentage of position to exit at target (50 = 50%)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Relationship to Exit Priority Framework (Story 10.1)

The 6-priority exit framework (Story 10.1) handles **full position exits**:
1. Stop-Loss → closes entire position
2. ATR Target → closes entire position
3. S/R Zone → closes entire position
4. Momentum Death → closes entire position
5. Dead Trade → closes entire position
6. Max Time → closes entire position

The 1R profit checker (Story 10.2) handles **partial exits**:
- Runs **before or alongside** the exit framework
- Exits only 50% (configurable) of the position
- The remaining 50% continues under the exit framework
- Story 10.3 moves the remaining position's SL to breakeven
- Story 10.8 applies enhanced trailing to the remaining position

The orchestrator (trade_manager) calls both independently:
```python
# On each candle/tick for each position:
# 1. Check 1R partial exit (if position is OPEN and no prior partial exit)
one_r_result = one_r_checker.check(position, current_price)
if one_r_result.should_exit:
    # Place partial exit order, update position table
    pass

# 2. Check exit priority framework (always, for both OPEN and PARTIAL_EXIT positions)
exit_result = exit_checker.evaluate(position, market_data)
if exit_result.should_exit:
    # Place full exit order
    pass
```

### Testing Pattern

- **Mock position with SimpleNamespace**: Use `types.SimpleNamespace` or a mock object for position since the checker doesn't need a full ORM model — just attributes.
- **Use `Decimal` for all price/pnl values**: Follow risk_manager test pattern.
- **Test LONG and SHORT**: 1R detection works for both directions.
- **Test edge cases**: quantity=1 (exit 0 → no exit), zero sl_distance, already exited position.
- **Test financial precision**: Verify Decimal calculations don't lose precision.
- **Frozen dataclass**: Both config and result must be immutable.
- **Test baseline**: Current tests: ~2066 passed. All new tests must be additive.

### Project Structure Notes

- `backend/core/one_r_profit.py` — NEW file. Contains `OneRProfitConfig`, `OneRProfitResult`, `OneRProfitChecker`
- `backend/models/position.py` — MODIFIED. Add 3 new nullable columns
- `database/seeds/one_r_profit_config.sql` — NEW file. 3 config params
- `database/schemas/migrations/012_add_partial_exit_columns.sql` — NEW file. ALTER TABLE for positions
- `database/schemas/migrations/013_add_one_r_profit_config.sql` — NEW file. Idempotent seed insert
- `tests/test_one_r_profit.py` — NEW file. Comprehensive test suite

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 10 — Story 10.2]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-4.1 — 1R Profit Detection & Partial Exit Trigger]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-4.2 — Stop-Loss to Breakeven After Partial Exit]
- [Source: _bmad-output/planning-artifacts/architecture.md#Phase 7 Dynamic Exit System]
- [Source: _bmad-output/implementation-artifacts/10-1-exit-priority-framework-implementation.md — exit framework architecture]
- [Source: backend/core/risk_manager.py — per-account config override pattern, TrailingStopResult pattern]
- [Source: backend/models/position.py — position model with exit-related fields]
- [Source: backend/services/notification.py — Telegram alert patterns]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None

### Completion Notes List
- Implemented OneRProfitConfig frozen dataclass with defaults(), from_database() with per-account override support
- Implemented OneRProfitResult frozen dataclass with no_exit() factory method
- Implemented OneRProfitChecker with check() and check_account() methods — pure engine pattern
- 1R detection: sl_distance = |entry - sl|, r_multiple = unrealized_pnl / sl_distance, trigger at >= target_r
- 6 guard clauses: disabled, not OPEN, already partial exited, no SL, no entry, zero sl_distance
- Exit quantity uses math.floor(quantity * pct / 100); qty=0 → no exit (protects qty=1 edge case)
- Added 3 partial exit columns to Position model (partial_exit_qty, partial_exit_price, partial_exit_time)
- Migration numbers adjusted: 014 (columns) and 015 (config) since 012-013 were taken by Stories 9.3 and 10.1
- 40 tests covering all 9 ACs — all pass with 0 regressions (2174 total)

### Change Log
- 2026-03-12: Story 10.2 implemented — 1R profit detection with partial exit checker, config, result types, position model update, migrations, seed, 40 tests
- 2026-03-12: Code review fixes — M1: removed dead PARTIAL_EXIT status check; M2: check_account returns no_exit instead of false Decimal("0") for missing prices; M3: added negative R-multiple tests; L1: removed unused imports; L2: added details assertion to partial_exit_qty test. Tests: 40 → 43

### File List
- backend/core/one_r_profit.py (NEW)
- backend/models/position.py (MODIFIED — added 3 partial exit columns)
- database/schemas/migrations/014_add_partial_exit_columns.sql (NEW)
- database/schemas/migrations/015_add_one_r_profit_config.sql (NEW)
- database/seeds/one_r_profit_config.sql (NEW)
- tests/test_one_r_profit.py (NEW — 40 tests)
