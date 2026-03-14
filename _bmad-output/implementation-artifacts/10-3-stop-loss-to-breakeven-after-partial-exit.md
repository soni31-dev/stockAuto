# Story 10.3: Stop-Loss to Breakeven After Partial Exit

Status: done

## Story

As a trader,
I want stop-loss moved to breakeven after partial exit,
so that the remaining position has zero risk.

## Acceptance Criteria

1. **Given** a partial exit was executed at 1R profit (position `status == "PARTIAL_EXIT"`), **When** the breakeven update logic runs, **Then** the stop-loss is moved to the original entry price (breakeven).

2. **Given** the breakeven SL has been calculated, **When** the result is returned, **Then** it is a `BreakevenResult` frozen dataclass with: `symbol`, `account_id`, `should_update`, `new_sl_price`, `old_sl_price`, `entry_price`, `direction`, `update_reason`, `details`.

3. **Given** a position that has NOT had a partial exit (`status != "PARTIAL_EXIT"`), **When** the breakeven checker evaluates it, **Then** `should_update=False` and `update_reason="NO_PARTIAL_EXIT"`.

4. **Given** a LONG position where the trailing SL has already moved above entry price, **When** breakeven logic runs, **Then** `should_update=False` and `update_reason="SL_ALREADY_PAST_BREAKEVEN"` — never move SL backwards.

5. **Given** a SHORT position where the trailing SL has already moved below entry price, **When** breakeven logic runs, **Then** `should_update=False` and `update_reason="SL_ALREADY_PAST_BREAKEVEN"` — never move SL backwards.

6. **Given** the breakeven SL update is determined, **When** the audit trail logs it, **Then** the log includes: "Stop-loss moved to breakeven after 1R partial exit" with symbol, account_id, old SL, new SL (entry price).

7. **Given** breakeven config exists in `system_config`, **When** the config is loaded, **Then** `BreakevenConfig` reads: `breakeven_after_partial_enabled` (bool, default true), `breakeven_buffer_pct` (float, default 0.0) — with frozen-dataclass defaults fallback.

8. **Given** `breakeven_after_partial_enabled` is false in config, **When** the breakeven checker evaluates a position, **Then** `should_update=False` and `update_reason="BREAKEVEN_DISABLED"`.

9. **Given** the breakeven checker receives invalid data (None entry_price, None sl_price, or invalid direction), **When** it evaluates, **Then** `should_update=False` and `update_reason="INVALID_INPUT"` — no crash, graceful handling.

## Tasks / Subtasks

