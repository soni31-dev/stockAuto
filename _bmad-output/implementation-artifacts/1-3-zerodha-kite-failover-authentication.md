# Story 1.3: Zerodha Kite Failover Authentication

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a trader,
I want Zerodha Kite as a backup broker,
so that trading continues if FYERS is unavailable.

## Acceptance Criteria

1. **Given** both FYERS and Zerodha credentials are configured
   **When** FYERS authentication fails after 3 retries
   **Then** the system automatically attempts Zerodha authentication
   **And** all broker API calls use the active broker connection

2. **Given** a failover event occurs
   **When** the system switches from FYERS to Zerodha
   **Then** the failover event is logged to the audit trail
   **And** a Telegram-ready alert payload is generated (actual sending deferred to Story 1.8)

3. **Given** the system is running with an active broker connection
   **When** the Dashboard queries which broker is active (Story 1.9)
   **Then** the BrokerManager exposes the active broker name via a public method

## Tasks / Subtasks

- [x] Create ZerodhaAuthManager class (AC: #1)
  - [x] Create `backend/services/zerodha_client.py` with ZerodhaAuthManager extending BrokerAPI
  - [x] Implement `authenticate()` using kiteconnect SDK login flow
  - [x] Implement `get_access_token()`, `is_authenticated()`, `validate_token()`
  - [x] Implement `from_encrypted_credentials()` factory method (same pattern as FyersAuthManager)
  - [x] Implement `set_request_token()` for storing browser OAuth callback token (used by `authenticate()`)
  - [x] Add retry logic with tenacity (3 attempts, exponential backoff 2s/4s/8s)
  - [x] Separate non-retryable errors (ImportError, BrowserAuthRequired) from transient errors

- [x] Create BrokerManager orchestration class (AC: #1, #2, #3)
  - [x] Create `backend/services/broker_manager.py` with BrokerManager class
  - [x] Implement `authenticate()` that tries FYERS first, then Zerodha on failure
  - [x] Track `active_broker: BrokerName` and expose via `get_active_broker()` method
  - [x] Implement `get_access_token()` delegating to active broker
  - [x] Implement `is_authenticated()` delegating to active broker
  - [x] Log failover events with structured logging (broker switch details)
  - [x] Generate alert payloads for failover events (dict format for Story 1.8 Telegram integration)

- [x] Update Settings for Zerodha redirect URL (AC: #1)
  - [x] Add `zerodha_redirect_url` field to Settings class in `backend/core/config.py`
  - [x] Add `ZERODHA_REDIRECT_URL` to `config/.env.template`

- [x] Add kiteconnect to requirements.txt (AC: #1)
  - [x] Pin kiteconnect to latest stable version (>=4.0.0)
  - [x] Verify all dependencies install correctly

- [x] Create automated tests (AC: #1, #2, #3)
  - [x] Create `tests/test_zerodha_auth.py` with unit tests
  - [x] Test ZerodhaAuthManager initialization with valid/invalid config
  - [x] Test `from_encrypted_credentials()` factory with CredentialManager
  - [x] Test `is_authenticated()` and token expiry detection
  - [x] Test retry logic with mocked kiteconnect failures
  - [x] Test `authenticate()` raises BrowserAuthRequired when no request token
  - [x] Test BrokerManager failover flow (FYERS fail → Zerodha attempt)
  - [x] Test BrokerManager tracks active broker correctly
  - [x] Test BrokerManager delegates to active broker for token access
  - [x] Test failover event logging (verify log output)
  - [x] Run full regression (`pytest tests/ -v`) — zero regressions on existing 54 tests

## Dev Notes

### Critical Architecture Requirements

**Technology Stack (MUST USE):**
- **Python:** 3.11+ (already installed per Story 1.1)
- **Zerodha SDK:** `kiteconnect` v4.x (Kite Connect API — failover broker, emergency position management)
- **Encryption:** `cryptography.fernet` (Fernet symmetric encryption — same as Story 1.2)
- **Settings:** `pydantic-settings` (already in use — extend existing Settings class)
- **Retry Logic:** `tenacity` 8.2.3 (already in requirements.txt) for exponential backoff
- **Abstract Interface:** `backend/services/broker_api.py` — BrokerAPI ABC (already created in Story 1.2)

**Zerodha Kite Connect Authentication Flow:**
1. User provides `api_key` and `api_secret` from Zerodha developer portal
2. Generate login URL using `KiteConnect(api_key=api_key)`
3. User visits login URL in browser (first time only) → redirected with `request_token`
4. Exchange `request_token` for `access_token` using `kite.generate_session(request_token, api_secret)`
5. Access token valid for one trading day (daily refresh required)
6. No refresh token concept — requires daily login URL visit OR TOTP-based auto-login

**Kite Connect API Quick Reference:**
```python
from kiteconnect import KiteConnect

# Step 1: Initialize client
kite = KiteConnect(api_key="your_api_key")

# Step 2: Generate login URL (first-time browser auth)
login_url = kite.login_url()

# Step 3: Exchange request_token for access_token
data = kite.generate_session(request_token="request_token_from_callback", api_secret="your_api_secret")
access_token = data["access_token"]

# Step 4: Set access token for API calls
kite.set_access_token(access_token)

# Step 5: Validate token
profile = kite.profile()
```

**Zerodha API Constraints:**
- **Rate Limits:** 3 requests/second per API key (lower than FYERS)
- **Token Lifetime:** Access token valid for one trading session (daily refresh)
- **Purpose:** Emergency position management only (not for primary trading)
- **WebSocket:** KiteTicker for streaming (but we use FYERS WebSocket as primary)

**BrokerAPI Interface (MUST implement — from Story 1.2):**
```python
class BrokerAPI(ABC):
    @property
    @abstractmethod
    def broker_name(self) -> BrokerName:
        ...

    @abstractmethod
    async def authenticate(self) -> AuthResult:
        ...

    @abstractmethod
    def get_access_token(self) -> Optional[str]:
        ...

    @abstractmethod
    def is_authenticated(self) -> bool:
        ...

    @abstractmethod
    async def validate_token(self) -> bool:
        ...
```

**Existing Exception Types (from broker_api.py — reuse, do NOT create new ones):**
```python
class AuthenticationError(Exception):
    def __init__(self, broker: BrokerName, message: str, attempts: int = 0):
        ...

class BrowserAuthRequired(Exception):
    def __init__(self, broker: BrokerName, auth_url: str):
        ...
```

**Existing AuthResult Dataclass (from broker_api.py):**
```python
@dataclass
class AuthResult:
    success: bool
    access_token: Optional[str] = None
    broker: Optional[BrokerName] = None
    error_message: Optional[str] = None
    attempts: int = 0
```

**Credential Storage Pattern (credentials table — already exists):**
```sql
-- broker_name CHECK constraint already allows 'ZERODHA'
CREATE TABLE IF NOT EXISTS credentials (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    broker_name TEXT NOT NULL CHECK (broker_name IN ('FYERS', 'ZERODHA')),
    api_key_encrypted TEXT NOT NULL,
    api_secret_encrypted TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    is_active BOOLEAN DEFAULT TRUE,
    CONSTRAINT unique_active_broker UNIQUE(broker_name, is_active)
);
```

**BrokerManager Pattern (NEW — core of this story):**
```python
class BrokerManager:
    """Orchestrates broker authentication with automatic failover."""

    def __init__(self, primary: BrokerAPI, failover: BrokerAPI):
        self._primary = primary
        self._failover = failover
        self._active_broker: Optional[BrokerAPI] = None

    async def authenticate(self) -> AuthResult:
        """Try primary broker first, failover to secondary on failure."""
        try:
            result = await self._primary.authenticate()
            self._active_broker = self._primary
            return result
        except (AuthenticationError, BrowserAuthRequired) as primary_error:
            logger.warning("Primary broker failed: %s. Attempting failover...", primary_error)
            try:
                result = await self._failover.authenticate()
                self._active_broker = self._failover
                # Log failover event
                return result
            except (AuthenticationError, BrowserAuthRequired) as failover_error:
                raise AuthenticationError(
                    BrokerName.ZERODHA,
                    f"All brokers failed. Primary: {primary_error}, Failover: {failover_error}",
                    attempts=6,  # 3 + 3
                )

    def get_active_broker(self) -> Optional[BrokerName]:
        """Return which broker is currently active (for Dashboard display)."""
        ...
```

**Error Handling Standards (from Architecture):**
- Error codes: `BROKER-001` for authentication failure, `BROKER-002` for token expired
- Machine-readable error responses with detailed context
- Failover events logged with: timestamp, primary broker error, failover broker result
- NO credential logging — mask all API keys/secrets in logs

**Retry Pattern (same as Story 1.2):**
```python
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=2, min=2, max=8),
    retry=retry_if_exception_type(AuthenticationError),
    before_sleep=before_sleep_log(logger, logging.WARNING),
    reraise=True,
)
async def _authenticate_with_retry(self, kiteconnect_module) -> AuthResult:
    ...
```

### File Structure to Create

```
stock_Automation/
├── backend/
│   ├── services/
│   │   ├── broker_api.py          # EXISTING — no changes needed
│   │   ├── fyers_client.py        # EXISTING — no changes needed
│   │   ├── zerodha_client.py      # NEW: Zerodha Kite authentication
│   │   └── broker_manager.py      # NEW: Failover orchestration
│   └── core/
│       └── config.py              # MODIFY: Add zerodha_redirect_url
├── tests/
│   └── test_zerodha_auth.py       # NEW: Zerodha + BrokerManager tests
├── config/
│   └── .env.template              # MODIFY: Add ZERODHA_REDIRECT_URL
└── requirements.txt               # MODIFY: Add kiteconnect
```

### Security Requirements

1. **NEVER hardcode API credentials** — always load from environment/database
2. **NEVER log API keys or secrets** — use `CredentialManager.mask_credential()` for all logging
3. **Encrypt before storing** — use existing Fernet encryption for Zerodha credentials
4. **Validate token before use** — check expiry before making API calls
5. **No credential caching in memory longer than session** — clear on shutdown

### Testing Requirements

**Unit Tests (must pass without external services):**
- ZerodhaAuthManager initialization with valid/invalid config
- `from_encrypted_credentials()` with CredentialManager round-trip
- `is_authenticated()` with fresh and expired tokens
- `authenticate()` raises BrowserAuthRequired when no request token
- `authenticate()` succeeds with mocked kiteconnect SDK
- `authenticate()` retries on transient AuthenticationError (3 attempts)
- BrokerManager failover: primary success → active = FYERS
- BrokerManager failover: primary fail → failover success → active = ZERODHA
- BrokerManager failover: both fail → AuthenticationError raised
- BrokerManager `get_active_broker()` returns correct broker name
- BrokerManager delegates `get_access_token()` and `is_authenticated()` to active broker

**Integration Tests (skip if no credentials):**
- Full Zerodha authentication flow with real Kite API (skip with pytest.skip if no credentials)

**Test Patterns from Story 1.2:**
- Use `sys.modules["kiteconnect"] = mock_package` pattern for SDK mocking (NOT `patch("builtins.__import__")`)
- Use `pytest.skip()` for tests requiring external services
- Async tests with `pytest-asyncio` (strict mode)
- Temporary files/env with `tmp_path` fixture

### Project Structure Notes

**Alignment with Architecture:**
- File structure follows architecture.md: `backend/services/zerodha_client.py` [Source: architecture.md#File Structure]
- Implements BrokerAPI ABC from Story 1.2 `backend/services/broker_api.py`
- Uses same CredentialManager pattern as FyersAuthManager [Source: backend/utils/encryption.py]
- Uses same tenacity retry pattern as FyersAuthManager [Source: backend/services/fyers_client.py]
- Zerodha purpose is "emergency position management only" [Source: architecture.md#Broker API Constraints]

**Dependencies on Story 1.1:**
- `credentials` table exists in PostgreSQL with `broker_name IN ('FYERS', 'ZERODHA')` constraint [Source: database/schemas/credentials.sql]
- `FERNET_KEY` environment variable available [Source: config/.env.template]
- `cryptography` package installed [Source: requirements.txt]

**Dependencies on Story 1.2:**
- `backend/services/broker_api.py` — BrokerAPI ABC, BrokerName enum, AuthResult, AuthenticationError, BrowserAuthRequired
- `backend/services/fyers_client.py` — FyersAuthManager (used as primary broker in BrokerManager)
- `backend/utils/encryption.py` — CredentialManager for encrypted credential handling
- `backend/core/config.py` — Settings class with `zerodha_api_key` and `zerodha_api_secret` fields already defined

**Prepares for Future Stories:**
- Story 1.4-1.6 (WebSocket): BrokerManager provides authenticated broker for WebSocket connections
- Story 1.7 (Logging): Failover events ready for structured audit trail logging
- Story 1.8 (Telegram): Alert payloads generated for failover events (dict format)
- Story 1.9 (Dashboard): `get_active_broker()` method ready for Dashboard display

### References

- [Zerodha Kite Connect API] - Source: architecture.md#Broker API Constraints
- [Broker Abstraction Layer] - Source: architecture.md#File Structure (Lines 4048-4052)
- [Credential Encryption Pattern] - Source: architecture.md#Credential Encryption (Lines 2779-2832)
- [Error Handling Standards] - Source: architecture.md#Error Response Schema (Lines 1551-1695)
- [Retry Logic Pattern] - Source: architecture.md#Error Recovery & Resilience (Lines 165-170)
- [Credentials Table Schema] - Source: database/schemas/credentials.sql
- [BrokerAPI Interface] - Source: backend/services/broker_api.py
- [FyersAuthManager Reference] - Source: backend/services/fyers_client.py
- [Settings Class] - Source: backend/core/config.py
- [Epic 1 Story 1.3 Requirements] - Source: epics.md#Story 1.3

### Important Notes for Developer

**CRITICAL WARNINGS:**
1. **NEVER use psycopg2** for database access — use asyncpg/SQLAlchemy async only
2. **MUST implement all BrokerAPI abstract methods** — ABC will enforce this at class creation
3. **NEVER store tokens in database** — access tokens are session-only, in-memory
4. **ALWAYS encrypt credentials** before writing to credentials table
5. **ALWAYS use the Settings class** for configuration — no direct os.getenv()
6. **ALWAYS mask credentials in logs** — use `CredentialManager.mask_credential()`
7. **DO NOT modify broker_api.py** — the interface is already complete (BrokerName.ZERODHA exists)
8. **DO NOT modify fyers_client.py** — it's already working and tested

**Previous Story Learnings (from Story 1.2 Code Review):**
- `generate_authcode()` / `generate_session()` type methods that need browser interaction → raise `BrowserAuthRequired` (not retried)
- Separate ImportError (config issue) from transient AuthenticationError (retried)
- Use `sys.modules["kiteconnect"] = None` to mock missing SDK in tests (NOT `patch("builtins.__import__")`)
- Token validity: check elapsed time from timestamp against threshold in seconds
- Factory method `from_encrypted_credentials()` decrypts then delegates to `__init__`
- Production Settings validator already checks critical fields — no need to add Zerodha to it (Zerodha is optional failover)
- Module path convention: `from backend.services.zerodha_client import ZerodhaAuthManager`

**Git Intelligence (recent commits):**
```
b94be8b feat: Story 1.2 - FYERS API authentication module
c881ba5 fix: code review fixes for Story 1-1 (VPS & PostgreSQL setup)
edca9be Initial commit: Stock Automation Trading System baseline
```
- Commit message convention: `feat:` for new features, `fix:` for fixes
- All Story 1.2 tests pass (54 total, 2 skipped)

## Dev Agent Record

### Agent Model Used

claude-opus-4-6 (Claude Opus 4.6)

### Debug Log References

- Test execution: `python -m pytest tests/test_zerodha_auth.py -v` (28 passed)
- Full regression: `python -m pytest tests/ -v` (82 passed, 2 skipped)

### Completion Notes List

**Implementation Summary:**

- Created `backend/services/zerodha_client.py` - ZerodhaAuthManager
  - Implements BrokerAPI ABC (authenticate, get_access_token, is_authenticated, validate_token)
  - Kite Connect SDK authentication via request_token + generate_session
  - from_encrypted_credentials() factory for database-stored credentials
  - Retry logic via tenacity (3 attempts, exponential backoff 2s/4s/8s)
  - ImportError and BrowserAuthRequired separated from retry logic
  - Token expiry tracking (14-hour validity matching FYERS pattern)
  - generate_login_url() for first-time browser OAuth
  - set_request_token() for storing request token from callback

- Created `backend/services/broker_manager.py` - BrokerManager
  - Orchestrates primary (FYERS) → failover (Zerodha) authentication
  - Tracks active_broker and exposes via get_active_broker()
  - Delegates get_access_token(), is_authenticated(), validate_token() to active broker
  - Generates alert payloads on failover events (dict format for Story 1.8)
  - Structured logging of failover events with full context

- 28 unit tests across 2 test classes:
  - 17 ZerodhaAuthManager tests (init, auth flow, token management, encrypted creds, login URL)
  - 11 BrokerManager tests (primary success, failover, both fail, delegation, alerts, clear alerts)

**Test Results:**
```
82 passed, 2 skipped in 12.27s
- 28 new tests (all passed)
- 54 existing tests (all passed, 2 skipped - env-dependent)
- Zero regressions
```

**Code Review Fixes Applied:**
- MEDIUM-1: Added access_token validation in generate_session response (KeyError → AuthenticationError)
- MEDIUM-2: Added test for clear_pending_alerts() method
- MEDIUM-3: Updated task description to reflect set_request_token + authenticate pattern

**Key Technical Decisions:**
1. ZerodhaAuthManager follows exact same patterns as FyersAuthManager for consistency
2. BrokerManager is NOT a BrokerAPI implementation — it's an orchestrator that delegates
3. Failover alert payloads stored as dicts for Story 1.8 Telegram integration
4. kiteconnect SDK mocked via sys.modules pattern (same as fyers_apiv3 tests)
5. request_token (not refresh_token) — Zerodha uses request_token from browser OAuth

### File List

**New Files Created:**
- `backend/services/zerodha_client.py` (Zerodha Kite auth manager)
- `backend/services/broker_manager.py` (Failover orchestration)
- `tests/test_zerodha_auth.py` (27 unit tests)

**Modified Files:**
- `backend/core/config.py` (added zerodha_redirect_url field)
- `config/.env.template` (added ZERODHA_REDIRECT_URL)
- `requirements.txt` (added kiteconnect>=4.0.0)
