# Story 3A.4: Account-Scoped Database Schema Migration

Status: done

## Story

As a system operator,
I want account_id added to all execution-related database tables,
so that all execution data is tracked per account.

## Acceptance Criteria

1. **Given** the accounts table exists (Story 3A.1), **When** the schema migration runs, **Then** `account_id` (UUID, FK to `accounts.id`) is added to: `audit_log`, `orb_ranges`.
2. **And** a default "primary" account record exists (from `database/seeds/default_account.sql`) so `account_id` has a valid FK target for existing data.
3. **And** existing rows in `audit_log` and `orb_ranges` are migrated to reference the default "primary" account.
4. **And** all existing queries continue to work (backward compatible — default `account_id` applied where missing).
5. **And** indexes are added on `account_id` for query performance.
6. **And** the `audit_trade_decision()` utility function accepts an optional `account_id` parameter that defaults to the primary account.
7. **And** all 875+ existing tests pass without modification (default account used implicitly).

## Tasks / Subtasks

- [x] Task 1: Create migration SQL for `audit_log` table (AC: #1, #2, #3, #5)
  - [x] 1.1 Write test: AuditLog ORM model has `account_id` field (UUID, FK to accounts.id)
  - [x] 1.2 Write test: AuditLog model creates instance with `account_id` parameter
  - [x] 1.3 Write test: AuditLog model `account_id` defaults to None (nullable for backward compat during migration)
  - [x] 1.4 Write test: AuditLog table has index on `account_id`
  - [x] 1.5 Update `backend/models/audit_log.py` — add `account_id` column (UUID, ForeignKey to `accounts.id`, nullable=True, indexed)
  - [x] 1.6 Create `database/schemas/migrations/001_add_account_id_to_audit_log.sql` — ALTER TABLE, backfill default account, add FK+index

- [x] Task 2: Create migration SQL for `orb_ranges` table (AC: #1, #2, #3, #5)
  - [x] 2.1 Write test: Verify `orb_ranges` migration SQL adds `account_id` column
  - [x] 2.2 Create `database/schemas/migrations/002_add_account_id_to_orb_ranges.sql` — ALTER TABLE, backfill default account, add FK+index
  - [x] 2.3 UNIQUE constraint preserved as `(symbol, trade_date)` — ORB ranges are shared market observations, not per-account data

- [x] Task 3: Update `audit_trade_decision()` utility (AC: #4, #6)
  - [x] 3.1 Write test: `audit_trade_decision()` accepts optional `account_id` parameter
  - [x] 3.2 Write test: `audit_trade_decision()` with `account_id=None` still works (backward compat)
  - [x] 3.3 Write test: `audit_trade_decision()` passes `account_id` to AuditLog constructor
  - [x] 3.4 Update `backend/utils/audit.py` — add `account_id: Optional[str] = None` parameter, pass to AuditLog

- [x] Task 4: Backward compatibility verification (AC: #4, #7)
  - [x] 4.1 Run full test suite — 894 passed, 2 skipped, 0 failures (no modifications to existing tests)
  - [x] 4.2 Verify existing audit tests pass unchanged (AuditLog model still works without account_id)
  - [x] 4.3 Verify existing account tests pass unchanged

- [x] Task 5: Create combined migration runner script (AC: #1, #2, #3)
  - [x] 5.1 Create `database/schemas/migrations/README.md` with migration ordering and instructions
  - [x] 5.2 Verify migration SQL is idempotent (safe to re-run) — verified via IF NOT EXISTS checks in all SQL

## Dev Notes

### Scope Clarification: Existing Tables Only

The epic AC mentions "positions, trades, orders, daily_pnl, audit_trail" but **only `audit_log` and `orb_ranges` currently exist** as database tables. The `positions`, `trades`, `orders`, and `daily_pnl` tables have NOT been created yet — they are planned for Epic 4 (Order Execution). When those tables are created in their respective stories, they MUST include `account_id` from the start. This story establishes the pattern.

### Tables to Modify

| Table | Current State | Change |
|-------|--------------|--------|
| `audit_log` | ORM model at `backend/models/audit_log.py`, no SQL schema file | Add `account_id` UUID column + FK + index |
| `orb_ranges` | SQL schema at `database/schemas/orb_ranges.sql`, no ORM model | Add `account_id` UUID column + FK + index, update UNIQUE constraint |

### Tables NOT Modified (Don't Exist Yet)

| Table | Planned In | Note |
|-------|-----------|------|
| `positions` | Epic 4 | Include `account_id` when created |
| `trades` | Epic 4 | Include `account_id` when created |
| `orders` | Epic 4 | Include `account_id` when created |
| `daily_pnl` | Epic 4 | Include `account_id` when created |

### Migration Strategy: Raw SQL (No Alembic)

This project does NOT use Alembic. Migrations are raw SQL files. Create a new `database/schemas/migrations/` directory for ALTER TABLE scripts. Follow this pattern for each table:

```sql
-- Step 1: Add nullable column
ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS account_id UUID;

-- Step 2: Backfill with default "primary" account
UPDATE audit_log SET account_id = (SELECT id FROM accounts WHERE account_name = 'primary' LIMIT 1)
WHERE account_id IS NULL;

-- Step 3: Add FK constraint
ALTER TABLE audit_log ADD CONSTRAINT fk_audit_log_account
    FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE;

-- Step 4: Add index
CREATE INDEX IF NOT EXISTS idx_audit_log_account_id ON audit_log(account_id);
```

**CRITICAL**: Column must be nullable initially so existing rows can be backfilled. Do NOT make it NOT NULL immediately — the backfill must run first.

### Default Account Pattern

The default "primary" account was created in Story 3A.1 via `database/seeds/default_account.sql`:
```sql
INSERT INTO accounts (account_name, broker, ...) VALUES ('primary', 'fyers', ...);
```
This account serves as the FK target for all legacy (pre-multi-account) data. The `account_id` in the ORM model should be nullable (`Optional[str]`) so that:
1. Existing code creating AuditLog entries without account_id still works
2. New code can pass account_id explicitly
3. Migration backfills existing rows with the primary account's UUID

### Existing Code to Modify

| File | Change |
|------|--------|
| `backend/models/audit_log.py` | Add `account_id` column (UUID, FK, nullable, indexed) |
| `backend/utils/audit.py` | Add optional `account_id` parameter to `audit_trade_decision()` |

### Existing Code — DO NOT Modify

| File | Reason |
|------|--------|
| `backend/models/account.py` | Account model is complete, no changes needed |
| `backend/models/base.py` | Base model unchanged |
| `backend/database.py` | Session factory unchanged |
| `backend/api/routes/accounts.py` | Account CRUD unchanged |
| `backend/services/account_auth_manager.py` | Auth manager unchanged |
| `backend/services/order_ws_orchestrator.py` | WS orchestrator unchanged |
| `database/schemas/orb_ranges.sql` | DO NOT modify original — create migration SQL instead |

### AuditLog Model Update Pattern

Current model (`backend/models/audit_log.py`):
```python
class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    # ... other columns
```

Add account_id:
```python
from sqlalchemy import ForeignKey
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[str | None] = mapped_column(
        PG_UUID(as_uuid=False),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
        default=None,
    )
    # ... rest unchanged
```

Use `PG_UUID(as_uuid=False)` to match the Account model's UUID type. The `as_uuid=False` stores as string, consistent with how `account.id` is used elsewhere (string comparison in `AccountAuthManager._managers` dict keys).

### Audit Utility Update Pattern

Current function signature:
```python
async def audit_trade_decision(
    event_type: str,
    event_description: str,
    ...
    timeframe: Optional[str] = None,
) -> None:
```

Add account_id as last optional parameter:
```python
async def audit_trade_decision(
    event_type: str,
    event_description: str,
    ...
    timeframe: Optional[str] = None,
    account_id: Optional[str] = None,  # NEW — pass to AuditLog
) -> None:
```

### ORB Ranges Migration Notes

The `orb_ranges` table has a UNIQUE constraint `(symbol, trade_date)`. For multi-account support, this must change to `(account_id, symbol, trade_date)` — different accounts may track the same symbol's ORB range independently. However, since ORB ranges are market data (same for all accounts), this change may NOT be needed. The ORB range is a market observation, not per-account data.

**Decision**: ORB ranges are shared market observations. Add `account_id` as nullable with NO unique constraint change. Per the architecture: "Market data WebSocket and depth WebSocket remain SHARED." ORB ranges are captured from shared market data, so they're inherently shared. The `account_id` column is added for future flexibility but defaults to the primary account for all rows.

### Project Structure Notes

- Migration SQL files go in NEW directory: `database/schemas/migrations/`
- Follow existing SQL naming: snake_case, descriptive
- Migration file naming: `NNN_description.sql` (e.g., `001_add_account_id_to_audit_log.sql`)
- ORM models in `backend/models/` (existing pattern)
- Tests in `tests/` (flat directory, no nesting)
- Test file naming: update existing `tests/test_audit.py` for new account_id tests

### Testing Standards

- Use `pytest` with `pytest-asyncio` for async tests
- Use `AsyncMock` for mocking database sessions
- Use `MagicMock` for sync methods
- Follow TDD: write failing test, implement, verify green
- Existing tests MUST NOT be modified — backward compatibility is critical
- New tests go in existing test files where applicable (e.g., add account_id tests to `tests/test_audit.py`)

### Technology Stack

- Python 3.11+, SQLAlchemy 2.0+ (Mapped/mapped_column style)
- PostgreSQL 15+ with `pgcrypto` extension (for `gen_random_uuid()`)
- No new dependencies needed — uses existing SQLAlchemy types
- `sqlalchemy.dialects.postgresql.UUID` for PostgreSQL UUID columns

### Security

- `account_id` is a UUID reference — no sensitive data
- FK constraint with `ON DELETE CASCADE` ensures data cleanup when accounts are removed
- No credential handling in this story

### Error Handling

- Migration SQL uses `IF NOT EXISTS` / `IF EXISTS` for idempotent execution
- AuditLog with missing `account_id` still works (nullable column, backward compat)
- `audit_trade_decision()` with `account_id=None` is valid (no breaking change)

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic-3A Story 3A.4]
- [Source: _bmad-output/planning-artifacts/architecture.md#Multi-Account Architecture]
- [Source: _bmad-output/planning-artifacts/architecture.md#Database Architecture]
- [Source: backend/models/audit_log.py — existing AuditLog ORM model]
- [Source: backend/utils/audit.py — existing audit utility function]
- [Source: database/schemas/orb_ranges.sql — existing ORB ranges schema]
- [Source: database/seeds/default_account.sql — default "primary" account seed]
- [Source: backend/models/account.py — Account model with UUID id]
- [Source: _bmad-output/implementation-artifacts/3a-3-per-account-order-websocket-connections.md — previous story]

### Previous Story Intelligence (3A.3)

- `OrderWebSocketOrchestrator` pattern: thin wrapper over existing managers, keyed by `account_id` string
- `authenticated_account_ids` property added to `AccountAuthManager` for public access (code review fix M1)
- Error isolation: wrap per-account operations in try/except, never let one account block others
- Singleton pattern: module-level `_instance` with getter function
- Test count after 3A.3: 873 passed, 2 skipped, 0 failures (now 875 collected)
- Code review found: avoid dead state dicts, use specific exception types
- Commit pattern: `feat: Story 3A.3 - Per-Account Order WebSocket Connections`

### Git Intelligence

Recent commits follow pattern: `feat: Story X.Y - Description`
Commit for this story should be: `feat: Story 3A.4 - Account-Scoped Database Schema Migration`

## Change Log

| Date | Author | Change |
|------|--------|--------|
| 2026-03-09 | Dev Agent | Implemented all 5 tasks (15 subtasks): Added account_id to AuditLog ORM model, created migration SQL for audit_log and orb_ranges, updated audit utility, full backward compat verified. 19 new tests, 894 total pass. |
| 2026-03-09 | Code Review | Fixed 1H+2M+1L issues: Changed ON DELETE CASCADE to SET NULL on audit_log FK (H1, SEBI compliance) and orb_ranges FK (M1), added table_schema filter to migration SQL information_schema queries (M2), replaced bare open() with Path.read_text() in migration tests (L1). 894 total pass. |

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

No debug issues encountered.

### Completion Notes List

- Added `account_id` column (UUID, FK to accounts.id, nullable, indexed) to `AuditLog` ORM model
- Created idempotent migration SQL for `audit_log` table: adds column, backfills with primary account, adds FK + index
- Created idempotent migration SQL for `orb_ranges` table: adds column, backfills with primary account, adds FK + index
- Preserved existing `UNIQUE(symbol, trade_date)` on `orb_ranges` — ORB ranges are shared market observations, not per-account
- Updated `audit_trade_decision()` to accept optional `account_id` parameter (defaults to None for backward compat)
- Created new `database/schemas/migrations/` directory with README for migration ordering
- 6 new AuditLog model tests (account_id column, FK, nullable, index, creation with/without)
- 13 new migration SQL validation tests (file existence, SQL content verification, idempotency)
- 2 new audit utility tests (account_id passed/not passed to AuditLog)  — total 19 new tests
- No existing tests modified — 894 passed, 2 skipped, 0 failures

### File List

- `backend/models/audit_log.py` (MODIFIED) — Added account_id column with UUID FK to accounts.id
- `backend/utils/audit.py` (MODIFIED) — Added optional account_id parameter to audit_trade_decision()
- `database/schemas/migrations/001_add_account_id_to_audit_log.sql` (NEW) — Migration SQL for audit_log
- `database/schemas/migrations/002_add_account_id_to_orb_ranges.sql` (NEW) — Migration SQL for orb_ranges
- `database/schemas/migrations/README.md` (NEW) — Migration ordering and instructions
- `tests/test_audit.py` (MODIFIED) — Added 8 new tests for account_id on model and utility
- `tests/test_schema_migrations.py` (NEW) — 13 tests validating migration SQL files
