# Story 1.8: Telegram and Discord Alert Integration

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a trader,
I want critical alerts sent to Telegram and Discord,
so that I'm notified of errors, opportunities, and system status.

## Acceptance Criteria

1. **Given** Telegram bot token and Discord webhook are configured
   **When** an ERROR-level event occurs (authentication failure, order rejection, kill switch activation)
   **Then** an alert is sent to both Telegram and Discord within 5 seconds
   **And** the message includes event type, timestamp, and relevant context

2. **Given** a pattern detection signal is generated
   **When** the signal is at INFO level
   **Then** a notification is sent with the confidence score, symbol, timeframe, and pattern name

3. **Given** the trading day has ended
   **When** the time reaches 3:30 PM IST
   **Then** a daily summary is sent containing P&L, win rate, and trade count

4. **Given** any alert delivery fails (network error, API timeout, invalid credentials)
   **When** Telegram or Discord send fails
   **Then** the failure is logged as WARNING
   **And** the main trading loop continues uninterrupted

## Tasks / Subtasks

- [x] Create `backend/services/notification.py` with `TelegramAlerter` and `DiscordAlerter` (AC: #1, #2, #3, #4)
  - [x] Implement `TelegramAlerter` class using `python-telegram-bot==20.7` (`telegram.Bot`)
  - [x] Implement `DiscordAlerter` class using `discord-webhook==1.3.0` (`discord_webhook.DiscordWebhook`)
  - [x] Implement `NotificationManager` that orchestrates both channels
  - [x] Implement `send_alert(message)` for ERROR-level critical alerts (🔴 prefix)
  - [x] Implement `send_warning(message)` for WARNING-level alerts (⚠️ prefix)
  - [x] Implement `send_trade_alert(trade_data)` for pattern detection / trade execution (AC: #2)
  - [x] Implement `send_daily_summary(summary)` for 3:30 PM IST daily report (AC: #3)
  - [x] All methods are `async def` with `try/except` that logs WARNING on failure (AC: #4)

- [x] Create alert polling utility (AC: #1)
  - [x] Create `backend/utils/alert_dispatcher.py` with `dispatch_pending_alerts()` async function
  - [x] Poll `get_pending_alerts()` from all 4 services: `BrokerManager`, `WebSocketManager`, `DepthWebSocketManager`, `OrderWebSocketManager`
  - [x] Map alert event types to notification methods (e.g., `websocket_disconnect` → `send_alert()`)
  - [x] Call `clear_pending_alerts()` after successful dispatch

- [x] Create automated tests (AC: #1, #2, #3, #4)
  - [x] Create `tests/test_notification.py` with unit tests
  - [x] Test `TelegramAlerter.send_alert()` calls `bot.send_message()` with correct params (mock `telegram.Bot`)
  - [x] Test `TelegramAlerter.send_trade_alert()` formats message with all trade fields
  - [x] Test `TelegramAlerter.send_daily_summary()` formats summary with P&L, win rate, trades
  - [x] Test `DiscordAlerter.send_alert()` calls webhook `execute()` with correct content
  - [x] Test `NotificationManager` dispatches to both channels
  - [x] Test `NotificationManager` continues when Telegram fails but Discord succeeds (and vice versa)
  - [x] Test all methods log WARNING on failure and do not raise
  - [x] Test `NotificationManager` skips Discord when `discord_webhook_url` is None
  - [x] Test `dispatch_pending_alerts()` polls all 4 services and dispatches alerts
  - [x] Test `dispatch_pending_alerts()` calls `clear_pending_alerts()` after dispatch

## Dev Notes

### Critical Architecture Requirements

**Technology Stack:**
- **Telegram:** `python-telegram-bot==20.7` (already in requirements.txt) — use `telegram.Bot` for async message sending
- **Discord:** `discord-webhook==1.3.0` (already in requirements.txt) — use `discord_webhook.DiscordWebhook` for webhook posts
- **Both libraries are already installed** — do NOT add new dependencies

**IMPORTANT: Library Usage**
- `python-telegram-bot` v20.x is fully async. Use `from telegram import Bot` and `from telegram.error import TelegramError`
- `discord-webhook` v1.3.0 is synchronous by default. Use `DiscordWebhook(url=...).execute()` in a thread executor (`asyncio.to_thread`) or use the `execute()` method directly since it's a simple HTTP POST
- Do NOT use `discord.py` — the project uses `discord-webhook` which is a lightweight webhook-only library

**TelegramAlerter Class (from architecture.md):**
```python
from telegram import Bot
from telegram.error import TelegramError

class TelegramAlerter:
    """Telegram bot for real-time alerts."""

    def __init__(self, bot_token: str, chat_id: str):
        self.bot = Bot(token=bot_token)
        self.chat_id = chat_id

    async def send_trade_alert(self, trade_data: dict):
        """Alert on trade execution/skip."""
        message = (
            f"{'✅' if trade_data['executed'] else '⏭️'} "
            f"{trade_data['action']} {trade_data['symbol']} {trade_data['timeframe']}\n"
            f"Pattern: {trade_data['pattern']}\n"
            f"Confidence: {trade_data['confidence']}/100\n"
            f"Entry: ₹{trade_data['entry_price']}\n"
            f"SL: ₹{trade_data['sl_price']}\n"
            f"Target: ₹{trade_data['target_price']}\n"
            f"Risk: ₹{trade_data['risk_amount']}\n"
            f"{'Executed' if trade_data['executed'] else f'Skipped: {trade_data[\"skip_reason\"]}'}"
        )
        await self._send(message)

    async def send_daily_summary(self, summary: dict):
        """Send end-of-day P&L summary."""
        message = (
            f"📊 Daily Summary - {summary['date']}\n\n"
            f"Total Trades: {summary['total_trades']}\n"
            f"Winners: {summary['winners']} ({summary['win_rate']}%)\n"
            f"Losers: {summary['losers']}\n"
            f"Total P&L: ₹{summary['total_pnl']:,.2f}\n"
            f"Best Trade: ₹{summary['best_trade']:,.2f}\n"
            f"Worst Trade: ₹{summary['worst_trade']:,.2f}\n"
            f"Avg P&L: ₹{summary['avg_pnl']:,.2f}\n\n"
            f"OPS Peak: {summary['ops_peak']}/8\n"
            f"Max DD: {summary['max_drawdown_pct']}%"
        )
        await self._send(message)

    async def send_alert(self, message: str):
        """Send critical alert (errors, kill switch, WebSocket down)."""
        await self._send(f"🔴 ALERT:\n{message}")

    async def send_warning(self, message: str):
        """Send warning (approaching limits, degraded performance)."""
        await self._send(f"⚠️ WARNING:\n{message}")

    async def _send(self, message: str):
        """Internal send with error handling."""
        try:
            await self.bot.send_message(
                chat_id=self.chat_id,
                text=message,
                parse_mode='HTML'
            )
        except TelegramError as e:
            logger.error(f"Failed to send Telegram message: {e}")
```

**Alert Priority Levels (from architecture.md):**
```
CRITICAL (→ send_alert with 🔴):
- Kill switch activated
- WebSocket disconnected >10s
- Daily loss limit approaching (2.5%)
- Broker API failures (3 consecutive)

WARNING (→ send_warning with ⚠️):
- High API latency (>1000ms)
- WebSocket reconnection
- Configuration parameter changed

INFO (→ send_trade_alert):
- Trade executed/skipped with reasoning
- Pattern detection with confidence score

SCHEDULED (→ send_daily_summary):
- Daily P&L summary at 3:30 PM IST
- Pre-market setup complete at 9:00 AM
```

**Configuration (already in backend/core/config.py lines 41-46):**
```python
# Telegram (Story 1.8)
telegram_bot_token: str = ""
telegram_chat_id: str = ""

# Discord (Optional, Story 1.8)
discord_webhook_url: Optional[str] = None
```

**Environment Variables (already in config/.env.template lines 30-33):**
```
TELEGRAM_BOT_TOKEN=<your_telegram_bot_token>
TELEGRAM_CHAT_ID=<your_telegram_chat_id>
DISCORD_WEBHOOK_URL=<your_discord_webhook_url>
```

### Existing Alert Infrastructure (MUST integrate with)

Four services already generate alert payloads via `get_pending_alerts()` / `clear_pending_alerts()`:

1. **BrokerManager** (`backend/services/broker_manager.py` lines 69-76, 122-128):
   - Alert: `{"event": "broker_failover", "from_broker": str, "to_broker": str, "primary_error": str, "timestamp": ISO8601}`

2. **WebSocketManager** (`backend/services/websocket_manager.py` lines 258-265, 293-299):
   - Alert: `{"event": "websocket_disconnect", "ws_name": "market_data", "backoff_seconds": int, "reconnect_attempts": int, "timestamp": ISO8601}`

3. **DepthWebSocketManager** (`backend/services/depth_websocket_manager.py` lines 269-276, 325-331):
   - Alert: `{"event": "websocket_disconnect", "ws_name": "depth", ...}`

4. **OrderWebSocketManager** (`backend/services/order_websocket_manager.py` lines 260-267, 295-301):
   - Alert: `{"event": "websocket_disconnect", "ws_name": "orders", ...}`

**All use identical interface pattern:**
```python
def get_pending_alerts(self) -> list[dict]:
    """Return pending alert payloads (for Story 1.8 Telegram integration)."""
    return list(self._pending_alerts)

def clear_pending_alerts(self) -> None:
    """Clear all pending alerts after dispatch."""
    self._pending_alerts.clear()
```

### Patterns to Follow

1. **Graceful failure pattern** (from Story 1.7 `audit_trade_decision()`): Catch all exceptions, log WARNING, never raise — alert failure must NEVER crash the trading system
2. **Async pattern**: All notification methods must be `async def` for non-blocking operation
3. **Config access**: Use `from backend.core.config import get_settings` to get telegram/discord credentials
4. **Logging**: Use `logging.getLogger(__name__)` — root logger is already configured with JSON formatting (Story 1.7)
5. **Discord is optional**: Skip Discord dispatch if `discord_webhook_url` is None/empty
6. **Telegram is primary**: Telegram is the primary channel; Discord is secondary/optional

### Patterns to AVOID

1. DO NOT use `discord.py` library — project uses `discord-webhook` (lightweight webhook-only library)
2. DO NOT create database models — this story is purely notification, no persistence needed
3. DO NOT import or modify existing service files — notification is a standalone service that reads alert payloads
4. DO NOT implement scheduling (3:30 PM daily summary) — just implement the `send_daily_summary()` method; scheduling is a future story concern
5. DO NOT use synchronous HTTP calls in the async context — wrap `discord-webhook` calls with `asyncio.to_thread()` if needed
6. DO NOT create retry/queue mechanisms — architecture defers this to post-MVP phases

### Project Structure Notes

- `backend/services/notification.py` (new) — Aligns with architecture.md project structure
- `backend/utils/alert_dispatcher.py` (new) — Utility for polling and dispatching pending alerts
- `tests/test_notification.py` (new) — Following existing test naming pattern (`tests/test_*.py`)
- No changes to existing files required

### References

- [Source: _bmad-output/planning-artifacts/architecture.md - Section 6.4: Monitoring & Alerting]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 2497-2557: TelegramAlerter class]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 2560-2583: Alert priority levels]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 4054: notification.py file location]
- [Source: _bmad-output/planning-artifacts/epics.md - Lines 419-433: Story 1.8 acceptance criteria]
- [Source: backend/core/config.py - Lines 41-46: telegram/discord config fields]
- [Source: backend/services/broker_manager.py - Lines 69-76, 122-128: alert payload pattern]
- [Source: backend/services/websocket_manager.py - Lines 258-265, 293-299: alert payload pattern]

## Dev Agent Record

### Implementation Plan

- Implemented `TelegramAlerter` following architecture.md spec with `telegram.Bot` async API
- Implemented `DiscordAlerter` using `discord_webhook.DiscordWebhook` with `asyncio.to_thread()` for async wrapping
- Created `NotificationManager` that orchestrates both channels independently — each channel's failure is isolated
- Created `dispatch_pending_alerts()` that polls all 4 existing services' `get_pending_alerts()` and maps event types to notification methods
- All methods use graceful failure pattern (catch Exception, log WARNING, never raise)

### Debug Log

- **Issue:** F-string with nested escaped quotes (`f'Skipped: {trade_data[\"skip_reason\"]}'`) caused `SyntaxError` in Python 3.14
- **Fix:** Changed to string concatenation: `'Skipped: ' + trade_data.get('skip_reason', 'N/A')`

### Completion Notes

- All 3 tasks and 23 subtasks completed
- 17 tests total in test_notification.py (14 original + 3 from code review)
- Full regression suite: 217 passed, 2 skipped, 0 failed
- No changes to any existing service files — notification is standalone
- Discord webhook calls wrapped with `asyncio.to_thread()` for non-blocking execution

### File List

- `backend/services/notification.py` (new) - TelegramAlerter, DiscordAlerter, NotificationManager
- `backend/utils/alert_dispatcher.py` (new) - dispatch_pending_alerts(), _dispatch_alert() utility
- `tests/test_notification.py` (new) - 14 unit tests for notification system

## Change Log

- 2026-03-07: Story created with comprehensive context from architecture, epics, and codebase analysis. Previous story (1.7) learnings incorporated.
- 2026-03-07: Implemented TelegramAlerter, DiscordAlerter, NotificationManager, and alert dispatcher with 14 comprehensive tests. All acceptance criteria satisfied.
- 2026-03-07: Code review fixes - Removed `parse_mode='HTML'` to prevent message rejection from unescaped special characters, removed redundant `TelegramError` catch, added 3 tests (send_warning, Discord send_trade_alert, Discord send_daily_summary).
