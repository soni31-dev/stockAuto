# Story 1.5: Market Depth WebSocket for Order Flow

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a trading algorithm,
I want 5-level market depth data via WebSocket,
so that I can calculate Order Book Imbalance (OBI) for Phase 9.

## Acceptance Criteria

1. **Given** the broker supports market depth streaming
   **When** a symbol is added to the active positions or watchlist
   **Then** the system subscribes to 5-level depth data for that symbol
   **And** depth updates are placed onto an asyncio.Queue for downstream consumers (order_flow_analyzer)

2. **Given** a depth WebSocket connection is active
   **When** depth updates arrive for subscribed symbols
   **Then** updates are processed at up to 100 updates/second without backpressure
   **And** each update contains 5-level bid/ask data (price + quantity per level)

3. **Given** a depth WebSocket connection drops unexpectedly
   **When** the on_close or on_error callback fires
   **Then** the manager reconnects with exponential backoff (1s, 2s, 4s, 8s, 16s, 30s cap)
   **And** reconnection resets attempt counter on success

4. **Given** the depth WebSocket has been disconnected for >10 seconds
   **When** the backoff exceeds 10 seconds
   **Then** the manager sets a `trading_paused` flag (depth is CRITICAL PATH, same as market data)
   **And** a Telegram-ready alert payload is generated with `ws_name: "depth"`
   **And** trading resumes automatically when connection is restored

5. **Given** a position is closed for a symbol
   **When** the symbol is no longer in active positions or watchlist
   **Then** depth subscriptions are cleaned up for that symbol

6. **Given** the depth WebSocket manager is running
   **When** the system status is queried
   **Then** connection health is available (connected/disconnected, last message timestamp, reconnect attempts, symbols subscribed)

## Tasks / Subtasks

