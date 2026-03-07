# Story 1.4: Market Data WebSocket Connection Manager

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a trading algorithm,
I want real-time tick data for 20 symbols via WebSocket,
so that I can detect patterns as candles close.

## Acceptance Criteria

1. **Given** the broker is authenticated and a watchlist contains up to 20 symbols
   **When** the WebSocket manager starts
   **Then** it subscribes to tick data for all symbols using FyersDataSocket
   **And** tick messages are placed onto an asyncio.Queue for downstream consumers

2. **Given** a WebSocket connection is active
   **When** tick data arrives for subscribed symbols
   **Then** ticks are processed with <100ms latency from receipt to queue insertion
   **And** the system handles up to 20 ticks/second without backpressure

3. **Given** a WebSocket connection drops unexpectedly
   **When** the on_close or on_error callback fires
   **Then** the manager reconnects with exponential backoff (1s, 2s, 4s, 8s, 16s, 30s cap)
   **And** reconnection resets attempt counter on success

4. **Given** the market data WebSocket has been disconnected for >10 seconds
   **When** the backoff exceeds 10 seconds
   **Then** the manager sets a `trading_paused` flag to prevent new trade entries
   **And** a Telegram-ready alert payload is generated (actual sending deferred to Story 1.8)
   **And** trading resumes automatically when connection is restored

5. **Given** the WebSocket manager is running
   **When** the system status is queried
   **Then** connection health is available (connected/disconnected, last message timestamp, reconnect attempts)

## Tasks / Subtasks

