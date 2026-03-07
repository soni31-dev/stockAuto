# Story 1.6: Order Updates WebSocket Connection

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a trader,
I want real-time order status updates via WebSocket,
so that I know when my orders are filled, rejected, or pending.

## Acceptance Criteria

1. **Given** the broker is authenticated and orders have been placed
   **When** an order status changes (pending, filled, rejected, cancelled, etc.)
   **Then** the order updates WebSocket receives the event
   **And** updates are placed onto an asyncio.Queue for downstream consumers

2. **Given** an order updates WebSocket connection is active
   **When** order status events arrive
   **Then** each update contains order_id, symbol, status, filled_quantity, average_price, and timestamp
   **And** updates are parsed into an OrderUpdate dataclass

3. **Given** an order updates WebSocket connection drops unexpectedly
   **When** the on_close or on_error callback fires
   **Then** the manager reconnects with exponential backoff (1s, 2s, 4s, 8s, 16s, 30s cap)
   **And** reconnection resets attempt counter on success

4. **Given** the order updates WebSocket is disconnected
   **When** reconnection backoff exceeds 10 seconds
   **Then** the manager does NOT set `trading_paused` (WS-3 is non-blocking per architecture)
   **And** a Telegram-ready alert payload is generated with `ws_name: "orders"` at WARNING level
   **And** the system falls back to REST API polling mode for order status

5. **Given** the order updates WebSocket manager is running
   **When** the system status is queried
   **Then** connection health is available (connected/disconnected, last message timestamp, reconnect attempts, fallback_active flag)

6. **Given** the order updates WebSocket is disconnected and REST fallback is active
   **When** the WebSocket reconnects successfully
   **Then** REST fallback polling stops
   **And** the manager resumes receiving order updates via WebSocket

## Tasks / Subtasks