- [x] Create DepthWebSocketManager class (AC: #1, #2, #6)
  - [x] Create `backend/services/depth_websocket_manager.py` with DepthWebSocketManager class
  - [x] Accept `access_token: str` and `symbols: list[str]` in constructor
  - [x] Validate non-empty access_token and symbols (raise ValueError)
  - [x] Initialize FyersDataSocket from `fyers_apiv3.fyersModel` with `run_background=False`, `log_path=""`
  - [x] Subscribe using `data_type="DepthUpdate"` (5-level depth data type)
  - [x] Implement `_on_message` callback to parse depth data into DepthData model
  - [x] Implement `_on_error` callback to log errors and trigger reconnection
  - [x] Implement `_on_close` callback to trigger reconnection
  - [x] Implement `start()` async method that runs WebSocket in a dedicated daemon thread
  - [x] Implement `stop()` async method for graceful shutdown
  - [x] Use `asyncio.Queue(maxsize=1000)` for depth update buffering
  - [x] Use `loop.call_soon_threadsafe()` for thread-safe queue insertion (same pattern as WebSocketManager)

- [x] Implement DepthData model (AC: #2)
  - [x] Create `DepthData` dataclass with fields: symbol, timestamp, bids (list of 5 DepthLevel), asks (list of 5 DepthLevel)
  - [x] Create `DepthLevel` dataclass with fields: price (float), quantity (int)
  - [x] Parse FyersDataSocket depth message format into DepthData
  - [x] Validate incoming depth data has 5 bid and 5 ask levels before queue insertion

- [x] Implement dynamic symbol subscription management (AC: #1, #5)
  - [x] Implement `subscribe_symbol(symbol: str)` method for adding a symbol
  - [x] Implement `unsubscribe_symbol(symbol: str)` method for removing a symbol
  - [x] Track currently subscribed symbols in `_active_symbols: set[str]`
  - [x] Log subscribe/unsubscribe events

- [x] Implement reconnection with exponential backoff (AC: #3, #4)
  - [x] Create `_handle_reconnect()` async method with backoff formula: `min(2 ** attempts, 30)`
  - [x] Calculate backoff BEFORE incrementing reconnect_attempts (learned from Story 1.4 code review)
  - [x] Call `_reconnect_success()` immediately after successful connection (not dead code — learned from Story 1.4)
  - [x] Set `trading_paused = True` when backoff exceeds 10 seconds (depth is CRITICAL PATH per architecture)
  - [x] Generate alert payload dict with `ws_name: "depth"` for Story 1.8
  - [x] Auto-resume trading (`trading_paused = False`) on successful reconnect
  - [x] Log each reconnection attempt with backoff duration and attempt number

- [x] Implement connection health monitoring (AC: #6)
  - [x] Reuse `ConnectionStatus` enum from `websocket_manager.py` (CONNECTED, DISCONNECTED, RECONNECTING)
  - [x] Track `last_message_timestamp` updated on every received depth update
  - [x] Track `reconnect_attempts` counter
  - [x] Implement `get_health()` returning dict with status, last_message_ts, reconnect_attempts, trading_paused, active_symbols count
  - [x] Implement `_is_heartbeat_timeout()` returning True if no message >60 seconds

- [x] Implement trading pause and alert mechanism (AC: #4)
  - [x] Add `trading_paused: bool` property accessible by downstream consumers
  - [x] Add `get_pending_alerts()` and `clear_pending_alerts()` methods (same pattern as WebSocketManager/BrokerManager)
  - [x] Log WARNING when trading paused/resumed with reason

- [x] Create automated tests (AC: #1, #2, #3, #4, #5, #6)
  - [x] Create `tests/test_depth_websocket_manager.py` with unit tests
  - [x] Test DepthWebSocketManager initialization with valid access_token and symbols
  - [x] Test initialization with empty access_token raises ValueError
  - [x] Test initialization with empty symbols list raises ValueError
  - [x] Test DepthData and DepthLevel dataclass creation
  - [x] Test _on_message callback parses 5-level depth data and puts on queue
  - [x] Test _on_message with malformed data logs error and skips
  - [x] Test _on_message updates last_message_timestamp
  - [x] Test _on_error triggers reconnection (set _running=True in test)
  - [x] Test _on_close triggers reconnection (set _running=True in test)
  - [x] Test exponential backoff sequence (1s, 2s, 4s, 8s, 16s, 30s cap)
  - [x] Test reconnect counter resets on success via _reconnect_success()
  - [x] Test trading_paused set to True when backoff >10s
  - [x] Test trading_paused reset to False on reconnect success
  - [x] Test alert payload generated on trading pause with ws_name="depth"
  - [x] Test get_health() returns correct status dict including active_symbols
  - [x] Test heartbeat timeout detection after 60s no-message
  - [x] Test subscribe_symbol() adds to active symbols
  - [x] Test unsubscribe_symbol() removes from active symbols
  - [x] Test stop() sets _running to False and status to DISCONNECTED
  - [x] Test _enqueue_depth drops oldest when queue full
  - [x] Test queue maxsize is 1000
  - [x] FyersDataSocket SDK mocked via lazy import inside _run_websocket (sys.modules pattern)

## Dev Notes

### Critical Architecture Requirements

**Technology Stack:**
- **FYERS SDK:** `fyers_apiv3.fyersModel.FyersDataSocket` for depth WebSocket connection
- **Concurrency:** asyncio event loop for I/O + dedicated daemon thread for blocking FyersDataSocket
- **Queue:** `asyncio.Queue(maxsize=1000)` as buffer between WebSocket thread and async consumers
- **Dependencies:** BrokerManager.get_access_token() provides the authenticated token

**Connection Criticality:**
- WS-2 (Depth) is **CRITICAL PATH** — equal to WS-1 (Market Data)
- If down >10s, pause all new trades (same behavior as market data WebSocket)
- Architecture explicitly states: `if ws_name in ["market_data", "depth"] and backoff > 10: self.pause_new_trades()`
- WS-3 (Order Updates) is different — it's non-blocking with REST fallback

**FyersDataSocket Configuration (same SDK as Story 1.4):**
```python
from fyers_apiv3 import fyersModel

ws = fyersModel.FyersDataSocket(
    access_token=access_token,
    run_background=False,
    log_path=""
)
ws.subscribe(symbols=symbols, data_type="DepthUpdate")
ws.on_message = self._on_message
ws.on_error = self._on_error
ws.on_close = self._on_close
ws.connect()
```

**5-Level Depth Data Format (expected from FYERS):**
- Each depth update contains symbol, 5 bid levels, 5 ask levels
- Each level: price (float), quantity (int)
- Used for OBI calculation: `OBI = (Bid Qty - Ask Qty) / (Bid Qty + Ask Qty)`, range -1 to +1
- OBI >+0.3: Strong buy pressure; OBI <-0.3: Strong sell pressure

**Performance Targets:**
- 100 depth updates/second across 20 symbols
- Processing latency: <100ms per update
- Queue maxsize: 1000 (same as market data)

**Dynamic Subscription:**
- Unlike Story 1.4 (static symbol list), depth subscriptions change dynamically
- Subscribe when symbol enters active positions or watchlist
- Unsubscribe when position closed (cleanup)

### Patterns from Story 1.4 — MUST REUSE

1. **Dedicated daemon thread** for blocking FyersDataSocket.connect()
2. **SDK import inside `_run_websocket()`** method for easy test mocking
3. **`loop.call_soon_threadsafe(self._enqueue_depth, data)`** for thread→asyncio bridge
4. **`_enqueue_depth()`** with drop-oldest on QueueFull (never block WS thread)
5. **Backoff formula: `min(2 ** attempts, 30)`** calculated BEFORE incrementing
6. **`_reconnect_success()`** called immediately after successful connection setup
7. **Alert payload dict** with event, ws_name, backoff_seconds, reconnect_attempts, timestamp
8. **`get_pending_alerts()` / `clear_pending_alerts()`** pattern
9. **`ConnectionStatus` enum** — import from websocket_manager.py (CONNECTED/DISCONNECTED/RECONNECTING)
10. **`get_health()` dict** with status, last_message_timestamp, reconnect_attempts, trading_paused
11. **Heartbeat timeout: >60s no-message** triggers reconnection check

### Patterns to AVOID (from Story 1.4 code review)

1. DO NOT create `_reconnect_success()` without calling it — call it in `_run_websocket()` after successful setup
2. DO NOT use `put_nowait()` directly from WS thread — use `loop.call_soon_threadsafe()`
3. DO NOT calculate backoff AFTER incrementing attempts (off-by-one)
4. DO NOT leave unused imports in test file
5. DO NOT use `@patch()` for SDK mocking — use lazy import inside method

### Testing Conventions

- Mock FYERS SDK using lazy import pattern (import inside `_run_websocket()`)
- Use `AsyncMock` for async methods, `MagicMock` for sync
- Set `_running = True` and `_loop = asyncio.get_event_loop()` before testing `_on_error`/`_on_close`
- Use `await asyncio.sleep(0.1)` after `run_coroutine_threadsafe` to let event loop process
- Test queue backpressure with small `asyncio.Queue(maxsize=2)`
- Follow red-green-refactor cycle

### Project Structure Notes

- New file: `backend/services/depth_websocket_manager.py`
- New file: `tests/test_depth_websocket_manager.py`
- Import `ConnectionStatus` from `backend/services/websocket_manager.py` (reuse existing enum)
- No other modifications to existing files required
- Consumed by future Story 12.1 (OBI Calculation from 5-Level Depth)

### References

- [Source: _bmad-output/planning-artifacts/architecture.md - WS-2 Depth connection, CRITICAL PATH]
- [Source: _bmad-output/planning-artifacts/architecture.md - Depth pause: ws_name in ["market_data", "depth"]]
- [Source: _bmad-output/planning-artifacts/architecture.md - 100 depth updates/sec performance requirement]
- [Source: _bmad-output/planning-artifacts/architecture.md - Hybrid asyncio+threading concurrency model]
- [Source: _bmad-output/planning-artifacts/architecture.md - OBI formula and 5-level depth requirement]
- [Source: _bmad-output/planning-artifacts/epics.md - Story 1.5 acceptance criteria]
- [Source: Story 1.4 - WebSocketManager patterns, code review fixes (HIGH-1: dead _reconnect_success, HIGH-2: thread-unsafe queue)]
- [Source: Story 1.4 - MEDIUM-1: backoff before increment, MEDIUM-3: test actually testing the right thing]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- RED phase: ImportError confirmed (module didn't exist)
- GREEN phase: 33/33 tests passed on first attempt (all Story 1.4 learnings applied proactively)
- Regression: 145 passed, 2 skipped, 0 regressions

### Completion Notes List

- Created DepthWebSocketManager class following same patterns as WebSocketManager (Story 1.4)
- DepthLevel and DepthData dataclasses for 5-level bid/ask order book parsing
- Parses bidPrice1-5, bidQty1-5, askPrice1-5, askQty1-5 from FyersDataSocket messages
- Validates all 5 levels present before queue insertion (returns early on incomplete)
- Dynamic symbol management: subscribe_symbol()/unsubscribe_symbol() with _active_symbols set
- Reuses ConnectionStatus enum from websocket_manager.py (no duplication)
- CRITICAL PATH: depth WebSocket triggers trading_paused same as market data (architecture requirement)
- Alert payload uses ws_name="depth" to distinguish from market_data alerts
- All Story 1.4 code review fixes applied proactively:
  - _reconnect_success() called immediately after successful connection
  - Thread-safe queue via loop.call_soon_threadsafe()
  - Backoff calculated BEFORE incrementing attempts
- 33 unit tests covering all 6 acceptance criteria

### Change Log

- 2026-03-07: Initial implementation of Story 1.5
- 2026-03-07: Code review fixes — 1 HIGH, 3 MEDIUM, 1 LOW issues resolved:
  - HIGH-1: `_check_trading_pause()` off-by-one — now accepts backoff parameter instead of recalculating with post-increment attempts (also fixed in websocket_manager.py from Story 1.4)
  - MEDIUM-1: Removed unused `field` import from dataclasses
  - MEDIUM-2: Documented SDK limitation for dynamic subscribe/unsubscribe (takes effect on next reconnection)
  - MEDIUM-3: Added test for non-dict message handling in `_on_message`
  - LOW-1: Removed thread-unsafe fallback path in `_on_message` when event loop unavailable
  - Added test_on_message_non_dict_skips test (34 total tests)

### File List

- backend/services/depth_websocket_manager.py (NEW, modified in review)
- tests/test_depth_websocket_manager.py (NEW, modified in review)
- backend/services/websocket_manager.py (MODIFIED — HIGH-1 backoff fix from Story 1.4)
- tests/test_websocket_manager.py (MODIFIED — updated _check_trading_pause tests)
