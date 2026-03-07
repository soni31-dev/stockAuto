# Story 1.9: Dashboard Backend FastAPI Foundation

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a dashboard user,
I want a FastAPI backend serving real-time data,
so that the React frontend can display positions and system status.

## Acceptance Criteria

1. **Given** FastAPI is installed
   **When** the backend service starts via `uvicorn backend.main:app`
   **Then** it responds to requests at `/api/v1/` prefix
   **And** a health check at `GET /api/v1/system/status` returns system health info

2. **Given** the FastAPI app is running
   **When** a client connects from a different origin (React frontend)
   **Then** CORS middleware allows the request with appropriate headers

3. **Given** the API route structure exists
   **When** requests are made to `/api/v1/positions`, `/api/v1/trades`, `/api/v1/config`, `/api/v1/system/status`
   **Then** each route module is registered and responds (stub responses acceptable for routes not yet implemented)
   **And** all JSON responses use snake_case field names

4. **Given** a WebSocket client connects
   **When** it connects to `/ws`
   **Then** the connection is accepted and a heartbeat/acknowledgement is sent

5. **Given** the FastAPI app uses async database sessions
   **When** a route handler needs database access
   **Then** it receives an `AsyncSession` via FastAPI dependency injection using `Depends(get_db)`

## Tasks / Subtasks