- [x] Create WebSocketManager class (AC: #1, #2, #5)
  - [x] Create `backend/services/websocket_manager.py` with WebSocketManager class
  - [x] Accept `access_token: str` and `symbols: list[str]` in constructor
  - [x] Initialize FyersDataSocket from `fyers_apiv3.fyersModel` with `run_background=False`, `log_path=""`
  - [x] Implement `on_message` callback to parse tick data and put onto `asyncio.Queue(maxsize=1000)`
  - [x] Implement `on_error` callback to log errors and trigger reconnection
  - [x] Implement `on_close` callback to trigger reconnection
  - [x] Implement `subscribe(symbols, data_type="SymbolUpdate")` method
  - [x] Implement `start()` async method that runs WebSocket in a dedicated thread (WS SDK is blocking)
  - [x] Implement `stop()` async method for graceful shutdown

- [x] Implement reconnection with exponential backoff (AC: #3, #4)
  - [x] Create `_handle_reconnect()` async method with backoff formula: `min(2 ** attempts, 30)`
  - [x] Reset `reconnect_attempts` to 0 on successful reconnection
  - [x] Set `trading_paused = True` when backoff exceeds 10 seconds (market data critical path)
  - [x] Generate alert payload dict (event, ws_name, backoff_seconds, timestamp) for Story 1.8
  - [x] Auto-resume trading (`trading_paused = False`) on successful reconnect
  - [x] Log each reconnection attempt with backoff duration and attempt number

- [x] Implement connection health monitoring (AC: #5)
  - [x] Track `last_message_timestamp` updated on every received tick
  - [x] Track `connection_status` enum: CONNECTED, DISCONNECTED, RECONNECTING
  - [x] Track `reconnect_attempts` counter
  - [x] Implement `get_health()` method returning dict with status, last_message_ts, reconnect_attempts, trading_paused
  - [x] Trigger reconnection if no message received for >60 seconds (heartbeat timeout)

- [x] Implement tick data model (AC: #2)
  - [x] Create `TickData` dataclass/Pydantic model in websocket_manager.py with fields: symbol, ltp, volume, timestamp, open, high, low, close
  - [x] Parse FyersDataSocket message format into TickData
  - [x] Validate incoming tick data before queue insertion

- [x] Implement trading pause mechanism (AC: #4)
  - [x] Add `trading_paused: bool` property accessible by downstream consumers
  - [x] Add `get_pending_alerts()` and `clear_pending_alerts()` methods (same pattern as BrokerManager)
  - [x] Log WARNING when trading paused/resumed with reason

- [x] Create automated tests (AC: #1, #2, #3, #4, #5)
  - [x] Create `tests/test_websocket_manager.py` with unit tests
  - [x] Test WebSocketManager initialization with valid access_token and symbols
  - [x] Test initialization with empty access_token raises ValueError
  - [x] Test initialization with empty symbols list raises ValueError
  - [x] Test on_message callback parses tick data and puts on queue
  - [x] Test on_message with malformed data logs error and skips
  - [x] Test on_error triggers reconnection
  - [x] Test on_close triggers reconnection
  - [x] Test exponential backoff sequence (1s, 2s, 4s, 8s, 16s, 30s cap)
  - [x] Test reconnect counter resets on success
  - [x] Test trading_paused set to True when backoff >10s
  - [x] Test trading_paused reset to False on reconnect success
  - [x] Test alert payload generated on trading pause
  - [x] Test get_health() returns correct status dict
  - [x] Test heartbeat timeout triggers reconnection after 60s no-message
  - [x] Test subscribe() stores symbols for connection
  - [x] Test stop() gracefully shuts down WebSocket and thread
  - [x] Test queue backpressure maxsize=1000 verified
  - [x] FyersDataSocket SDK mocked using sys.modules pattern in _run_websocket (import inside method)

## Dev Notes

### Critical Architecture Requirements

**Technology Stack:**
- **FYERS SDK:** `fyers_apiv3.fyersModel.FyersDataSocket` for WebSocket connections
- **Concurrency:** asyncio event loop for I/O + dedicated thread for blocking FyersDataSocket
- **Queue:** `asyncio.Queue(maxsize=1000)` as buffer between WebSocket thread and async consumers
- **Dependencies:** BrokerManager.get_access_token() provides the authenticated token

**FyersDataSocket Configuration:**
```python
from fyers_apiv3 import fyersModel

ws = fyersModel.FyersDataSocket(
    access_token=access_token,
    run_background=False,
    log_path=""
)
ws.subscribe(symbols=symbols, data_type="SymbolUpdate")
ws.on_message = self.on_market_data
ws.on_error = self.on_market_data_error
ws.on_close = self.on_market_data_close
ws.connect()
```

**Concurrency Model:**
- FyersDataSocket.connect() is blocking - must run in a dedicated thread
- Use `asyncio.run_coroutine_threadsafe()` or thread-safe queue to bridge thread→asyncio
- WebSocket callbacks fire in the WS thread; queue insertion must be thread-safe

**Connection Criticality:**
- Market data WebSocket is **CRITICAL PATH** - if down >10s, pause all new trades
- Order flow WebSocket (Story 1.5) and order updates (Story 1.6) are separate connections
- This story implements ONLY the market data (WS-1) connection

**Reconnection Strategy:**
- Exponential backoff: `min(2 ** attempts, 30)` seconds
- Max backoff capped at 30 seconds
- Heartbeat timeout: reconnect if no message >60 seconds
- FYERS SDK handles internal ping/pong every 30 seconds

**Performance Targets:**
- 20 symbols @ 1 tick/sec = 20 ticks/sec throughput
- <100ms latency from WebSocket receipt to queue insertion
- WebSocket connection establishment: <20 seconds
- Reconnection: <30 seconds total

### Testing Conventions

- Mock FYERS SDK using `sys.modules` pattern (NOT `patch("builtins.__import__")`)
- Use `AsyncMock` for async methods, `MagicMock` for sync
- Follow red-green-refactor: tests first, then implementation
- Test file naming: `tests/test_websocket_manager.py`

### Project Structure Notes

- New file: `backend/services/websocket_manager.py` (per architecture source tree)
- New file: `tests/test_websocket_manager.py`
- No modifications to existing files required
- This module will be consumed by future stories (1.5 depth, 1.6 orders, Epic 3 timeframe scanners)

### References

- [Source: _bmad-output/planning-artifacts/architecture.md - WebSocket Connection Types (3 persistent connections)]
- [Source: _bmad-output/planning-artifacts/architecture.md - FyersDataSocket code pattern (lines 804-819)]
- [Source: _bmad-output/planning-artifacts/architecture.md - Exponential backoff reconnection (lines 830-845)]
- [Source: _bmad-output/planning-artifacts/architecture.md - Trading pause on disconnect >10s]
- [Source: _bmad-output/planning-artifacts/architecture.md - Hybrid asyncio+threading concurrency model (lines 672-750)]
- [Source: _bmad-output/planning-artifacts/architecture.md - Performance PR-2: 20 ticks/sec, 100 depth/sec]
- [Source: _bmad-output/planning-artifacts/architecture.md - Health monitoring: heartbeat 30s, timeout 60s]
- [Source: _bmad-output/planning-artifacts/epics.md - Story 1.4 acceptance criteria]
- [Source: Story 1.2/1.3 - sys.modules SDK mocking pattern, BrokerManager alert payload pattern]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- RED phase: ImportError confirmed (module didn't exist)
- GREEN phase: 27/29 passed initially, 2 on_error/on_close tests fixed (missing `_running=True` setup)
- Final: 29/29 new tests pass, 111/111 total suite passes, 2 skipped (env-dependent)

### Completion Notes List

- Created WebSocketManager class with FyersDataSocket integration in dedicated thread
- TickData dataclass for parsed tick data with all OHLCV fields
- ConnectionStatus enum (CONNECTED, DISCONNECTED, RECONNECTING) for health monitoring
- asyncio.Queue(maxsize=1000) bridges WebSocket thread to async consumers
- Queue overflow handled by dropping oldest tick (no backpressure block)
- Exponential backoff: min(2^attempts, 30) → 1s, 2s, 4s, 8s, 16s, 30s cap
- Trading pause triggered when backoff >10s, auto-resumes on reconnect
- Alert payload generation follows BrokerManager pattern (dict with event, ws_name, backoff_seconds, timestamp)
- Heartbeat timeout detection: >60s no-message triggers reconnection check
- get_health() returns full status dict for System Status dashboard
- 29 unit tests covering init, tick parsing, reconnection, trading pause, health, shutdown

### Change Log

- 2026-03-07: Initial implementation of Story 1.4
- 2026-03-07: Code review fixes — 2 HIGH, 3 MEDIUM issues resolved:
  - HIGH-1: `_reconnect_success()` now called on connection success (was dead code, trading_paused never auto-resumed)
  - HIGH-2: Queue insertion now thread-safe via `loop.call_soon_threadsafe()` + `_enqueue_tick()` method
  - MEDIUM-1: Backoff calculated before incrementing attempts (first backoff now correctly 1s, not 2s)
  - MEDIUM-2: Removed unused test imports (threading, time, dataclass, patch, call)
  - MEDIUM-3: Fixed test_connection_status_set_to_reconnecting to actually test _handle_reconnect
  - Added test_enqueue_tick_drops_oldest_when_full test (30 total tests)

### File List

- backend/services/websocket_manager.py (NEW)
- tests/test_websocket_manager.py (NEW)
