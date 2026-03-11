# Story 3A.5: Per-Account Configuration System

Status: done

## Story

As a system operator,
I want account-specific configuration (capital, risk limits) separated from shared analysis configuration,
so that each account can have different risk parameters while sharing pattern detection settings.

## Acceptance Criteria

1. **Given** the accounts table exists and system_config table contains 54+ parameters, **When** the configuration system loads, **Then** parameters are classified as SHARED (analysis, patterns, indicators) or PER-ACCOUNT (capital, risk limits, position sizing).
2. **And** a new `account_config` table exists with columns: `id` (SERIAL), `account_id` (UUID FK), `parameter_name` (TEXT), `parameter_value` (TEXT), `data_type` (VARCHAR) — mirroring `system_config` structure.
3. **And** per-account config overrides shared defaults (`account_config` > `system_config` for per-account params).
4. **And** API endpoints exist: `GET /api/v1/accounts/{id}/config`, `PATCH /api/v1/accounts/{id}/config`.
5. **And** shared config remains at `GET /api/v1/config` (unchanged from Story 1.9).
6. **And** per-account parameters include at minimum: `capital_amount`, `risk_per_trade_pct`, `daily_loss_limit_pct`, `max_symbol_allocation_pct`, `max_open_positions`.
7. **And** each account defaults to shared config values until explicitly overridden.
8. **And** all 894+ existing tests pass without modification.

## Tasks / Subtasks

