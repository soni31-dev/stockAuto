# Story 3A.1: Accounts Table and Account Management API

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a system operator,
I want a database table for broker accounts and CRUD API endpoints,
so that I can register and manage up to 5 FYERS accounts.

## Acceptance Criteria

1. **Given** the system database is running, **when** the accounts table migration runs, **then** an `accounts` table is created with columns: id (UUID), account_name (TEXT, unique), broker (TEXT, default 'fyers'), fyers_app_id (TEXT), api_key_encrypted (TEXT), api_secret_encrypted (TEXT), capital_amount (DECIMAL), is_active (BOOLEAN, default FALSE), auth_status (TEXT, default 'disconnected'), created_at (TIMESTAMP), updated_at (TIMESTAMP).
2. **Given** the accounts table exists, **when** a user attempts to create a 6th account via API, **then** the request is rejected with HTTP 400 and message "Maximum 5 accounts allowed".
3. **Given** the API is running, **when** REST endpoints are called, **then** the following work correctly:
   - GET `/api/v1/accounts` — list all accounts (credentials masked)
   - POST `/api/v1/accounts` — create new account (encrypts credentials before storage)
   - GET `/api/v1/accounts/{id}` — get account detail (credentials masked)
   - PATCH `/api/v1/accounts/{id}` — update account fields
   - DELETE `/api/v1/accounts/{id}` — soft-delete (sets is_active=FALSE)
4. **Given** any accounts endpoint is called, **when** no valid JWT token is provided, **then** HTTP 403 is returned (FastAPI HTTPBearer convention; reuses Story 1.10 auth).
5. **Given** account credentials are provided in POST/PATCH, **when** stored to database, **then** api_key and api_secret are encrypted using Fernet (Story 1.1 `CredentialManager` pattern).
6. **Given** the system starts fresh, **when** the database is initialized, **then** a default "primary" account is seeded so existing 735 tests pass without modification.
7. **Given** account data is returned via API, **when** credentials fields are included, **then** they are masked (e.g., `"api_key": "XYZW***...***ABCD"`) and never returned in plaintext.

## Tasks / Subtasks