- [x] Task 1: Create `BreakevenConfig` frozen dataclass (AC: #7, #8)
  - [x] 1.1 `BreakevenConfig` with fields: `enabled` (bool, default True), `buffer_pct` (float, default 0.0)
  - [x] 1.2 `_BREAKEVEN_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x] 1.3 `defaults()` classmethod, `from_database(session)` classmethod with per-param try/except
  - [x] 1.4 Module-level defaults: `_DEFAULT_BREAKEVEN_ENABLED = True`, `_DEFAULT_BREAKEVEN_BUFFER_PCT = 0.0`
- [x] Task 2: Create `BreakevenResult` frozen dataclass (AC: #2)
  - [x] 2.1 Fields: `symbol`, `account_id`, `should_update`, `new_sl_price`, `old_sl_price`, `entry_price`, `direction`, `update_reason`, `details`
  - [x] 2.2 `new_sl_price` is `Decimal` (entry_price + buffer for LONG, entry_price - buffer for SHORT)
  - [x] 2.3 `no_update()` factory classmethod for returning a "no update needed" result with reason
- [x] Task 3: Create `BreakevenChecker` engine class (AC: #1, #3, #4, #5, #6, #8, #9)
  - [x] 3.1 `__init__(self, config: BreakevenConfig | None = None)` storing config
  - [x] 3.2 `check(self, symbol: str, account_id: str, entry_price: Decimal, sl_price: Decimal, direction: str, status: str) -> BreakevenResult` — core method
  - [x] 3.3 Guard: `config.enabled == False` → `should_update=False`, reason `"BREAKEVEN_DISABLED"`
  - [x] 3.4 Guard: `status != "PARTIAL_EXIT"` → `should_update=False`, reason `"NO_PARTIAL_EXIT"`
  - [x] 3.5 Guard: invalid inputs (None values, bad direction) → `should_update=False`, reason `"INVALID_INPUT"`
  - [x] 3.6 Breakeven SL: LONG → `new_sl = entry_price + (entry_price * buffer_pct)`, SHORT → `new_sl = entry_price - (entry_price * buffer_pct)`
  - [x] 3.7 Direction guard: LONG → if `sl_price >= new_sl`, return `"SL_ALREADY_PAST_BREAKEVEN"`; SHORT → if `sl_price <= new_sl`, return `"SL_ALREADY_PAST_BREAKEVEN"`
  - [x] 3.8 Success: `should_update=True`, `new_sl_price=new_sl`, reason `"BREAKEVEN_MOVE"`, details include old/new SL and entry
  - [x] 3.9 Logging: log breakeven determination at INFO level, invalid inputs at WARNING
- [x] Task 4: Create database seed for config params (AC: #7)
  - [x] 4.1 `database/seeds/breakeven_config.sql` — 2 config params with `ON CONFLICT DO NOTHING`
- [x] Task 5: Create database migration (AC: #7)
  - [x] 5.1 `database/schemas/migrations/016_add_breakeven_config.sql` — idempotent INSERT (016 is next available after 015)
- [x] Task 6: Create comprehensive tests in `tests/test_breakeven_manager.py` (all ACs)
  - [x] 6.1 Config tests: defaults, from_database, partial DB values, DB error fallback, frozen immutability, disabled toggle
  - [x] 6.2 Result tests: create with all fields, frozen immutability, no_update factory
  - [x] 6.3 Breakeven move: LONG partial exit → SL moved to entry, should_update=True
  - [x] 6.4 Breakeven move: SHORT partial exit → SL moved to entry, should_update=True
  - [x] 6.5 No partial exit: status="OPEN" → should_update=False, reason="NO_PARTIAL_EXIT"
  - [x] 6.6 SL already past breakeven (LONG): sl_price > entry_price → should_update=False
  - [x] 6.7 SL already past breakeven (SHORT): sl_price < entry_price → should_update=False
  - [x] 6.8 SL exactly at entry: should_update=False, reason="SL_ALREADY_PAST_BREAKEVEN"
  - [x] 6.9 Disabled config: enabled=False → should_update=False, reason="BREAKEVEN_DISABLED"
  - [x] 6.10 Invalid input: None entry_price → should_update=False, reason="INVALID_INPUT"
  - [x] 6.11 Invalid input: None sl_price → should_update=False, reason="INVALID_INPUT"
  - [x] 6.12 Invalid input: bad direction → should_update=False, reason="INVALID_INPUT"
  - [x] 6.13 Buffer offset: buffer_pct=0.001 → LONG new_sl slightly above entry, SHORT slightly below
  - [x] 6.14 Symbol and account_id passthrough in result
  - [x] 6.15 WARNING log for invalid inputs (caplog verification)

## Dev Notes

### Critical Architecture Constraints

- **File location**: `backend/core/breakeven_manager.py` — **NEW file**. Lives in `backend/core/` alongside `risk_manager.py` and future `one_r_profit.py` (Story 10.2). Separate file because breakeven is a distinct post-partial-exit concern, not part of initial SL calculation or trailing SL.
- **Pure engine pattern**: `BreakevenChecker.check()` receives position data (entry_price, sl_price, direction, status). It does **NOT** query the database, modify orders, or call broker APIs. The caller provides all inputs and handles broker order modification.
- **Frozen dataclasses**: ALL config and result types MUST use `@dataclass(frozen=True)`.
- **NOT integrated into exit_manager.py in this story**: Story 10.3 creates the standalone breakeven checker. The caller (orchestrator) will invoke it after a successful partial exit (Story 10.2) and then call `modify_order()` on the FYERS client to update the broker SL order.
- **No new DB columns needed**: The `positions` table already has `sl_price` (updated to breakeven value) and `entry_price` (used as target). The `partial_exit_qty`, `partial_exit_price`, `partial_exit_time` columns are added by Story 10.2. The `status` field already supports `"PARTIAL_EXIT"`.

### Dependency on Story 10.2 (1R Profit Detection)

Story 10.3 is triggered AFTER Story 10.2's partial exit. The flow is:
1. **Story 10.2**: Detects 1R profit → exits 50% → sets `status = "PARTIAL_EXIT"`
2. **Story 10.3**: Checks if `status == "PARTIAL_EXIT"` → moves SL to entry_price (breakeven)
3. **Story 10.8** (future): Remaining 50% gets enhanced trailing SL

The `BreakevenChecker` ONLY checks the condition and returns a result. It does NOT depend on Story 10.2's code at runtime — it only depends on the position having `status == "PARTIAL_EXIT"` which Story 10.2 sets.

### Breakeven Logic

```python
def check(
    self,
    symbol: str,
    account_id: str,
    entry_price: Decimal,
    sl_price: Decimal,
    direction: str,    # "LONG" or "SHORT"
    status: str,       # "OPEN", "PARTIAL_EXIT", "CLOSED"
) -> BreakevenResult:
    """
    Logic:
    1. If config.enabled is False → return no_update("BREAKEVEN_DISABLED")
    2. If status != "PARTIAL_EXIT" → return no_update("NO_PARTIAL_EXIT")
    3. Calculate new_sl:
       - LONG: new_sl = entry_price + (entry_price * buffer_pct)
       - SHORT: new_sl = entry_price - (entry_price * buffer_pct)
    4. Direction guard (never move SL backwards):
       - LONG: if sl_price >= new_sl → return no_update("SL_ALREADY_PAST_BREAKEVEN")
       - SHORT: if sl_price <= new_sl → return no_update("SL_ALREADY_PAST_BREAKEVEN")
    5. Return should_update=True, new_sl_price=new_sl, reason="BREAKEVEN_MOVE"
    """
```

**Buffer offset**: Default `buffer_pct = 0.0` means exact breakeven (SL at entry_price). If set to e.g. 0.001 (0.1%), the SL is placed slightly above entry for LONG (covering transaction costs) or slightly below for SHORT. The AC says "moved to the original entry price (breakeven)" so the default is 0.0.

### Direction Guard — Never Move SL Backwards

This is critical: if the trailing SL (Story 4.6) has already moved the SL past the entry price (e.g., LONG trade where trailing moved SL to entry + 5%), the breakeven logic must NOT move it back to entry. The check is:

```python
# LONG: SL should only go UP (never decrease)
if direction == "LONG" and sl_price >= new_sl:
    return BreakevenResult(..., should_update=False, update_reason="SL_ALREADY_PAST_BREAKEVEN")

# SHORT: SL should only go DOWN (never increase)
if direction == "SHORT" and sl_price <= new_sl:
    return BreakevenResult(..., should_update=False, update_reason="SL_ALREADY_PAST_BREAKEVEN")
```

This mirrors the direction guard in `evaluate_trailing_sl()` in `risk_manager.py` (lines that check "no backward movement").

### Config Loading Pattern (Follow Exactly)

```python
_BREAKEVEN_DB_PARAM_MAP: dict[str, str] = {
    "breakeven_after_partial_enabled": "enabled",
    "breakeven_buffer_pct": "buffer_pct",
}
```

Module-level defaults:
```python
_DEFAULT_BREAKEVEN_ENABLED = True
_DEFAULT_BREAKEVEN_BUFFER_PCT = 0.0
```

Query should scope with: `WHERE category = 'breakeven'`.

### Seed File Config Params

Category: `breakeven`

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('breakeven_after_partial_enabled', 'true', 'bool', 'breakeven', NULL, NULL, 'true', 'Enable automatic SL move to breakeven after 1R partial exit', TRUE),
    ('breakeven_buffer_pct', '0.0', 'float', 'breakeven', 0.0, 0.01, '0.0', 'Buffer above/below entry price for breakeven SL (0.0 = exact entry)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Migration Numbering

Next migration is `013_add_breakeven_config.sql` (after existing `012_add_vwap_pullback_config.sql`). Contains the same INSERT as the seed file — idempotent for production.

**Note**: Stories 10.1 and 10.2 are `ready-for-dev` but not yet implemented. If they are implemented before Story 10.3, their migrations will take 013+ and this story's migration number will need adjustment. The dev agent should check the latest migration number at implementation time.

### Caller Integration Pattern

The orchestrator calls the breakeven checker after a successful partial exit:

```python
# After 1R partial exit (Story 10.2)
one_r_result = one_r_checker.check(position_data)
if one_r_result.should_exit:
    # Execute partial exit via FYERS
    await fyers_client.place_order(partial_exit_order)
    # Update position status to PARTIAL_EXIT
    position.status = "PARTIAL_EXIT"

    # Immediately check breakeven (Story 10.3)
    breakeven_result = breakeven_checker.check(
        symbol=position.symbol,
        account_id=position.account_id,
        entry_price=position.entry_price,
        sl_price=position.sl_price,
        direction=position.direction,
        status=position.status,  # "PARTIAL_EXIT"
    )
    if breakeven_result.should_update:
        # Modify SL order via FYERS
        await fyers_client.modify_order({
            "id": position.sl_order_id,
            "type": 3,  # SL-M order type
            "stopPrice": float(breakeven_result.new_sl_price),
        })
        # Update position in DB
        position.sl_price = breakeven_result.new_sl_price
        # Audit log
        await audit_breakeven_event(breakeven_result)
```

### Existing Code Context

**Position Model** (`backend/models/position.py`):
- `entry_price: Mapped[float]` — Numeric(12,4), the breakeven target
- `sl_price: Mapped[float]` — Numeric(12,4), current SL (to be updated)
- `status: Mapped[str]` — "OPEN", "PARTIAL_EXIT", "CLOSED"
- `direction: Mapped[str]` — "LONG" or "SHORT"
- `account_id: Mapped[str]` — UUID FK to accounts
- `sl_order_id: Mapped[str | None]` — FYERS order ID for SL modification

**RiskManager** (`backend/core/risk_manager.py`):
- `evaluate_trailing_sl()` — Returns `TrailingStopResult` with direction guard (never move SL backwards)
- `TrailingStopResult.should_update` — Same pattern as `BreakevenResult.should_update`
- `TrailingStopResult.update_reason` — Same pattern: `"NOT_ACTIVATED"`, `"NO_IMPROVEMENT"`, etc.
- Direction guard pattern: LONG → new_sl must be > current_sl; SHORT → new_sl must be < current_sl

**FYERS Client** (`backend/services/fyers_client.py`):
- `modify_order(order_data: dict) -> OrderResponse` — Updates broker SL order
- Data dict: `{"id": "order_id", "type": 3, "stopPrice": new_sl_price}`
- Returns `OrderResponse(order_id, status, message, success)`

### Testing Pattern

- **Use Decimal for prices**: `from decimal import Decimal` — all `entry_price`, `sl_price`, `new_sl_price` values should be Decimal
- **Test both LONG and SHORT**: Every breakeven scenario needs both direction tests
- **Test direction guard thoroughly**: SL already past breakeven is a critical edge case
- **Test boundary**: SL exactly at entry_price (already at breakeven)
- **Test disabled config**: `enabled=False` short-circuits all logic
- **caplog for WARNING logs**: Verify warning emissions for invalid inputs
- **Test baseline**: Current tests: ~2099 passed. All new tests must be additive.

### Edge Cases to Handle

1. **SL already at breakeven**: `sl_price == entry_price` → `should_update=False` (no change needed)
2. **SL past breakeven (LONG)**: `sl_price > entry_price` → don't move backwards
3. **SL past breakeven (SHORT)**: `sl_price < entry_price` → don't move backwards
4. **Position still OPEN**: Not yet partial exited → `"NO_PARTIAL_EXIT"`
5. **Position CLOSED**: Already fully closed → `"NO_PARTIAL_EXIT"`
6. **Invalid direction**: Not "LONG" or "SHORT" → `"INVALID_INPUT"`
7. **Zero entry_price**: Division risk with buffer_pct → return `"INVALID_INPUT"`
8. **Negative prices**: Should not occur for stocks, no need to handle
9. **Buffer_pct > 0**: SL placed slightly above/below entry for transaction cost coverage

### Project Structure Notes

- `backend/core/breakeven_manager.py` — NEW file. Contains `BreakevenConfig`, `BreakevenResult`, `BreakevenChecker`
- `database/seeds/breakeven_config.sql` — NEW file. 2 config params
- `database/schemas/migrations/013_add_breakeven_config.sql` — NEW file. Idempotent seed insert
- `tests/test_breakeven_manager.py` — NEW file. Comprehensive test suite

No existing files should be modified (this is a self-contained new feature).

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 10 — Story 10.3]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-8.3 — SL to breakeven after 1R partial exit]
- [Source: _bmad-output/implementation-artifacts/10-2-1r-profit-detection-and-partial-exit.md — Story 10.2 partial exit spec]
- [Source: backend/core/risk_manager.py — TrailingStopResult pattern, direction guard]
- [Source: backend/models/position.py — Position model with sl_price, entry_price, status]
- [Source: backend/services/fyers_client.py — modify_order() for broker SL update]
- [Source: database/schemas/positions.sql — positions table schema]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None

### Completion Notes List
- Implemented BreakevenConfig frozen dataclass with defaults(), from_database() with per-param try/except
- Implemented BreakevenResult frozen dataclass with no_update() factory method
- Implemented BreakevenChecker with check() method — pure engine pattern
- 5 guard clauses: disabled, not PARTIAL_EXIT, None entry/sl, bad direction
- Direction guard: LONG → never decrease SL; SHORT → never increase SL; includes SL == entry (already at breakeven)
- Buffer offset: LONG new_sl = entry + entry*buffer, SHORT new_sl = entry - entry*buffer
- INFO logging on breakeven move, WARNING logging on invalid inputs
- Migration number adjusted: 016 (013-015 taken by Stories 9.3, 10.1, 10.2)
- 30 tests covering all 9 ACs — all pass with 0 regressions (2207 total)

### Change Log
- 2026-03-12: Story 10.3 implemented — breakeven manager with checker, config, result types, seed, migration, 30 tests

### File List
- backend/core/breakeven_manager.py (NEW)
- database/seeds/breakeven_config.sql (NEW)
- database/schemas/migrations/016_add_breakeven_config.sql (NEW)
- tests/test_breakeven_manager.py (NEW — 30 tests)