- [x] Task 1: Create `account_config` table schema and ORM model (AC: #2)
  - [x] 1.1 Write test: AccountConfig ORM model exists with correct columns (id, account_id, parameter_name, parameter_value, data_type)
  - [x] 1.2 Write test: AccountConfig has FK to accounts.id with ON DELETE CASCADE
  - [x] 1.3 Write test: AccountConfig has UNIQUE constraint on (account_id, parameter_name)
  - [x] 1.4 Write test: AccountConfig has index on account_id
  - [x] 1.5 Create `backend/models/account_config.py` — ORM model
  - [x] 1.6 Create `database/schemas/account_config.sql` — SQL schema
  - [x] 1.7 Create `database/seeds/account_config_defaults.sql` — seed per-account parameter definitions into system_config with category 'per_account'

- [x] Task 2: Implement config resolution service (AC: #1, #3, #7)
  - [x] 2.1 Write test: `get_effective_config(account_id, parameter_name)` returns account_config value when override exists
  - [x] 2.2 Write test: `get_effective_config(account_id, parameter_name)` falls back to system_config when no override
  - [x] 2.3 Write test: `get_all_effective_config(account_id)` returns merged dict (account overrides + system defaults for per-account params)
  - [x] 2.4 Write test: `get_per_account_parameters()` returns list of parameter names classified as per-account
  - [x] 2.5 Write test: Shared parameters (pattern detection, indicators) are never returned as per-account
  - [x] 2.6 Implement `backend/services/config_resolver.py` — ConfigResolver class

- [x] Task 3: Implement per-account config API endpoints (AC: #4, #5)
  - [x] 3.1 Write test: `GET /api/v1/accounts/{id}/config` returns effective config (merged account + system defaults)
  - [x] 3.2 Write test: `GET /api/v1/accounts/{id}/config` returns 404 for non-existent account
  - [x] 3.3 Write test: `PATCH /api/v1/accounts/{id}/config` creates/updates account_config override
  - [x] 3.4 Write test: `PATCH /api/v1/accounts/{id}/config` validates data_type and min/max from system_config
  - [x] 3.5 Write test: `PATCH /api/v1/accounts/{id}/config` rejects non-per-account parameters (shared params can't be overridden per-account)
  - [x] 3.6 Write test: `GET /api/v1/config` still works unchanged (shared config endpoint)
  - [x] 3.7 Create Pydantic schemas: `AccountConfigResponse`, `AccountConfigUpdate` in `backend/schemas/account_config.py`
  - [x] 3.8 Implement endpoints in `backend/api/routes/account_config.py`
  - [x] 3.9 Register route in `backend/main.py`

- [x] Task 4: Seed per-account parameter definitions (AC: #1, #6)
  - [x] 4.1 Write test: Per-account parameters exist in system_config with category 'per_account'
  - [x] 4.2 Create seed SQL with these per-account parameters: capital_amount, risk_per_trade_pct, daily_loss_limit_pct, max_symbol_allocation_pct, max_open_positions
  - [x] 4.3 Verify shared parameters are NOT classified as per-account

- [x] Task 5: Backward compatibility verification (AC: #5, #8)
  - [x] 5.1 Run full test suite — verify 894+ tests pass with no modifications
  - [x] 5.2 Verify existing config endpoint unchanged
  - [x] 5.3 Verify existing account tests pass unchanged

## Dev Notes

### Architecture: Two-Level Configuration Hierarchy

Per architecture decision:
- **Level 1 (Shared)**: `system_config` table — analysis params, pattern settings, indicators, timeframe config
- **Level 2 (Per-Account)**: `account_config` table — capital, risk %, position limits, trading enabled/disabled
- **Resolution**: `account_config` overrides `system_config` for per-account parameters only
- **API**: `/api/v1/config` (shared), `/api/v1/accounts/{id}/config` (per-account)

### Per-Account Parameters (Minimum Set)

These parameters can vary between accounts:

| Parameter | Type | Default | Min | Max | Description |
|-----------|------|---------|-----|-----|-------------|
| `capital_amount` | float | 0 | 0 | 10000000 | Trading capital for this account |
| `risk_per_trade_pct` | float | 1.0 | 0.5 | 2.0 | % of capital risked per trade |
| `daily_loss_limit_pct` | float | 3.0 | 1.0 | 10.0 | Max daily loss before halting |
| `max_symbol_allocation_pct` | float | 20.0 | 5.0 | 50.0 | Max capital per single stock |
| `max_open_positions` | int | 3 | 1 | 10 | Max concurrent positions |

### Shared Parameters (NOT Per-Account)

Everything else in system_config stays shared. This includes all pattern detection, EMA/RSI/MACD, timeframe priority, exit windows, confidence scoring, ORB, scanner config. The analysis engine is "one brain" — shared across all accounts.

### Existing Config Infrastructure

| Component | File | Status |
|-----------|------|--------|
| system_config SQL schema | `database/schemas/system_config.sql` | EXISTS — has id, parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable |
| Config API endpoint | `backend/api/routes/config.py` | EXISTS — STUB returning `{"config": {}, "editable": false}`. DO NOT modify this stub. |
| PatternConfig loader | `backend/core/pattern_detector.py` | EXISTS — frozen dataclass with `from_database()`. DO NOT modify. |
| Config seeds | `database/seeds/*.sql` | EXISTS — 54+ params. DO NOT modify existing seeds. |
| Config tests | `tests/test_configuration.py` | EXISTS — tests .env and settings. DO NOT modify. |

### account_config Table Design

Mirror `system_config` structure but simpler — no need for category, min_value, max_value, default_value, description, is_editable on the override table. Those metadata fields live on `system_config` and are used for validation when creating/updating account overrides.

```sql
CREATE TABLE IF NOT EXISTS account_config (
    id SERIAL PRIMARY KEY,
    account_id UUID NOT NULL,
    parameter_name TEXT NOT NULL,
    parameter_value TEXT NOT NULL,
    data_type VARCHAR(20) NOT NULL CHECK (data_type IN ('int', 'float', 'bool', 'string', 'json')),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(account_id, parameter_name),
    FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE
);
```

**ON DELETE CASCADE** is correct here (unlike audit_log which used SET NULL). Per-account config overrides have no value without the account — if an account is hard-deleted, its config should be cleaned up.

### Config Resolution Logic

```python
class ConfigResolver:
    async def get_effective_config(self, account_id: str, parameter_name: str, db: AsyncSession) -> str | None:
        """Get effective value: account_config override > system_config default."""
        # 1. Check if parameter is per-account type
        # 2. If per-account, check account_config for override
        # 3. If no override, fall back to system_config
        # 4. If shared parameter, always return from system_config

    async def get_all_effective_config(self, account_id: str, db: AsyncSession) -> dict:
        """Get all per-account params with effective values (overrides + defaults)."""

    def get_per_account_parameters(self) -> list[str]:
        """Return list of parameter names that can be overridden per-account."""
        return [
            "capital_amount", "risk_per_trade_pct", "daily_loss_limit_pct",
            "max_symbol_allocation_pct", "max_open_positions",
        ]
```

### API Endpoint Design

**GET `/api/v1/accounts/{id}/config`**
```json
{
  "account_id": "uuid",
  "parameters": [
    {
      "parameter_name": "risk_per_trade_pct",
      "effective_value": "1.5",
      "source": "account_override",
      "data_type": "float",
      "default_value": "1.0",
      "min_value": 0.5,
      "max_value": 2.0
    },
    {
      "parameter_name": "max_open_positions",
      "effective_value": "3",
      "source": "system_default",
      "data_type": "int",
      "default_value": "3",
      "min_value": 1,
      "max_value": 10
    }
  ]
}
```

**PATCH `/api/v1/accounts/{id}/config`**
```json
{
  "parameter_name": "risk_per_trade_pct",
  "parameter_value": "1.5"
}
```

Validation rules:
1. Parameter must be in the per-account parameters list
2. Value must match data_type from system_config
3. Value must be within min_value/max_value from system_config (if set)

### Per-Account Parameter Identification Strategy

Instead of adding a new column to `system_config`, use the `category` field. Create a new seed file that inserts per-account parameter entries with `category = 'per_account'`. The existing risk_management parameters (`risk_per_trade_pct`, `daily_loss_limit_pct`, etc.) already exist in `system_config` seeds — the new seed adds `category = 'per_account'` entries that coexist.

**Wait — re-reading the existing seeds:** The existing `system_config.sql` seed already has these as `category = 'risk_management'`. Rather than changing their category (which would break the semantic grouping), add a boolean `is_per_account` column to `system_config` or identify them by parameter name in code.

**Decision**: Keep it simple — define the per-account parameter list in code (`ConfigResolver.get_per_account_parameters()`). The 5 parameters are a small, well-defined set. No schema changes to system_config needed.

### Existing Code — DO NOT Modify

| File | Reason |
|------|--------|
| `database/schemas/system_config.sql` | Existing schema is stable |
| `database/seeds/system_config.sql` | Existing seeds are stable |
| `database/seeds/*_config.sql` | All existing seed files untouched |
| `backend/api/routes/config.py` | Shared config stub stays as-is |
| `backend/core/pattern_detector.py` | PatternConfig loader unchanged |
| `backend/models/account.py` | Account model unchanged |
| `tests/test_configuration.py` | Existing config tests unchanged |
| `tests/test_pattern_config.py` | Existing pattern tests unchanged |

### File Locations

| Purpose | File |
|---------|------|
| New ORM model | `backend/models/account_config.py` |
| New SQL schema | `database/schemas/account_config.sql` |
| New config resolver | `backend/services/config_resolver.py` |
| New API routes | `backend/api/routes/account_config.py` |
| New Pydantic schemas | `backend/schemas/account_config.py` |
| New tests | `tests/test_account_config.py` |
| Modify for route registration | `backend/main.py` |

### Project Structure Notes

- New files follow existing naming conventions: snake_case, descriptive
- ORM models in `backend/models/` alongside existing `account.py`, `audit_log.py`
- API routes in `backend/api/routes/` alongside existing `accounts.py`, `config.py`
- Pydantic schemas in `backend/schemas/` alongside existing `account.py`
- Services in `backend/services/` alongside existing `account_auth_manager.py`
- Tests in `tests/` (flat directory)

### Testing Standards

- Use `pytest` with `pytest-asyncio` for async tests
- Use `AsyncMock` for mocking database sessions
- Use `MagicMock` for sync methods
- Follow TDD: write failing test, implement, verify green
- Test API endpoints with `starlette.testclient.TestClient`
- Use JWT token from `create_access_token({"sub": "admin"})` for auth
- Existing tests MUST NOT be modified

### Technology Stack

- Python 3.11+, SQLAlchemy 2.0+ (Mapped/mapped_column style)
- PostgreSQL 15+ with `pgcrypto` extension
- FastAPI with Pydantic v2 for API schemas
- `sqlalchemy.dialects.postgresql.UUID` for UUID columns
- No new dependencies needed

### Security

- All account config endpoints require JWT authentication (`get_current_user` dependency)
- Account existence validated before config operations (404 for invalid account_id)
- Parameter validation prevents out-of-range values
- No credential handling in this story

### Error Handling

- 404 if account_id not found
- 400 if parameter_name is not a per-account parameter
- 400 if parameter_value fails type/range validation
- 422 for malformed request body

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic-3A Story 3A.5]
- [Source: _bmad-output/planning-artifacts/architecture.md#Configuration Hierarchy]
- [Source: _bmad-output/planning-artifacts/architecture.md#Multi-Account Architecture]
- [Source: database/schemas/system_config.sql — existing config table schema]
- [Source: backend/api/routes/config.py — existing config API stub]
- [Source: backend/core/pattern_detector.py — PatternConfig from_database pattern]
- [Source: _bmad-output/implementation-artifacts/3a-4-account-scoped-database-schema-migration.md — previous story]

### Previous Story Intelligence (3A.4)

- ON DELETE SET NULL for compliance data (audit_log); ON DELETE CASCADE for non-compliance data (account_config overrides)
- Migration SQL: idempotent with `IF NOT EXISTS`, `table_schema = current_schema()` filter
- ORM model: use `UUID(as_uuid=False)` with `Mapped[str]` for account_id FK
- Use `ForeignKey("accounts.id", ondelete="CASCADE")` for account_config
- Test count after 3A.4: 894 passed, 2 skipped, 0 failures
- Code review found: always use SET NULL for compliance data; bare `open()` should use `Path.read_text()`

### Git Intelligence

Recent commits follow pattern: `feat: Story X.Y - Description`
Commit for this story should be: `feat: Story 3A.5 - Per-Account Configuration System`

## Change Log

| Date | Author | Change |
|------|--------|--------|
| 2026-03-09 | Dev Agent | Implemented all 5 tasks (28 subtasks): AccountConfig ORM model + SQL schema, ConfigResolver service, per-account config API endpoints (GET/PATCH), Pydantic schemas, seed SQL, backward compat verified. 37 new tests, 931 total pass. |
| 2026-03-09 | Code Review | Fixed 1H+3M issues: Changed seed ON CONFLICT from DO UPDATE to DO NOTHING (H1, preserves existing category), replaced raw SQL f-string with parameterized query in ConfigResolver (M1), added PATCH 404 test (M2), removed redundant @patch decorators from API tests (M3). 932 total pass. |

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

No debug issues encountered.

### Completion Notes List

- Created `AccountConfig` ORM model with UUID FK to accounts.id (ON DELETE CASCADE), UNIQUE(account_id, parameter_name), index on account_id
- Created SQL schema for `account_config` table with data_type CHECK constraint and updated_at trigger
- Created seed SQL for 5 per-account parameters with ON CONFLICT handling for idempotent execution
- Implemented `ConfigResolver` service with `get_effective_config()` (override > default), `get_all_effective_config()` (merged dict), `get_per_account_parameters()` (5 params in code)
- Implemented GET `/api/v1/accounts/{id}/config` endpoint returning effective config with source tracking (account_override vs system_default)
- Implemented PATCH `/api/v1/accounts/{id}/config` endpoint with: per-account parameter validation, data_type validation, min/max range validation, upsert logic
- Created Pydantic v2 schemas: AccountConfigUpdate, AccountConfigParameter, AccountConfigResponse, AccountConfigUpdateResponse
- Registered `account_config` route in `backend/main.py`
- Existing shared config endpoint `GET /api/v1/config` verified unchanged
- No existing files modified (except `backend/main.py` for route registration)
- 38 new tests covering: ORM model (11), ConfigResolver service (5), API endpoints (11), schemas (3), seed SQL (5), schema SQL (3)
- Full regression: 932 passed, 2 skipped, 0 failures

### File List

- `backend/models/account_config.py` (NEW) — AccountConfig ORM model
- `backend/services/config_resolver.py` (NEW) — ConfigResolver service with two-level resolution
- `backend/api/routes/account_config.py` (NEW) — GET and PATCH endpoints for per-account config
- `backend/schemas/account_config.py` (NEW) — Pydantic request/response schemas
- `database/schemas/account_config.sql` (NEW) — SQL schema for account_config table
- `database/seeds/account_config_defaults.sql` (NEW) — Seed SQL for per-account parameters
- `tests/test_account_config.py` (NEW) — 38 tests for all story components
- `backend/main.py` (MODIFIED) — Added account_config route registration
