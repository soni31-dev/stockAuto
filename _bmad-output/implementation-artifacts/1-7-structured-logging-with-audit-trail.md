# Story 1.7: Structured Logging with Audit Trail

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a system operator,
I want all trading decisions logged with structured JSON,
so that I can debug issues and maintain SEBI compliance.

## Acceptance Criteria

1. **Given** any system component performs an action
   **When** a trade decision, pattern detection, or order is executed
   **Then** a JSON log entry is written with timestamp, component, level, action, and context
   **And** logs use `python-json-logger` with `CustomJsonFormatter`

2. **Given** the logging system is initialized
   **When** the application starts
   **Then** a `RotatingFileHandler` writes to `logs/application.json.log`
   **And** files rotate at 100MB with 7 backup files (7-day retention)
   **And** a human-readable console handler is active for development

3. **Given** any trading decision is made
   **When** the audit logger writes the event
   **Then** it inserts a record into `audit_log` table with: event_type, event_description, decision_reasoning, pattern_detected, confidence_score, all_dimension_scores (JSONB), trade_executed, symbol, timeframe, logged_at
   **And** audit records target 5-year retention (2yr hot PostgreSQL + 3yr cold S3)

4. **Given** any log message is written
   **When** the message contains credential-like data (API keys, tokens, passwords)
   **Then** the data is masked in log output (e.g., `"****5678"`)
   **And** credentials are never written to log files or audit trail

5. **Given** the logging infrastructure is configured
   **When** existing modules use `logging.getLogger(__name__)`
   **Then** all existing loggers automatically use the new structured JSON format
   **And** no changes are required to existing service files

6. **Given** the audit trail table exists
   **When** audit trail queries are executed with date range and symbol filters
   **Then** queries return results in <2 seconds for 1-month ranges

## Tasks / Subtasks