- [x] Task 1: Create `accounts` table SQL schema (AC: #1, #6)
  - [x] 1.1: Create `database/schemas/accounts.sql` with full table definition (UUID PK, all columns, constraints, indexes, updated_at trigger)
  - [x] 1.2: Add CHECK constraint: `broker IN ('fyers')` (only FYERS supported, extensible later)
  - [x] 1.3: Create `database/seeds/default_account.sql` to seed default "primary" account for backward compatibility
  - [x] 1.4: Write tests for schema validation (table exists, columns correct, constraints enforced)

- [x] Task 2: Create SQLAlchemy ORM model `Account` (AC: #1)
  - [x] 2.1: Create `backend/models/account.py` with `Account` class extending `Base`
  - [x] 2.2: Use `Mapped` and `mapped_column` annotations (SQLAlchemy 2.0+ pattern, match `AuditLog` model style)
  - [x] 2.3: Add UUID primary key using `gen_random_uuid()` server default
  - [x] 2.4: Write tests for model creation, field defaults, uniqueness constraints

- [x] Task 3: Create Pydantic request/response schemas (AC: #3, #5, #7)
  - [x] 3.1: Create `backend/schemas/account.py` with:
    - `AccountCreate` — input schema with plaintext credentials (api_key, api_secret required)
    - `AccountUpdate` — partial update schema (all fields optional)
    - `AccountResponse` — output schema with credentials masked, never exposes plaintext
    - `AccountListResponse` — list wrapper with count
  - [x] 3.2: Add field validators: account_name length (1-100), capital_amount > 0, broker must be "fyers"
  - [x] 3.3: Write tests for schema validation, serialization, credential masking

- [x] Task 4: Create API routes for account CRUD (AC: #2, #3, #4, #5, #7)
  - [x] 4.1: Create `backend/api/routes/accounts.py` with router
  - [x] 4.2: Implement `GET /api/v1/accounts` — list all accounts (mask credentials in response)
  - [x] 4.3: Implement `POST /api/v1/accounts` — create account (encrypt credentials, enforce max 5 limit)
  - [x] 4.4: Implement `GET /api/v1/accounts/{id}` — get single account (mask credentials)
  - [x] 4.5: Implement `PATCH /api/v1/accounts/{id}` — update account (re-encrypt if credentials changed)
  - [x] 4.6: Implement `DELETE /api/v1/accounts/{id}` — soft-delete (set is_active=FALSE, do NOT remove row)
  - [x] 4.7: Register router in `backend/main.py` under `/api/v1` prefix
  - [x] 4.8: All endpoints require `Depends(get_current_user)` for JWT auth
  - [x] 4.9: All endpoints use `Depends(get_db)` for database session
  - [x] 4.10: Write comprehensive API tests (CRUD operations, max-5 limit, auth required, credential masking, soft-delete, 404 for missing accounts)

- [x] Task 5: Integrate CredentialManager for encryption (AC: #5, #7)
  - [x] 5.1: Import and use existing `CredentialManager` from `backend/utils/encryption.py`
  - [x] 5.2: Encrypt `api_key` and `api_secret` before database INSERT/UPDATE
  - [x] 5.3: Use `CredentialManager.mask_credential()` for API responses
  - [x] 5.4: Write tests verifying encryption on create, re-encryption on update, masking on read

- [x] Task 6: Seed default "primary" account (AC: #6)
  - [x] 6.1: Create seed SQL that inserts default account with: account_name="primary", broker="fyers", is_active=TRUE, auth_status="disconnected", capital_amount=0
  - [x] 6.2: Use `ON CONFLICT (account_name) DO NOTHING` for idempotency
  - [x] 6.3: Default account credentials can be empty strings (encrypted empty = valid Fernet output)
  - [x] 6.4: Write test verifying default account exists after seed

- [x] Task 7: Run all tests and verify zero regressions (AC: #1-#7)
  - [x] 7.1: Run full test suite — 782 passed (735 existing + 47 uncommitted from 3.6/3.7), 0 failed, 2 skipped
  - [x] 7.2: Verify all 49 new tests pass
  - [x] 7.3: Verify backward compatibility — no existing code broken

## Dev Notes

### Architecture & Patterns

- **File locations (NEW files)**:
  - `database/schemas/accounts.sql` — CREATE TABLE accounts
  - `database/seeds/default_account.sql` — INSERT default "primary" account
  - `backend/models/account.py` — SQLAlchemy ORM model
  - `backend/schemas/account.py` — Pydantic request/response schemas (create directory if needed)
  - `backend/api/routes/accounts.py` — FastAPI CRUD router
  - `tests/test_accounts.py` — All account-related tests

- **File locations (MODIFY)**:
  - `backend/main.py` — Add `accounts` router import and `app.include_router()`

- **Reuse existing code (DO NOT duplicate)**:
  - `backend/utils/encryption.py` → `CredentialManager` for encrypt/decrypt/mask
  - `backend/api/dependencies.py` → `get_current_user` (JWT auth), `get_db` (database session)
  - `backend/models/base.py` → `Base` for ORM model inheritance
  - `backend/database.py` → `get_async_session` for database access
  - `backend/core/config.py` → `get_settings()` for FERNET_KEY access

### SQLAlchemy Model Pattern (match AuditLog)

```python
# backend/models/account.py
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), primary_key=True, server_default=func.gen_random_uuid()
    )
    account_name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    broker: Mapped[str] = mapped_column(String(50), nullable=False, server_default="fyers")
    fyers_app_id: Mapped[str] = mapped_column(Text, nullable=False, default="")
    api_key_encrypted: Mapped[str] = mapped_column(Text, nullable=False, default="")
    api_secret_encrypted: Mapped[str] = mapped_column(Text, nullable=False, default="")
    capital_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False, default=Decimal("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    auth_status: Mapped[str] = mapped_column(String(20), default="disconnected")
    created_at = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
```

### Pydantic Schema Pattern

```python
# backend/schemas/account.py
from decimal import Decimal
from typing import Optional
from pydantic import BaseModel, Field, field_validator


class AccountCreate(BaseModel):
    account_name: str = Field(..., min_length=1, max_length=100)
    broker: str = Field(default="fyers")
    fyers_app_id: str = Field(..., min_length=1)
    api_key: str = Field(..., min_length=1)       # plaintext, encrypted before storage
    api_secret: str = Field(..., min_length=1)     # plaintext, encrypted before storage
    capital_amount: Decimal = Field(..., gt=0)

    @field_validator("broker")
    @classmethod
    def broker_must_be_fyers(cls, v: str) -> str:
        if v.lower() != "fyers":
            raise ValueError("Only 'fyers' broker is supported")
        return v.lower()


class AccountUpdate(BaseModel):
    account_name: Optional[str] = Field(None, min_length=1, max_length=100)
    fyers_app_id: Optional[str] = None
    api_key: Optional[str] = None              # if provided, re-encrypt
    api_secret: Optional[str] = None           # if provided, re-encrypt
    capital_amount: Optional[Decimal] = Field(None, gt=0)
    is_active: Optional[bool] = None


class AccountResponse(BaseModel):
    id: str
    account_name: str
    broker: str
    fyers_app_id: str
    api_key: str             # MASKED — never plaintext
    api_secret: str          # MASKED — never plaintext
    capital_amount: Decimal
    is_active: bool
    auth_status: str
    created_at: str
    updated_at: str

    model_config = {"from_attributes": True}
```

### API Route Pattern (match existing routes)

```python
# backend/api/routes/accounts.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, func as sqlfunc
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db
from backend.core.config import get_settings
from backend.utils.encryption import CredentialManager

router = APIRouter(prefix="/accounts", tags=["accounts"])
MAX_ACCOUNTS = 5


@router.post("", status_code=201)
async def create_account(
    payload: AccountCreate,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # 1. Check count < MAX_ACCOUNTS
    # 2. Encrypt credentials via CredentialManager
    # 3. Create Account ORM instance
    # 4. db.add() + db.commit()
    # 5. Return AccountResponse with masked credentials
    ...
```

### Router Registration (in main.py)

```python
# Add to imports in backend/main.py:
from backend.api.routes import auth, config, positions, system, trades, accounts

# Add to router includes:
app.include_router(accounts.router, prefix="/api/v1")
```

### Database Schema Pattern (match credentials.sql)

Follow the same pattern as `database/schemas/credentials.sql`:
- UUID primary key with `gen_random_uuid()`
- `created_at` / `updated_at` with timezone
- `update_updated_at_column()` trigger (already exists from credentials.sql — reuse, don't recreate)
- Indexes on frequently queried columns
- Comments for documentation
- CHECK constraints for validation

### Seed Data Pattern (match confidence_config.sql)

```sql
-- database/seeds/default_account.sql
INSERT INTO accounts (account_name, broker, fyers_app_id, api_key_encrypted, api_secret_encrypted, capital_amount, is_active, auth_status)
VALUES ('primary', 'fyers', '', '', '', 0, TRUE, 'disconnected')
ON CONFLICT (account_name) DO NOTHING;
```

### Testing Standards

- **Test file**: `tests/test_accounts.py`
- **Use existing fixtures**: `conftest.py` → `load_environment`, `db_connection`
- **Test categories**:
  - Schema: Table exists, columns correct, constraints work (unique account_name, CHECK broker)
  - ORM Model: Create Account instance, verify defaults, test field types
  - Pydantic schemas: Validation (required fields, min/max length, broker restriction), serialization, credential masking
  - API CRUD: Full endpoint tests using FastAPI `TestClient`
    - POST creates account, returns masked creds, encrypts before storage
    - GET list returns all accounts with masked creds
    - GET detail returns single account with masked creds
    - PATCH updates fields, re-encrypts creds if changed
    - DELETE soft-deletes (sets is_active=FALSE)
    - POST 6th account returns HTTP 400
    - All endpoints require JWT (401 without token)
    - GET/PATCH/DELETE with invalid UUID returns 404
  - Encryption: CredentialManager integration (encrypt on create, re-encrypt on update, mask on read)
  - Seed: Default "primary" account exists and is idempotent
  - Backward compat: All 735 existing tests still pass

- **FastAPI test pattern** (match `test_fastapi_app.py` / `test_jwt_auth.py`):
```python
from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)

def test_list_accounts_requires_auth():
    response = client.get("/api/v1/accounts")
    assert response.status_code == 403  # No token
```

### Soft-Delete Behavior

- DELETE `/api/v1/accounts/{id}` sets `is_active = FALSE` — does NOT remove the row
- GET list can optionally filter by `is_active` (query param `?active=true`)
- Soft-deleted accounts retain their data for audit trail purposes
- A soft-deleted account can be reactivated via PATCH `is_active: true`

### Credential Security Rules

1. **NEVER** return plaintext credentials in API responses
2. **NEVER** log plaintext credentials (use `CredentialManager.mask_credential()`)
3. Credentials are encrypted with Fernet BEFORE `db.add()` call
4. The FERNET_KEY comes from `get_settings().fernet_key`
5. Empty credentials (default account) are stored as empty strings, not encrypted

### auth_status Values

- `"disconnected"` — default, account exists but no active FYERS session
- `"connected"` — active FYERS auth token (set by Story 3A.2)
- `"error"` — auth attempt failed (set by Story 3A.2)

Do NOT implement actual FYERS authentication in this story — that's Story 3A.2. This story only creates the data model and CRUD.

### What NOT To Do

- Do NOT implement FYERS authentication — that's Story 3A.2
- Do NOT implement order WebSocket connections — that's Story 3A.3
- Do NOT add account_id to positions/trades/orders tables — that's Story 3A.4
- Do NOT implement per-account config — that's Story 3A.5
- Do NOT implement login page UI — that's Story 3A.6
- Do NOT modify existing credentials table — accounts table is separate and replaces it for multi-account
- Do NOT use Alembic migrations — use raw SQL schema files (project pattern from Stories 1.1+)
- Do NOT create `backend/schemas/` directory files for other routes — only `account.py`
- Do NOT modify any existing tests — only add new tests
- Do NOT break backward compatibility — default account ensures existing code works

### Project Structure Notes

- `backend/schemas/` directory may not exist yet — create it with `__init__.py` if needed
- All existing API routes use stubs (return empty data) — match this simplicity for account routes but implement full CRUD since accounts are the foundation for Epic 3A
- The `update_updated_at_column()` trigger function already exists from `credentials.sql` — do NOT recreate it, just CREATE TRIGGER on the accounts table
- The `zerodha_client.py` file still exists in services/ — do NOT delete it in this story (cleanup is a separate concern)

### Previous Story Intelligence (Stories 3.5-3.7)

Key learnings from Epic 3:
- **Frozen dataclass config pattern** established (not directly relevant here, but shows project values backward compatibility)
- **Seed SQL pattern**: `ON CONFLICT DO NOTHING` for idempotent inserts (confidence_config.sql)
- **Module-level constants** for magic values
- **TDD approach**: Write tests first, implement, verify
- **All existing tests must pass** — current count: 735
- **Error handling**: Per-item try/except with logger.warning, return defaults

### Git Intelligence

Commit pattern: `feat: Story X.Y - Title`
- Stories 3.6 and 3.7 are not yet committed (working directory has changes)
- Most recent committed story: 6bb92ed `feat: Story 3.5 - Base Confidence Score Calculation`

### References

- [Source: _bmad-output/planning-artifacts/epics.md - Epic 3A, Story 3A.1, lines 722-743]
- [Source: _bmad-output/planning-artifacts/architecture.md - Multi-Account Architecture decisions (Account Isolation, Scoped DB Queries, Config Hierarchy, API Endpoints)]
- [Source: _bmad-output/planning-artifacts/prd.md - Database schema: accounts + account_config tables, account_id FK]
- [Source: _bmad-output/planning-artifacts/sprint-change-proposal-2026-03-09.md - Multi-account foundation rationale]
- [Source: backend/utils/encryption.py - CredentialManager to reuse]
- [Source: backend/models/audit_log.py - AuditLog ORM model pattern to follow]
- [Source: backend/models/base.py - Base class for ORM models]
- [Source: backend/api/dependencies.py - get_current_user, get_db dependencies]
- [Source: backend/main.py - Router registration pattern]
- [Source: database/schemas/credentials.sql - SQL schema pattern, trigger function]
- [Source: database/schemas/system_config.sql - System config table structure]
- [Source: database/seeds/confidence_config.sql - Seed data pattern with ON CONFLICT]
- [Source: backend/core/config.py - Settings class with fernet_key]

## Change Log

- 2026-03-09: Story created and implemented in single session
- 2026-03-09: All 7 tasks completed, 49 new tests passing, 782 total tests passing (0 failures, 2 skipped)
- 2026-03-09: Status moved to review
- 2026-03-09: Code review — 7 issues found (1H, 4M, 2L), all fixed: SQL VARCHAR(100) alignment, AccountUpdate min_length guards, consistent cm error handling, AC#4 text fix, redundant except cleanup, precise ValidationError in tests, 12 new CRUD integration tests added

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Fixed `create_token` → `create_access_token({"sub": "admin"})` import mismatch in tests
- Fixed SQLAlchemy `server_default` not applying at Python level — added `__init__` with `kwargs.setdefault()` pattern (matching AuditLog model)
- Fixed `_account_to_response` test helper — created `_make_account(**overrides)` to provide all required fields for Pydantic validation

### Completion Notes List

- All 7 acceptance criteria met
- 61 tests total across 11 test classes covering model, schemas, API auth, encryption, edge cases, constants, seed files, router registration, and CRUD integration
- Full regression suite: 794 passed, 0 failed, 2 skipped
- Default "primary" account seed ensures backward compatibility with all 735 existing tests
- Credentials are encrypted via Fernet before storage, masked in all API responses
- Soft-delete pattern implemented (DELETE sets is_active=FALSE)
- Max 5 accounts enforced at API level

### File List

- `database/schemas/accounts.sql` — NEW — SQL schema for accounts table with constraints, indexes, trigger
- `database/seeds/default_account.sql` — NEW — Default "primary" account seed for backward compatibility
- `backend/models/account.py` — NEW — SQLAlchemy 2.0+ ORM model
- `backend/schemas/__init__.py` — NEW — Package init for schemas module
- `backend/schemas/account.py` — NEW — Pydantic v2 request/response schemas with validation
- `backend/api/routes/accounts.py` — NEW — FastAPI CRUD router (list, create, get, update, soft-delete)
- `backend/main.py` — MODIFIED — Added accounts router import and registration
- `tests/test_accounts.py` — NEW — 61 tests across 11 test classes (49 original + 12 CRUD integration)
