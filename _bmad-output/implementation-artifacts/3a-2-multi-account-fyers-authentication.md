# Story 3A.2: Multi-Account FYERS Authentication

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a trader,
I want each FYERS account to authenticate independently on startup,
so that all accounts can trade simultaneously.

## Acceptance Criteria

1. **Given** 1-5 accounts exist in the accounts table with stored credentials, **when** the system starts at 9:10 AM IST, **then** authentication runs for each active account independently.
2. **Given** authentication runs for multiple accounts, **when** each completes, **then** each account obtains its own FYERS access token stored in-memory keyed by account_id.
3. **Given** multiple accounts authenticate simultaneously, **when** one account's auth fails, **then** it does NOT block other accounts from authenticating — error isolation is guaranteed.
4. **Given** an account authenticates, **when** the result is known, **then** `auth_status` in the accounts table is updated to `'connected'` (success) or `'error'` (failure) per account.
5. **Given** an account's authentication fails, **when** the first attempt fails, **then** the system retries 3 times with exponential backoff (2s, 4s, 8s) before marking as `'error'`.
6. **Given** an account's authentication fails after all retries, **when** the error is recorded, **then** a Telegram alert is sent: `"Auth failed for [account_name]: [error_message]"`.
7. **Given** some accounts authenticate and others fail, **when** the startup sequence completes, **then** the system proceeds with whichever accounts successfully authenticated.
8. **Given** the existing single-account FYERS auth code (Story 1.2), **when** multi-account support is added, **then** the existing `FyersAuthManager` is refactored and reused — NOT duplicated.
9. **Given** an account has a stored refresh token, **when** the system starts, **then** automated authentication uses the refresh token without requiring browser OAuth.
10. **Given** an account has no refresh token (first-time setup), **when** auth is triggered, **then** the system generates an OAuth URL for the user and waits for the callback with an auth code.

## Tasks / Subtasks