- [x] Create structured logging configuration (AC: #1, #2, #5)
  - [x] Create `backend/utils/logging.py` with `setup_logging()` function
  - [x] Implement `CustomJsonFormatter` extending `pythonjsonlogger.jsonlogger.JsonFormatter`
  - [x] Add trading-specific fields: timestamp, level, component, trade_id, symbol, timeframe
  - [x] Configure `RotatingFileHandler` for `logs/application.json.log` (100MB, 7 backups)
  - [x] Configure human-readable `StreamHandler` for console output
  - [x] Set root logger to INFO level; configure per-module levels as needed
  - [x] Ensure `setup_logging()` configures root logger so all `getLogger(__name__)` calls inherit formatting

- [x] Implement credential masking filter (AC: #4)
  - [x] Create `CredentialMaskingFilter` as `logging.Filter` subclass
  - [x] Mask patterns: API keys, access tokens, secret keys, passwords (regex-based)
  - [x] Apply filter to all handlers (both file and console)
  - [x] Mask format: show last 4 characters with `****` prefix (e.g., `****5678`)

- [x] Create AuditLog SQLAlchemy model (AC: #3, #6)
  - [x] Create `backend/models/audit_log.py` with `AuditLog` class extending `Base`
  - [x] Fields: id (Integer, PK), event_type (String(100), indexed), event_description (Text), decision_reasoning (Text, nullable), pattern_detected (String(100), nullable), confidence_score (Integer, nullable), all_dimension_scores (JSONB, nullable), trade_executed (Boolean, default=False), symbol (String(50), indexed), timeframe (String(10), nullable), logged_at (DateTime with timezone, server_default=func.now(), indexed)
  - [x] Create SQLAlchemy `Base` in `backend/models/base.py` if not exists
  - [x] Create database session utility in `backend/database.py` using async SQLAlchemy (asyncpg)

- [x] Create audit logging utility functions (AC: #3)
  - [x] Create `backend/utils/audit.py` with `audit_trade_decision()` async function
  - [x] Accept parameters: event_type, event_description, decision_reasoning, pattern_detected, confidence_score, all_dimension_scores, trade_executed, symbol, timeframe
  - [x] Insert record into `audit_log` table via SQLAlchemy
  - [x] Log WARNING on audit write failure (do not crash the trading system)

- [x] Create `logs/` directory with .gitkeep (AC: #2)
  - [x] Create `logs/.gitkeep` to ensure directory exists in repository
  - [x] Add `logs/*.log` to `.gitignore`

- [x] Create automated tests (AC: #1, #2, #3, #4, #5, #6)
  - [x] Create `tests/test_logging.py` with unit tests
  - [x] Test `setup_logging()` configures root logger with JSON handler
  - [x] Test `CustomJsonFormatter` produces valid JSON with required fields (timestamp, level, component)
  - [x] Test `CustomJsonFormatter` includes trading-specific extra fields (symbol, timeframe, trade_id)
  - [x] Test `RotatingFileHandler` is configured with 100MB maxBytes and 7 backupCount
  - [x] Test `StreamHandler` is added for console output
  - [x] Test `CredentialMaskingFilter` masks API keys in log messages
  - [x] Test `CredentialMaskingFilter` masks access tokens in log extra fields
  - [x] Test `CredentialMaskingFilter` preserves non-credential data unchanged
  - [x] Test `CredentialMaskingFilter` handles partial credential patterns
  - [x] Test existing `getLogger(__name__)` calls inherit JSON formatting after `setup_logging()`
  - [x] Create `tests/test_audit.py` with unit tests
  - [x] Test `AuditLog` model creation with all fields
  - [x] Test `AuditLog` model defaults (trade_executed=False, logged_at=server_default)
  - [x] Test `audit_trade_decision()` inserts record into database (mock async session)
  - [x] Test `audit_trade_decision()` logs WARNING on database failure (does not raise)
  - [x] Test `AuditLog` table has indexes on event_type, symbol, logged_at

## Dev Agent Record

### Implementation Plan

- Implemented structured JSON logging with `CustomJsonFormatter` extending `pythonjsonlogger.jsonlogger.JsonFormatter`
- Created `CredentialMaskingFilter` that formats parameterized messages first, then applies regex-based masking to prevent breaking `%s` placeholders
- Built `AuditLog` SQLAlchemy 2.0 model with `mapped_column` and `Mapped` type annotations, with proper indexes on event_type, symbol, logged_at
- Created async database session factory using `async_sessionmaker` and `create_async_engine`
- Implemented `audit_trade_decision()` with graceful failure handling (logs WARNING, never raises)

### Debug Log

- **Issue:** `CredentialMaskingFilter` initially modified `record.msg` template string (containing `%s`) before formatting with `record.args`, breaking parameterized log messages like `"api_key=%s"` in existing code (zerodha_client.py)
- **Fix:** Changed to format the message first (`record.msg % record.args`), then apply credential masking to the formatted result, and set `record.args = None`
- **Issue:** SQLAlchemy 2.0 `DeclarativeBase` doesn't apply `Column(default=False)` or `mapped_column(default=False)` as Python-side init defaults
- **Fix:** Added explicit `__init__` method to `AuditLog` with `kwargs.setdefault("trade_executed", False)`

### Completion Notes

- All 6 tasks and 39 subtasks completed
- 21 tests total (14 in test_logging.py, 7 in test_audit.py)
- Full regression suite: 200 passed, 2 skipped, 0 failed
- No changes to any existing service files - root logger configuration ensures all existing `getLogger(__name__)` calls inherit the new JSON formatting
- `.gitignore` updated to use `logs/*` pattern with `!logs/.gitkeep` exception

## File List

- `backend/utils/logging.py` (new) - setup_logging(), CustomJsonFormatter, CredentialMaskingFilter
- `backend/utils/audit.py` (new) - audit_trade_decision() async function
- `backend/models/__init__.py` (new) - models package init
- `backend/models/base.py` (new) - SQLAlchemy DeclarativeBase
- `backend/models/audit_log.py` (new) - AuditLog ORM model
- `backend/database.py` (new) - async engine, session factory, get_async_session(), close_engine()
- `logs/.gitkeep` (new) - ensures logs directory exists in repository
- `tests/test_logging.py` (new) - 14 unit tests for logging configuration
- `tests/test_audit.py` (new) - 7 unit tests for audit model and utility
- `.gitignore` (modified) - changed `logs/` to `logs/*` with `!logs/.gitkeep` exception

## Change Log

- 2026-03-07: Implemented structured JSON logging with CustomJsonFormatter, CredentialMaskingFilter, AuditLog model, audit_trade_decision() utility, and 18 comprehensive tests. All acceptance criteria satisfied.
- 2026-03-07: Code review fixes - Restricted credential masking regex to compound terms only (removed bare "token"/"secret"), preserved original separators, fixed pool_size to match architecture spec (10/20), added close_engine() shutdown function, added 3 regression tests for masking edge cases.

## Dev Notes

### Critical Architecture Requirements

**Technology Stack:**
- **Logging Library:** `python-json-logger` (`pythonjsonlogger`) for structured JSON output
- **Log Handler:** `logging.handlers.RotatingFileHandler` (100MB, 7 backups)
- **Database ORM:** SQLAlchemy 2.0+ with async support (asyncpg driver)
- **Database:** PostgreSQL 15+ (already installed per Story 1.1)

**Logging Architecture (from architecture.md Section 6.1):**
```python
from pythonjsonlogger import jsonlogger

class CustomJsonFormatter(jsonlogger.JsonFormatter):
    """Custom JSON formatter with trading-specific fields."""

    def add_fields(self, log_record, record, message_dict):
        super().add_fields(log_record, record, message_dict)
        log_record['timestamp'] = datetime.utcnow().isoformat()
        log_record['level'] = record.levelname
        log_record['component'] = record.name
        if hasattr(record, 'trade_id'):
            log_record['trade_id'] = record.trade_id
        if hasattr(record, 'symbol'):
            log_record['symbol'] = record.symbol
        if hasattr(record, 'timeframe'):
            log_record['timeframe'] = record.timeframe
```

**AuditLog Model (from architecture.md):**
```python
class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True)
    event_type = Column(String(100), nullable=False, index=True)
    event_description = Column(Text, nullable=False)
    decision_reasoning = Column(Text)
    pattern_detected = Column(String(100))
    confidence_score = Column(Integer)
    all_dimension_scores = Column(JSONB)
    trade_executed = Column(Boolean, default=False)
    symbol = Column(String(50), index=True)
    timeframe = Column(String(10))
    logged_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
```

**Log Levels (from architecture.md Section 9):**
- `DEBUG`: Tick data received, EMA recalculated
- `INFO`: Pattern detected, trade executed, WebSocket connected
- `WARNING`: REST fallback activated, reconnection attempt, missed candle
- `ERROR`: Failures requiring attention (order placement failed)
- `CRITICAL`: System-threatening issues (all WebSocket connections lost)

**Credential Masking:**
- Architecture requires: "No credential logging (masked in all logs)"
- Must mask: API keys, secret keys, access tokens, passwords
- Pattern: show last 4 chars with `****` prefix
- Applied as `logging.Filter` on all handlers

**Performance Targets:**
- Audit trail queries: <2 seconds for 1-month ranges
- Indexes on: event_type, symbol, logged_at

**Retention Policy:**
- Application logs: 7-day retention (RotatingFileHandler, 7 backups)
- Audit trail: 5-year retention (2yr hot PostgreSQL + 3yr cold S3)
- Cold archive is Story 16.1 scope — this story creates the table and hot storage

### Current Codebase State

**Existing logging usage (79 statements across 8 files):**
- All modules use `logging.getLogger(__name__)` consistently
- No centralized logging configuration exists (no `basicConfig` or handler setup)
- All log messages use parameterized format (`%s`, `%d`) — correct pattern
- `setup_logging()` configures the root logger, so all existing loggers automatically inherit

**Files using logging (NO changes needed to these):**
- `backend/core/config.py`
- `backend/services/broker_api.py`
- `backend/services/broker_manager.py`
- `backend/services/fyers_client.py`
- `backend/services/zerodha_client.py`
- `backend/services/websocket_manager.py`
- `backend/services/depth_websocket_manager.py`
- `backend/services/order_websocket_manager.py`

**Database infrastructure needed:**
- No `backend/database.py` exists yet — must create async SQLAlchemy engine/session
- No `backend/models/base.py` exists — must create declarative Base
- PostgreSQL is installed (Story 1.1) with connection params in `backend/core/config.py`
- Config already has: `db_host`, `db_port`, `db_name`, `db_user`, `db_password`

### New Dependencies

- `python-json-logger` — structured JSON log formatting
- `sqlalchemy[asyncio]` — async ORM (SQLAlchemy 2.0+)
- `asyncpg` — async PostgreSQL driver for SQLAlchemy

### File Structure

New files:
- `backend/utils/logging.py` — `setup_logging()`, `CustomJsonFormatter`, `CredentialMaskingFilter`
- `backend/utils/audit.py` — `audit_trade_decision()` async function
- `backend/models/base.py` — SQLAlchemy declarative `Base`
- `backend/models/audit_log.py` — `AuditLog` ORM model
- `backend/database.py` — async engine, session factory, `get_db_session()`
- `logs/.gitkeep` — ensure logs directory exists
- `tests/test_logging.py` — logging tests
- `tests/test_audit.py` — audit model and utility tests

### Patterns to Follow

1. **Root logger configuration** — `setup_logging()` configures root logger so ALL `getLogger(__name__)` calls inherit formatting automatically
2. **Filter-based masking** — `CredentialMaskingFilter` is a `logging.Filter` subclass applied to handlers
3. **Async database session** — use `async_sessionmaker` from SQLAlchemy 2.0 for audit writes
4. **Graceful failure** — audit write failures log WARNING but never crash the trading system
5. **No changes to existing files** — existing services already use `getLogger(__name__)` correctly

### Patterns to AVOID

1. DO NOT modify existing service files to change their logging — root logger config handles this
2. DO NOT use synchronous database access for audit — must be async
3. DO NOT allow audit write failure to propagate exceptions — catch and log WARNING
4. DO NOT log credentials even at DEBUG level — masking filter must be on ALL handlers
5. DO NOT create Alembic migrations in this story — table creation via `Base.metadata.create_all()` is sufficient for now (migrations are Epic 16 scope)

### Dependencies

- **Depends on:** Story 1.1 (PostgreSQL database running, connection params in config)
- **Consumed by:** Story 1.8 (Telegram alerts will use logging infrastructure), Story 16.1 (5-year immutable audit with cold archive)
- **No changes to:** Any existing backend service files

### References

- [Source: _bmad-output/planning-artifacts/architecture.md - Section 6.1: Logging Architecture]
- [Source: _bmad-output/planning-artifacts/architecture.md - Section 9: Logging Format Patterns]
- [Source: _bmad-output/planning-artifacts/architecture.md - NFR-S1: No credential logging]
- [Source: _bmad-output/planning-artifacts/architecture.md - NFR-P3: audit trail queries <2s]
- [Source: _bmad-output/planning-artifacts/architecture.md - AR-8: Structured JSON logs, 7-day retention, separate audit trail]
- [Source: _bmad-output/planning-artifacts/epics.md - Story 1.7 acceptance criteria]
- [Source: _bmad-output/planning-artifacts/architecture.md - Project structure: utils/logging.py, utils/audit.py, models/audit_log.py]