- [x] Create OrderWebSocketManager class (AC: #1, #2, #5)
  - [x] Create `backend/services/order_websocket_manager.py` with OrderWebSocketManager class
  - [x] Accept `access_token: str` and `symbols: list[str]` in constructor
  - [x] Validate non-empty access_token and symbols (raise ValueError)
  - [x] Initialize FyersDataSocket from `fyers_apiv3.fyersModel` with `run_background=False`, `log_path=""`
  - [x] Subscribe using `data_type="OrderUpdate"` (order status updates)
  - [x] Implement `_on_message` callback to parse order data into OrderUpdate model
  - [x] Implement `_on_error` callback to log errors and trigger reconnection
  - [x] Implement `_on_close` callback to trigger reconnection
  - [x] Implement `start()` async method that runs WebSocket in a dedicated daemon thread
  - [x] Implement `stop()` async method for graceful shutdown
  - [x] Use `asyncio.Queue(maxsize=1000)` for order update buffering
  - [x] Use `loop.call_soon_threadsafe()` for thread-safe queue insertion (same pattern as WebSocketManager)

- [x] Implement OrderUpdate model (AC: #2)
  - [x] Create `OrderUpdate` dataclass with fields: order_id (str), symbol (str), status (str), filled_quantity (int), average_price (float), timestamp (float), message (str)
  - [x] Parse FyersDataSocket order message format into OrderUpdate
  - [x] Validate incoming order data has required fields (order_id, symbol, status) before queue insertion

- [x] Implement reconnection with exponential backoff (AC: #3, #4)
  - [x] Create `_handle_reconnect()` async method with backoff formula: `min(2 ** attempts, 30)`
  - [x] Calculate backoff BEFORE incrementing reconnect_attempts (learned from Story 1.4 code review)
  - [x] Call `_reconnect_success()` immediately after successful connection (learned from Story 1.4)
  - [x] Pass backoff to `_check_alert_threshold(backoff)` — do NOT recalculate inside (learned from Story 1.5 code review)
  - [x] Do NOT set `trading_paused = True` — WS-3 is non-blocking with REST fallback (architecture requirement)
  - [x] Generate alert payload dict with `ws_name: "orders"` when backoff exceeds 10s (WARNING level, not CRITICAL)
  - [x] Set `fallback_active = True` when backoff exceeds 10 seconds
  - [x] Reset `fallback_active = False` on successful reconnect
  - [x] Log each reconnection attempt with backoff duration and attempt number

- [x] Implement REST fallback flag (AC: #4, #6)
  - [x] Add `fallback_active: bool` property indicating REST polling should be used
  - [x] Set `fallback_active = True` when WebSocket disconnected and backoff >10s
  - [x] Reset `fallback_active = False` on WebSocket reconnection via `_reconnect_success()`
  - [x] Log WARNING when entering/exiting fallback mode

- [x] Implement connection health monitoring (AC: #5)
  - [x] Reuse `ConnectionStatus` enum from `websocket_manager.py` (CONNECTED, DISCONNECTED, RECONNECTING)
  - [x] Track `last_message_timestamp` updated on every received order update
  - [x] Track `reconnect_attempts` counter
  - [x] Implement `get_health()` returning dict with status, last_message_ts, reconnect_attempts, fallback_active
  - [x] Implement `_is_heartbeat_timeout()` returning True if no message >60 seconds

- [x] Implement alert mechanism (AC: #4)
  - [x] Add `get_pending_alerts()` and `clear_pending_alerts()` methods (same pattern as WebSocketManager/BrokerManager)
  - [x] Alert payload: WARNING level (not CRITICAL — WS-3 is non-blocking)
  - [x] Log WARNING when entering fallback mode

- [x] Create automated tests (AC: #1, #2, #3, #4, #5, #6)
  - [x] Create `tests/test_order_websocket_manager.py` with unit tests
  - [x] Test OrderWebSocketManager initialization with valid access_token and symbols
  - [x] Test initialization with empty access_token raises ValueError
  - [x] Test initialization with empty symbols list raises ValueError
  - [x] Test OrderUpdate dataclass creation
  - [x] Test _on_message callback parses order data and puts on queue
  - [x] Test _on_message with malformed data logs error and skips
  - [x] Test _on_message with non-dict input logs warning and skips
  - [x] Test _on_message updates last_message_timestamp
  - [x] Test _on_error triggers reconnection (set _running=True in test)
  - [x] Test _on_close triggers reconnection (set _running=True in test)
  - [x] Test exponential backoff sequence (1s, 2s, 4s, 8s, 16s, 30s cap)
  - [x] Test reconnect counter resets on success via _reconnect_success()
  - [x] Test trading_paused is NOT set on disconnect (WS-3 non-blocking)
  - [x] Test fallback_active set to True when backoff >10s
  - [x] Test fallback_active reset to False on reconnect success
  - [x] Test alert payload generated with ws_name="orders" when backoff >10s
  - [x] Test get_health() returns correct status dict including fallback_active
  - [x] Test heartbeat timeout detection after 60s no-message
  - [x] Test stop() sets _running to False and status to DISCONNECTED
  - [x] Test _enqueue_order drops oldest when queue full
  - [x] Test queue maxsize is 1000
  - [x] FyersDataSocket SDK mocked via lazy import inside _run_websocket (sys.modules pattern)

## Dev Notes

### Critical Architecture Requirements

**Connection Criticality — WS-3 is DIFFERENT from WS-1/WS-2:**
- WS-3 (Order Updates) is **NON-BLOCKING** — does NOT pause trading on disconnect
- Architecture explicitly states: `if ws_name in ["market_data", "depth"] and backoff > 10: self.pause_new_trades()`
- Note "orders" is NOT in that list — WS-3 has REST API fallback
- When WS-3 is down, set `fallback_active = True` so upstream can poll via REST instead
- Alert level is WARNING (not CRITICAL like WS-1/WS-2)

**Technology Stack:**
- **FYERS SDK:** `fyers_apiv3.fyersModel.FyersDataSocket` for WebSocket connection
- **Concurrency:** asyncio event loop for I/O + dedicated daemon thread for blocking FyersDataSocket
- **Queue:** `asyncio.Queue(maxsize=1000)` as buffer between WebSocket thread and async consumers
- **Dependencies:** BrokerManager.get_access_token() provides the authenticated token

**FyersDataSocket Configuration (same SDK as Stories 1.4/1.5):**
```python
from fyers_apiv3 import fyersModel

ws = fyersModel.FyersDataSocket(
    access_token=access_token,
    run_background=False,
    log_path=""
)
ws.subscribe(symbols=symbols, data_type="OrderUpdate")
ws.on_message = self._on_message
ws.on_error = self._on_error
ws.on_close = self._on_close
ws.connect()
```

**Order Update Message Format (expected from FYERS):**
- Each order update contains: order_id, symbol, status, filled_quantity, average_price, timestamp
- Status values: "pending", "filled", "partially_filled", "rejected", "cancelled"
- Consumed by future order management and position tracking stories

**Performance Targets:**
- Order status update latency: <2 seconds from broker to application
- Queue maxsize: 1000 (same as market data and depth)

### Patterns from Stories 1.4/1.5 — MUST REUSE

1. **Dedicated daemon thread** for blocking FyersDataSocket.connect()
2. **SDK import inside `_run_websocket()`** method for easy test mocking
3. **`loop.call_soon_threadsafe(self._enqueue_order, data)`** for thread→asyncio bridge
4. **`_enqueue_order()`** with drop-oldest on QueueFull (never block WS thread)
5. **Backoff formula: `min(2 ** attempts, 30)`** calculated BEFORE incrementing
6. **`_reconnect_success()`** called immediately after successful connection setup
7. **Alert payload dict** with event, ws_name, backoff_seconds, reconnect_attempts, timestamp
8. **`get_pending_alerts()` / `clear_pending_alerts()`** pattern
9. **`ConnectionStatus` enum** — import from websocket_manager.py (CONNECTED/DISCONNECTED/RECONNECTING)
10. **`get_health()` dict** with status, last_message_timestamp, reconnect_attempts
11. **Heartbeat timeout: >60s no-message** triggers reconnection check
12. **`_check_alert_threshold(backoff)`** accepts backoff as parameter (do NOT recalculate inside — Story 1.5 code review fix)

### Patterns to AVOID (from Stories 1.4/1.5 code reviews)

1. DO NOT create `_reconnect_success()` without calling it — call it in `_run_websocket()` after successful setup
2. DO NOT use `put_nowait()` directly from WS thread — use `loop.call_soon_threadsafe()`
3. DO NOT calculate backoff AFTER incrementing attempts (off-by-one)
4. DO NOT recalculate backoff inside `_check_alert_threshold()` — accept it as parameter
5. DO NOT leave unused imports in source or test files
6. DO NOT include fallback path calling `_enqueue_*()` directly when loop unavailable
7. DO NOT set `trading_paused = True` — WS-3 is non-blocking (use `fallback_active` instead)

### Key Difference from WS-1/WS-2

| Aspect | WS-1 (Market Data) | WS-2 (Depth) | WS-3 (Order Updates) |
|--------|--------------------|--------------|-----------------------|
| Criticality | CRITICAL PATH | CRITICAL PATH | NON-BLOCKING |
| Pause Trading | Yes (>10s) | Yes (>10s) | **No** |
| Fallback | None | None | **REST API polling** |
| Alert Level | CRITICAL | CRITICAL | **WARNING** |
| data_type | "SymbolUpdate" | "DepthUpdate" | **"OrderUpdate"** |
| Queue Name | tick_queue | depth_queue | **order_queue** |
| ws_name | "market_data" | "depth" | **"orders"** |
| Dynamic Subs | No | Yes | No |
| `trading_paused` | Yes | Yes | **No — use `fallback_active`** |

### Testing Conventions

- Mock FYERS SDK using lazy import pattern (import inside `_run_websocket()`)
- Use `AsyncMock` for async methods, `MagicMock` for sync
- Set `_running = True` and `_loop = asyncio.get_event_loop()` before testing `_on_error`/`_on_close`
- Use `await asyncio.sleep(0.1)` after `run_coroutine_threadsafe` to let event loop process
- Test queue backpressure with small `asyncio.Queue(maxsize=2)`
- Include test for non-dict input in `_on_message` (missed in Story 1.5 initial, added in review)
- Follow red-green-refactor cycle

### Project Structure Notes

- New file: `backend/services/order_websocket_manager.py`
- New file: `tests/test_order_websocket_manager.py`
- Import `ConnectionStatus` from `backend/services/websocket_manager.py` (reuse existing enum)
- No other modifications to existing files required
- Consumed by future order management stories (Epic 4: Risk Management)

### References

- [Source: _bmad-output/planning-artifacts/architecture.md - WS-3 Order Updates connection, NON-BLOCKING]
- [Source: _bmad-output/planning-artifacts/architecture.md - Connection Priority: WS-3 "Important but non-blocking - if down, fallback to REST API polling"]
- [Source: _bmad-output/planning-artifacts/architecture.md - Pause logic explicitly excludes "orders": ws_name in ["market_data", "depth"]]
- [Source: _bmad-output/planning-artifacts/architecture.md - Hybrid asyncio+threading concurrency model]
- [Source: _bmad-output/planning-artifacts/architecture.md - Exponential backoff reconnection strategy]
- [Source: _bmad-output/planning-artifacts/epics.md - Story 1.6 acceptance criteria]
- [Source: Story 1.4 - WebSocketManager patterns, code review fixes (HIGH-1: dead _reconnect_success, HIGH-2: thread-unsafe queue)]
- [Source: Story 1.4 - MEDIUM-1: backoff before increment, MEDIUM-2: unused imports, MEDIUM-3: test correctness]
- [Source: Story 1.5 - DepthWebSocketManager patterns, code review fix (HIGH-1: _check_trading_pause off-by-one)]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- RED phase: ImportError confirmed (module didn't exist)
- GREEN phase: 31/31 tests passed on first attempt (all Story 1.4/1.5 learnings applied proactively)
- Regression: 177 passed, 2 skipped, 0 regressions

### Completion Notes List

- Created OrderWebSocketManager class following same patterns as WebSocketManager (Story 1.4) and DepthWebSocketManager (Story 1.5)
- OrderUpdate dataclass for parsed order status updates (order_id, symbol, status, filled_quantity, average_price, timestamp, message)
- Parses id, symbol, status, filledQty, tradedPrice from FyersDataSocket messages
- Validates required fields (order_id, symbol, status) before queue insertion
- KEY DIFFERENCE: WS-3 is NON-BLOCKING — uses `fallback_active` instead of `trading_paused`
- No `_trading_paused` attribute exists (verified by test_init_no_trading_paused)
- `_check_alert_threshold(backoff)` accepts backoff as parameter (Story 1.5 code review fix applied)
- Alert payload uses ws_name="orders" at WARNING level (not CRITICAL)
- `fallback_active` property signals upstream to use REST API polling when WebSocket is down
- Reuses ConnectionStatus enum from websocket_manager.py (no duplication)
- All Story 1.4/1.5 code review fixes applied proactively
- 31 unit tests covering all 6 acceptance criteria

### Change Log

- 2026-03-07: Initial implementation of Story 1.6
- 2026-03-07: Code review fixes — 0 HIGH, 2 MEDIUM, 2 LOW issues resolved:
  - MEDIUM-1: Added test_on_message_minimal_valid_message for optional field defaults
  - MEDIUM-2: Added test_on_message_missing_status_skips for individual required field validation
  - LOW-1: Added comment noting FYERS SDK field names need integration testing verification
  - LOW-2: Fixed `if not order_id` to `if order_id is None` to handle numeric ID edge case
  - Added 2 tests (33 total)

### File List

- backend/services/order_websocket_manager.py (NEW, modified in review)
- tests/test_order_websocket_manager.py (NEW, modified in review)