- [x] Task 1: Add `refresh_token_encrypted` column to accounts (AC: #9, #10)
  - [x] 1.1: Add `refresh_token_encrypted TEXT NOT NULL DEFAULT ''` to `database/schemas/accounts.sql`
  - [x] 1.2: Add corresponding column to `backend/models/account.py` Account ORM model (with `__init__` default)
  - [x] 1.3: Add `refresh_token` field to `AccountUpdate` Pydantic schema (optional, encrypted before storage)
  - [x] 1.4: Write tests for new column defaults and schema validation

- [x] Task 2: Add `from_account()` factory method to FyersAuthManager (AC: #8)
  - [x] 2.1: Add `from_account(account: Account, cm: CredentialManager)` classmethod to `backend/services/fyers_client.py`
  - [x] 2.2: Maps: `account.fyers_app_id` → `app_id`, decrypt `account.api_secret_encrypted` → `secret_key`
  - [x] 2.3: If `account.refresh_token_encrypted` is non-empty, decrypt and call `set_refresh_token()`
  - [x] 2.4: Write tests for `from_account()` with various account states (with/without refresh token, empty credentials)

- [x] Task 3: Create `AccountAuthManager` service (AC: #1, #2, #3, #7)
  - [x] 3.1: Create `backend/services/account_auth_manager.py`
  - [x] 3.2: Implement `AccountAuthManager` class with `_auth_managers: dict[str, FyersAuthManager]` and `_access_tokens: dict[str, str]` (both keyed by account_id)
  - [x] 3.3: Implement `authenticate_account(account_id, db)` — loads account, creates FyersAuthManager via `from_account()`, runs auth, updates `auth_status`, stores access_token
  - [x] 3.4: Implement `authenticate_all_active(db)` — loads all active accounts, runs `asyncio.gather(*tasks, return_exceptions=True)` for parallel auth, returns per-account results
  - [x] 3.5: Implement `get_access_token(account_id) -> Optional[str]` and `is_authenticated(account_id) -> bool`
  - [x] 3.6: Implement `disconnect_account(account_id, db)` — clears token, updates auth_status to `'disconnected'`
  - [x] 3.7: On successful auth, store refresh_token back to DB (encrypted) for future automated auth
  - [x] 3.8: Write tests for all methods with mocked DB and FyersAuthManager

- [x] Task 4: Create per-account auth API endpoints (AC: #4, #9, #10)
  - [x] 4.1: Create `backend/api/routes/account_auth.py` with router prefix `/accounts/{account_id}/auth`
  - [x] 4.2: Implement `POST /api/v1/accounts/{account_id}/auth/connect` — triggers auth for single account (uses refresh_token if available, otherwise returns auth_url for OAuth)
  - [x] 4.3: Implement `POST /api/v1/accounts/{account_id}/auth/callback` — receives `auth_code` from OAuth redirect, completes auth, stores refresh_token
  - [x] 4.4: Implement `POST /api/v1/accounts/{account_id}/auth/disconnect` — revokes token, clears refresh_token, sets auth_status='disconnected'
  - [x] 4.5: Implement `GET /api/v1/accounts/{account_id}/auth/status` — returns current auth_status and token validity
  - [x] 4.6: Implement `POST /api/v1/auth/connect-all` — triggers `authenticate_all_active()` for startup/bulk auth
  - [x] 4.7: Register router in `backend/main.py`
  - [x] 4.8: All endpoints require `Depends(get_current_user)` for JWT auth
  - [x] 4.9: Write tests for all endpoints (auth required, success/failure flows, 404 for missing accounts)

- [x] Task 5: Implement retry with exponential backoff (AC: #5)
  - [x] 5.1: Verify existing `@retry` decorator on `FyersAuthManager._authenticate_with_refresh_token()` has 3 attempts with exponential backoff — CONFIRMED
  - [x] 5.2: N/A — decorator already exists with correct config
  - [x] 5.3: After exhausting retries, `AuthenticationError` reraises → `AccountAuthManager` sets `auth_status='error'` and logs
  - [x] 5.4: Write tests for retry behavior (decorator config verification)

- [x] Task 6: Integrate Telegram alerts for auth failures (AC: #6)
  - [x] 6.1: Import existing notification service from `backend/services/notification.py`
  - [x] 6.2: On final auth failure (after retries exhausted), send Telegram alert: `"Auth failed for {account.account_name}: {error_message}"`
  - [x] 6.3: Write tests verifying Telegram alert is triggered on auth failure (mock notification manager)

- [x] Task 7: Write comprehensive tests (AC: #1-#10)
  - [x] 7.1: `tests/test_account_auth.py` — Unit tests for AccountAuthManager (authenticate_account, authenticate_all_active, get_access_token, disconnect)
  - [x] 7.2: Test error isolation — one account failing doesn't affect others in authenticate_all_active
  - [x] 7.3: Test parallel execution — verify asyncio.gather pattern works correctly
  - [x] 7.4: Test refresh token flow — stored refresh token enables automated auth
  - [x] 7.5: Test first-time OAuth flow — no refresh token returns auth_url
  - [x] 7.6: Test auth_status database updates — connected, error, disconnected transitions
  - [x] 7.7: API endpoint tests with mocked dependencies (follow TestAccountCRUDOperations pattern from 3A.1)

- [x] Task 8: Run all tests and verify zero regressions (AC: #1-#10)
  - [x] 8.1: Run full test suite — 838 passed, 2 skipped (up from 794)
  - [x] 8.2: All 44 new tests pass
  - [x] 8.3: Backward compatibility verified — all existing FYERS auth tests unchanged

## Dev Notes

### Architecture & Patterns

- **File locations (NEW files)**:
  - `backend/services/account_auth_manager.py` — Multi-account auth orchestrator
  - `backend/api/routes/account_auth.py` — Per-account auth API endpoints
  - `tests/test_account_auth.py` — Comprehensive auth tests

- **File locations (MODIFY)**:
  - `backend/services/fyers_client.py` — Add `from_account()` factory method
  - `backend/models/account.py` — Add `refresh_token_encrypted` column
  - `backend/schemas/account.py` — Add `refresh_token` to AccountUpdate
  - `database/schemas/accounts.sql` — Add `refresh_token_encrypted` column
  - `backend/main.py` — Register account_auth router

- **Reuse existing code (DO NOT duplicate)**:
  - `backend/services/fyers_client.py` → `FyersAuthManager` — the auth engine (refactor, don't rewrite)
  - `backend/services/broker_api.py` → `BrokerAPI`, `AuthResult`, `AuthenticationError`, `BrowserAuthRequired`
  - `backend/utils/encryption.py` → `CredentialManager` for encrypt/decrypt/mask
  - `backend/api/dependencies.py` → `get_current_user` (JWT auth), `get_db` (database session)
  - `backend/models/account.py` → `Account` ORM model
  - `backend/api/routes/accounts.py` → `_get_credential_manager()` pattern
  - `backend/services/notification_manager.py` → Telegram alert sending

### Credential Mapping (FYERS API ↔ Accounts Table)

```
FYERS API Parameter    | Account Table Column        | Encrypted? | FyersAuthManager Param
-----------------------|-----------------------------|------------|---------------------
client_id / app_id     | fyers_app_id                | NO         | app_id
secret_key             | api_secret_encrypted        | YES        | secret_key
(additional API key)   | api_key_encrypted           | YES        | (not used by auth)
refresh_token          | refresh_token_encrypted (NEW)| YES        | _refresh_token
redirect_url           | (from get_settings())       | N/A        | redirect_url
```

**CRITICAL**: `fyers_app_id` is stored as PLAIN TEXT. Only `api_key_encrypted`, `api_secret_encrypted`, and `refresh_token_encrypted` are Fernet-encrypted. When creating `FyersAuthManager.from_account()`, use `account.fyers_app_id` directly — do NOT try to decrypt it.

### FyersAuthManager Existing Pattern (DO NOT BREAK)

```python
# backend/services/fyers_client.py — KEY methods to understand:

class FyersAuthManager(BrokerAPI):
    def __init__(self, app_id: str, secret_key: str, redirect_url: str,
                 credential_manager: Optional[CredentialManager] = None):
        self._app_id = app_id
        self._secret_key = secret_key
        self._access_token: Optional[str] = None
        self._refresh_token: Optional[str] = None
        self._fyers_model = None

    @classmethod
    def from_encrypted_credentials(cls, encrypted_app_id, encrypted_secret_key,
                                     credential_manager, redirect_url):
        # Decrypts both, creates instance

    async def authenticate(self) -> AuthResult:
        # If no refresh_token → raises BrowserAuthRequired(auth_url)
        # If refresh_token → calls _authenticate_with_refresh_token()
        # Returns AuthResult(success=True, access_token=..., broker=BrokerName.FYERS)
        # Has @retry decorator: 3 attempts, exponential backoff (2s, 4s, 8s)

    async def authenticate_with_auth_code(self, auth_code: str) -> AuthResult:
        # Receives auth_code from OAuth redirect
        # Calls session.generate_token() → access_token + refresh_token
        # Stores refresh_token internally

    def generate_auth_url(self) -> str:
        # Returns OAuth URL for user's browser

    def is_authenticated(self) -> bool:
        # True if access_token exists AND age < 50400s (14 hours)

    def get_access_token(self) -> Optional[str]:
        # Returns token if valid, None otherwise

    def set_refresh_token(self, refresh_token: str) -> None:
        # Stores refresh token for automated auth
```

### AccountAuthManager Design Pattern

```python
# backend/services/account_auth_manager.py

class AccountAuthManager:
    """Manages FYERS authentication across multiple accounts."""

    def __init__(self):
        self._managers: dict[str, FyersAuthManager] = {}    # account_id → manager
        self._access_tokens: dict[str, str] = {}             # account_id → token

    async def authenticate_account(
        self, account_id: str, db: AsyncSession
    ) -> AuthResult:
        """Authenticate a single account. Updates DB auth_status."""
        # 1. Load account from DB (SELECT WHERE id = account_id AND is_active = TRUE)
        # 2. Create cm = CredentialManager(get_settings().fernet_key)
        # 3. Create manager = FyersAuthManager.from_account(account, cm)
        # 4. try: result = await manager.authenticate()
        #    - On success: account.auth_status = 'connected', store token
        #    - On BrowserAuthRequired: return result with auth_url (first-time setup)
        #    - On AuthenticationError: account.auth_status = 'error', send Telegram alert
        # 5. If success and manager has refresh_token, store encrypted in DB
        # 6. await db.commit()

    async def authenticate_all_active(
        self, db: AsyncSession
    ) -> dict[str, AuthResult]:
        """Authenticate all active accounts in parallel."""
        # 1. Load all accounts WHERE is_active = TRUE
        # 2. tasks = [self._safe_authenticate(a, db) for a in accounts]
        # 3. results = await asyncio.gather(*tasks)  # return_exceptions=True NOT needed
        #    because _safe_authenticate wraps each with try/except
        # 4. Return dict of account_id → AuthResult

    async def _safe_authenticate(
        self, account: Account, db: AsyncSession
    ) -> tuple[str, AuthResult]:
        """Wrapper that catches all exceptions per-account (error isolation)."""
        try:
            result = await self.authenticate_account(str(account.id), db)
            return (str(account.id), result)
        except Exception as e:
            logger.error("Auth failed for %s: %s", account.account_name, e)
            return (str(account.id), AuthResult(success=False, error_message=str(e)))

    def get_access_token(self, account_id: str) -> Optional[str]:
        """Get access token for account. Returns None if not authenticated."""
        manager = self._managers.get(account_id)
        if manager and manager.is_authenticated():
            return manager.get_access_token()
        return None

    def is_authenticated(self, account_id: str) -> bool:
        manager = self._managers.get(account_id)
        return manager.is_authenticated() if manager else False

    async def disconnect_account(self, account_id: str, db: AsyncSession) -> None:
        """Disconnect account: clear tokens, update DB status."""
        self._managers.pop(account_id, None)
        self._access_tokens.pop(account_id, None)
        # Load account, set auth_status='disconnected', clear refresh_token
        # await db.commit()
```

### API Endpoint Pattern

```python
# backend/api/routes/account_auth.py

router = APIRouter(tags=["account-auth"])

@router.post("/accounts/{account_id}/auth/connect")
async def connect_account(
    account_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Initiate auth for an account. Returns auth_url if first-time, else auto-authenticates."""
    # If account has refresh_token → auto-auth → return {status: 'connected'}
    # If no refresh_token → return {status: 'requires_auth', auth_url: '...'}

@router.post("/accounts/{account_id}/auth/callback")
async def auth_callback(
    account_id: str,
    payload: AuthCallbackPayload,  # {auth_code: str}
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Complete OAuth flow with auth code from browser redirect."""
    # authenticate_with_auth_code(payload.auth_code)
    # Store refresh_token encrypted in DB
    # Return {status: 'connected', account_name: '...'}

@router.post("/accounts/{account_id}/auth/disconnect")
async def disconnect_account(
    account_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Disconnect account and clear stored tokens."""

@router.get("/accounts/{account_id}/auth/status")
async def auth_status(
    account_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get current auth status for an account."""
    # Return {account_id, auth_status, is_token_valid, token_age_seconds}

@router.post("/auth/connect-all")
async def connect_all_accounts(
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Authenticate all active accounts in parallel (startup flow)."""
    # Returns {results: [{account_id, status, error_message?}, ...]}
```

### Database Schema Change

```sql
-- Add to database/schemas/accounts.sql
-- After api_secret_encrypted column:
    refresh_token_encrypted TEXT NOT NULL DEFAULT '',

-- Comment:
COMMENT ON COLUMN accounts.refresh_token_encrypted IS 'Fernet-encrypted FYERS refresh token for automated auth';
```

### ORM Model Update

```python
# Add to backend/models/account.py Account class:
    refresh_token_encrypted: Mapped[str] = mapped_column(Text, nullable=False, default="")

# Add to __init__:
    kwargs.setdefault("refresh_token_encrypted", "")
```

### Pydantic Schema Update

```python
# In AccountUpdate, add (DO NOT add to AccountCreate — refresh token comes from auth flow):
    refresh_token: Optional[str] = Field(None, min_length=1)

# In AccountResponse, add:
    has_refresh_token: bool  # True if refresh_token_encrypted is non-empty (NEVER expose token)
```

### Testing Standards

- **Test file**: `tests/test_account_auth.py`
- **Use existing patterns** from `tests/test_accounts.py` (Story 3A.1):
  - `setup_method()` / `teardown_method()` for dependency overrides
  - `AsyncMock` for DB session, `MagicMock` for query results
  - `patch()` for `_get_credential_manager` and FyersAuthManager
  - `TestClient(app)` for API endpoint tests
- **Test categories**:
  - AccountAuthManager: authenticate_account, authenticate_all_active, error isolation, token storage
  - API endpoints: all 5 endpoints with auth required, success/failure flows, 404 for missing accounts
  - FyersAuthManager.from_account: with/without refresh token, credential decryption
  - Retry/backoff: mock authenticate to fail N times
  - Telegram alerts: verify notification sent on final failure (mock notification service)
  - Database: auth_status transitions, refresh_token storage

### Singleton Pattern for AccountAuthManager

The `AccountAuthManager` should be a singleton (one instance managing all accounts). Use a module-level instance or FastAPI dependency injection:

```python
# Option: Module-level singleton
_account_auth_manager: Optional[AccountAuthManager] = None

def get_account_auth_manager() -> AccountAuthManager:
    global _account_auth_manager
    if _account_auth_manager is None:
        _account_auth_manager = AccountAuthManager()
    return _account_auth_manager
```

This allows route handlers to call `get_account_auth_manager()` and the startup flow to use the same instance.

### Error Isolation Pattern

```python
# In authenticate_all_active, NEVER let one account's error propagate:
async def _safe_authenticate(self, account, db):
    try:
        result = await self.authenticate_account(str(account.id), db)
        return (str(account.id), result)
    except Exception as e:
        # Log but DO NOT re-raise — other accounts must continue
        logger.error("Auth error for account %s: %s", account.account_name, e)
        # Update status in DB
        account.auth_status = "error"
        await db.commit()
        return (str(account.id), AuthResult(success=False, error_message=str(e)))
```

### auth_status State Transitions

```
disconnected ──(connect)──→ connected
disconnected ──(connect)──→ error (after retries exhausted)
connected    ──(disconnect)─→ disconnected
connected    ──(token expired)→ disconnected (on next check)
error        ──(retry/connect)→ connected
error        ──(disconnect)──→ disconnected
```

### What NOT To Do

- Do NOT duplicate `FyersAuthManager` — add `from_account()` factory, reuse everything else
- Do NOT modify market data or depth WebSockets — those remain shared (Story 3A.3 handles order WebSocket)
- Do NOT add `account_id` to positions/trades/orders tables — that's Story 3A.4
- Do NOT implement per-account config — that's Story 3A.5
- Do NOT implement the Login or Accounts UI — that's Story 3A.6
- Do NOT break existing `FyersAuthManager` tests — `from_encrypted_credentials()` must still work
- Do NOT store access tokens in the database — keep them in-memory only (security + performance)
- Do NOT log plaintext credentials or tokens — always use `CredentialManager.mask_credential()`
- Do NOT use global FYERS config from `Settings` for multi-account — each account has its own credentials in the DB

### Previous Story Intelligence (Story 3A.1)

Key learnings from Story 3A.1 implementation:

- **SQLAlchemy `server_default` vs Python defaults**: Use `__init__` with `kwargs.setdefault()` for Python-level defaults (not just `server_default` which only applies at DB level)
- **`except (ValueError, Exception)` redundancy**: Use just `except Exception` — ValueError is already a subclass
- **AccountUpdate schema validation**: Always add `min_length=1` to optional string fields that shouldn't accept empty strings
- **Test patterns**: Use `setup_method()` with dependency overrides + `teardown_method()` with `app.dependency_overrides.clear()`
- **Credential masking in responses**: Use `_account_to_response()` pattern — decrypt then mask, never return plaintext
- **Auth token import**: Use `create_access_token({"sub": "admin"})` from `backend.api.auth`, NOT `create_token`
- **HTTP 403 not 401**: FastAPI's `HTTPBearer()` returns 403 when no token present, 401 for invalid/expired tokens

### Git Intelligence

- Commit pattern: `feat: Story X.Y - Title`
- Recent: Stories 3.1-3.5 committed, 3.6-3.7 + 3A.1 uncommitted
- Most recent commit: `6bb92ed feat: Story 3.5 - Base Confidence Score Calculation`
- Current test count: 794 passed, 2 skipped

### Project Structure Notes

- Auth routes: `backend/api/routes/auth.py` (JWT login/token endpoints)
- Account routes: `backend/api/routes/accounts.py` (CRUD endpoints)
- New auth routes: `backend/api/routes/account_auth.py` (per-account auth endpoints)
- Services: `backend/services/` (FyersAuthManager, notification, WebSocket managers)
- The `backend/core/broker/` directory referenced in epics does NOT exist — use `backend/services/fyers_client.py`

### References

- [Source: _bmad-output/planning-artifacts/epics.md - Epic 3A, Story 3A.2]
- [Source: _bmad-output/planning-artifacts/architecture.md - Multi-Account Architecture, Account Isolation Model, API Endpoints]
- [Source: _bmad-output/planning-artifacts/ux-design-specification.md - Login Screen, Accounts Screen, Account Status Dots]
- [Source: backend/services/fyers_client.py - FyersAuthManager class, authenticate(), from_encrypted_credentials()]
- [Source: backend/services/broker_api.py - BrokerAPI abstract, AuthResult, AuthenticationError, BrowserAuthRequired]
- [Source: backend/utils/encryption.py - CredentialManager encrypt/decrypt/mask]
- [Source: backend/models/account.py - Account ORM model with auth_status field]
- [Source: backend/api/routes/accounts.py - Account CRUD pattern, _get_credential_manager()]
- [Source: backend/api/dependencies.py - get_current_user, get_db]
- [Source: backend/core/config.py - Settings with fyers_redirect_url, fernet_key]
- [Source: backend/main.py - Router registration pattern]
- [Source: tests/test_accounts.py - TestAccountCRUDOperations mock pattern]
- [Source: tests/test_fyers_auth.py - FyersAuthManager test patterns]

## Change Log

- 2026-03-09: Implementation complete — all 8 tasks, 35 subtasks done. 838 tests pass (44 new).
- 2026-03-09: Code review — 4M, 3L issues found. 4M fixed: redundant except, duplicate DB queries, fragile string parsing, dead _access_tokens dict. 1L fixed: weak test assertion. Added auth_url field to AuthResult. Story marked done.

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — zero issues encountered.

### Completion Notes List

- Task 1: Added `refresh_token_encrypted` column to SQL schema, ORM model, and Pydantic schemas. Added `has_refresh_token` to `AccountResponse`.
- Task 2: Added `from_account()` classmethod to `FyersAuthManager` — maps plain text `fyers_app_id` and decrypts `api_secret_encrypted` and `refresh_token_encrypted`.
- Task 3: Created `AccountAuthManager` service with `authenticate_account()`, `authenticate_all_active()` (parallel via `asyncio.gather`), `_safe_authenticate()` (error isolation), `get_access_token()`, `is_authenticated()`, `disconnect_account()`, `authenticate_with_auth_code()`. Singleton via `get_account_auth_manager()`.
- Task 4: Created 5 API endpoints: connect, callback, disconnect, status, connect-all. All require JWT auth. Registered router in `main.py`.
- Task 5: Verified existing `@retry` decorator on `_authenticate_with_refresh_token()` — 3 attempts, exponential backoff, only on `AuthenticationError`.
- Task 6: Integrated Telegram alert on auth failure via `_send_auth_failure_alert()`. Gracefully handles missing Telegram config.
- Task 7: 44 new tests covering all ACs — AccountAuthManager, API endpoints, from_account, retry, Telegram alerts, error isolation, singleton.
- Task 8: Full suite: 838 passed, 2 skipped, 0 failures. Zero regressions.

### File List

- `database/schemas/accounts.sql` — Added `refresh_token_encrypted` column + comment (MODIFIED)
- `backend/models/account.py` — Added `refresh_token_encrypted` mapped column + `__init__` default (MODIFIED)
- `backend/schemas/account.py` — Added `refresh_token` to `AccountUpdate`, `has_refresh_token` to `AccountResponse` (MODIFIED)
- `backend/api/routes/accounts.py` — Added `has_refresh_token` to response, `refresh_token` handling in update (MODIFIED)
- `backend/services/fyers_client.py` — Added `from_account()` classmethod (MODIFIED)
- `backend/services/account_auth_manager.py` — NEW: `AccountAuthManager`, `get_account_auth_manager()` singleton (NEW, 210 lines)
- `backend/api/routes/account_auth.py` — NEW: 5 per-account auth API endpoints (NEW, 130 lines)
- `backend/main.py` — Registered `account_auth` router (MODIFIED)
- `tests/test_accounts.py` — Added refresh_token tests, updated mocks (MODIFIED, 67 tests)
- `tests/test_fyers_auth.py` — Added `TestFyersFromAccount` class (MODIFIED, 46 tests)
- `tests/test_account_auth.py` — NEW: Comprehensive auth tests (NEW, 34 tests)