- [x] Create `backend/main.py` with FastAPI application (AC: #1, #2)
  - [x] Create FastAPI app with title "stock_Automation API", version "1.0.0"
  - [x] Add CORS middleware allowing configurable origins (default `["http://localhost:3000"]`)
  - [x] Add lifespan context manager for startup/shutdown (call `close_engine()` on shutdown)
  - [x] Include all API routers under `/api/v1` prefix
  - [x] Add global exception handler that returns structured error responses

- [x] Create `backend/api/` package with dependencies (AC: #5)
  - [x] Create `backend/api/__init__.py`
  - [x] Create `backend/api/dependencies.py` with `get_db()` async generator yielding `AsyncSession`
  - [x] Create `backend/api/routes/__init__.py`

- [x] Create `backend/api/routes/system.py` with health check (AC: #1, #3)
  - [x] Implement `GET /system/status` returning system health (uptime, version, database status)
  - [x] Implement `POST /system/kill-switch` stub (returns 501 Not Implemented for now)

- [x] Create stub route modules for future stories (AC: #3)
  - [x] Create `backend/api/routes/positions.py` with `GET /positions` stub
  - [x] Create `backend/api/routes/trades.py` with `GET /trades` stub
  - [x] Create `backend/api/routes/config.py` with `GET /config` stub

- [x] Create WebSocket endpoint (AC: #4)
  - [x] Add WebSocket route at `/ws` in `backend/main.py` or dedicated module
  - [x] Accept connection and send acknowledgement message
  - [x] Handle client disconnect gracefully

- [x] Create automated tests (AC: #1, #2, #3, #4, #5)
  - [x] Create `tests/test_fastapi_app.py` with unit/integration tests
  - [x] Test FastAPI app starts and responds at `/api/v1/system/status`
  - [x] Test CORS headers are present in responses
  - [x] Test all stub routes return valid responses (positions, trades, config, system)
  - [x] Test WebSocket connection at `/ws` accepts and sends acknowledgement
  - [x] Test `get_db()` dependency yields AsyncSession
  - [x] Test global exception handler returns structured JSON error

## Dev Notes

### Critical Architecture Requirements

**Technology Stack:**
- **FastAPI:** `fastapi==0.108.0` (already in requirements.txt)
- **ASGI Server:** `uvicorn[standard]==0.25.0` (already in requirements.txt)
- **Pydantic:** `pydantic==2.5.3` (already in requirements.txt) for request/response schemas
- **All packages are already installed** — do NOT add new dependencies

**IMPORTANT: API Design Rules (from architecture.md AR-6):**
- API versioning: ALL endpoints under `/api/v1/` prefix
- JSON fields: ALL snake_case (camelCase is FORBIDDEN)
- Response format: Direct data response (NO nested `{"data": {...}}` wrapper)
- Error format: Structured `{"detail": "message", "error_code": "CODE"}`

**FastAPI App Pattern (from architecture.md):**
```python
from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="stock_Automation API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],  # React dev server
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

**Database Dependency Injection Pattern:**
```python
from backend.database import get_async_session

async def get_db():
    async with get_async_session() as session:
        yield session
```

**Endpoint Pattern (from architecture.md):**
```python
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()

@router.get("/positions")
async def get_positions(db: AsyncSession = Depends(get_db)):
    # Query database and return results directly (no wrapper)
    return {"positions": [], "count": 0}
```

**Error Handling Pattern (from architecture.md):**
```python
@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    logger.error("Unhandled exception: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "error_code": "INTERNAL_ERROR"},
    )
```

**WebSocket Pattern:**
```python
from fastapi import WebSocket, WebSocketDisconnect

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    await ws.send_json({"type": "connected", "message": "WebSocket connected"})
    try:
        while True:
            data = await ws.receive_text()
    except WebSocketDisconnect:
        pass
```

**ASGI Server Startup:**
```bash
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

**System Status Response Structure:**
```python
{
    "status": "healthy",
    "version": "1.0.0",
    "uptime_seconds": 3600,
    "database": "connected",  # or "disconnected"
    "timestamp": "2026-03-07T10:00:00Z"
}
```

### Existing Infrastructure (MUST integrate with)

1. **Database** (`backend/database.py`):
   - `get_async_session()` returns `AsyncSession` — use as FastAPI dependency
   - `close_engine()` — call on app shutdown via lifespan
   - Pool: `pool_size=10, max_overflow=20`

2. **Configuration** (`backend/core/config.py`):
   - `get_settings()` returns `Settings` with all env vars
   - JWT fields ready: `jwt_secret_key`, `jwt_algorithm`, `jwt_expiration_hours` (Story 1.10)
   - Redirect URLs already use `localhost:8000`: `fyers_redirect_url`, `zerodha_redirect_url`

3. **Logging** (`backend/utils/logging.py`):
   - `setup_logging()` configures root logger — call on app startup
   - All modules use `logging.getLogger(__name__)` — inherited automatically

4. **Models** (`backend/models/`):
   - `base.py` — SQLAlchemy `DeclarativeBase`
   - `audit_log.py` — `AuditLog` model (Story 1.7)

### Patterns to Follow

1. **Async everything**: All route handlers must be `async def`
2. **Dependency injection**: Use `Depends()` for database sessions, settings
3. **Logging**: Use `logging.getLogger(__name__)` — JSON formatting is already configured (Story 1.7)
4. **Config access**: Use `from backend.core.config import get_settings`
5. **Lifespan pattern**: Use `@asynccontextmanager` for FastAPI lifespan (startup/shutdown)
6. **Router pattern**: Each route module exports an `APIRouter`, included in `main.py`

### Patterns to AVOID

1. DO NOT implement JWT authentication — that is Story 1.10
2. DO NOT create full CRUD for positions/trades/config — just stub endpoints that return placeholder responses
3. DO NOT create Pydantic response schemas — those will come with their respective stories (Epic 14)
4. DO NOT add `Depends(verify_token)` to any endpoint — Story 1.10 scope
5. DO NOT modify existing service files — main.py is a new entry point
6. DO NOT use camelCase in any JSON response field — snake_case only (AR-6)

### Scope Boundary

This story creates the **foundation** only:
- FastAPI app with CORS and error handling
- Route structure with `/api/v1/` prefix
- System status endpoint (fully functional)
- Stub endpoints for positions, trades, config (return placeholder data)
- WebSocket endpoint that accepts connections
- Database dependency injection

**NOT in scope:** Full CRUD implementations, JWT auth, Pydantic schemas, real position data, real trade data.

### Project Structure Notes

New files to create:
```
backend/
├── main.py                          (new) - FastAPI entry point
└── api/
    ├── __init__.py                  (new) - API package
    ├── dependencies.py              (new) - get_db(), get_settings deps
    └── routes/
        ├── __init__.py              (new) - Routes package
        ├── system.py                (new) - Health check, kill switch stub
        ├── positions.py             (new) - Position stub
        ├── trades.py                (new) - Trade stub
        └── config.py                (new) - Config stub

tests/
└── test_fastapi_app.py              (new) - FastAPI tests
```

### References

- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 1425-1430: FastAPI app setup]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 1551-1700: Error handling patterns]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 3550-3628: API response patterns, snake_case]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 4218-4228: External endpoint list]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 3970-3982: Route file structure]
- [Source: _bmad-output/planning-artifacts/epics.md - Lines 434-448: Story 1.9 acceptance criteria]
- [Source: backend/database.py - get_async_session(), close_engine()]
- [Source: backend/core/config.py - Settings class with JWT fields]

## Dev Agent Record

### Implementation Plan

- Created FastAPI app with lifespan context manager, CORS middleware, global exception handler
- Created `get_db()` dependency using existing `get_async_session()` from `backend/database.py`
- System status endpoint queries DB to report connected/disconnected state
- Stub routes return placeholder data for positions, trades, config
- WebSocket at `/ws` accepts connections and sends JSON acknowledgement
- 11 tests covering all acceptance criteria

### Debug Log

- **Issue:** `@app.exception_handler(Exception)` not caught by `ASGITransport` in tests — Starlette's `ServerErrorMiddleware` re-raises before custom handler runs
- **Fix:** Used `raise_app_exceptions=False` on `ASGITransport` in the exception handler test

### Completion Notes

- All 6 tasks and 25 subtasks completed
- 11 tests in test_fastapi_app.py (system status x3, CORS x1, stub routes x4, WebSocket x1, DI x1, error handler x1)
- Full regression suite: 228 passed, 2 skipped, 0 failed
- No changes to any existing files — all new files
- All JSON responses use snake_case fields (AR-6 compliance verified by test)

### File List

- `backend/main.py` (new) - FastAPI application entry point with CORS, lifespan, WebSocket, error handler
- `backend/api/__init__.py` (new) - API package
- `backend/api/dependencies.py` (new) - get_db() async generator dependency
- `backend/api/routes/__init__.py` (new) - Routes package
- `backend/api/routes/system.py` (new) - System status and kill switch stub
- `backend/api/routes/positions.py` (new) - Position endpoint stub
- `backend/api/routes/trades.py` (new) - Trade endpoint stub
- `backend/api/routes/config.py` (new) - Config endpoint stub
- `tests/test_fastapi_app.py` (new) - 11 FastAPI integration tests

## Change Log

- 2026-03-07: Story created with comprehensive context from architecture, epics, and codebase analysis. Previous stories (1.7, 1.8) learnings incorporated.
- 2026-03-07: Implemented FastAPI backend foundation with all endpoints, WebSocket, CORS, error handling, and 11 tests. Full regression: 228 passed, 2 skipped.
- 2026-03-07: Code review fixes — Added exc_info=True to global exception handler (H1), removed unused imports asyncio and AsyncSession (M1, M2), refactored exception handler test to use isolated app instead of mutating global routes (M3), removed dead anyio_backend fixture (L2).
