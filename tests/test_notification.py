"""
Tests for Telegram and Discord notification services (Story 1.8).
"""

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.services.notification import (
    DiscordAlerter,
    NotificationManager,
    TelegramAlerter,
)


# --- TelegramAlerter Tests ---


class TestTelegramAlerterSendAlert:
    """Tests for TelegramAlerter.send_alert()."""

    @pytest.mark.asyncio
    async def test_send_alert_calls_bot_send_message(self):
        """send_alert() should call bot.send_message with correct chat_id and message."""
        alerter = TelegramAlerter(bot_token="test_token", chat_id="12345")
        alerter.bot = AsyncMock()

        await alerter.send_alert("System failure detected")

        alerter.bot.send_message.assert_called_once()
        call_kwargs = alerter.bot.send_message.call_args
        assert call_kwargs.kwargs["chat_id"] == "12345"
        assert "ALERT" in call_kwargs.kwargs["text"]
        assert "System failure detected" in call_kwargs.kwargs["text"]
        assert "parse_mode" not in call_kwargs.kwargs or call_kwargs.kwargs.get("parse_mode") is None

    @pytest.mark.asyncio
    async def test_send_alert_logs_warning_on_failure(self, caplog):
        """send_alert() should log WARNING and not raise on TelegramError."""
        alerter = TelegramAlerter(bot_token="test_token", chat_id="12345")
        alerter.bot = AsyncMock()
        alerter.bot.send_message.side_effect = Exception("Network error")

        with caplog.at_level(logging.WARNING):
            await alerter.send_alert("test")  # Should not raise

        assert any("Failed to send Telegram" in r.message for r in caplog.records)


class TestTelegramAlerterSendWarning:
    """Tests for TelegramAlerter.send_warning()."""

    @pytest.mark.asyncio
    async def test_send_warning_formats_with_prefix(self):
        """send_warning() should include WARNING prefix in message."""
        alerter = TelegramAlerter(bot_token="test_token", chat_id="12345")
        alerter.bot = AsyncMock()

        await alerter.send_warning("High API latency detected")

        alerter.bot.send_message.assert_called_once()
        text = alerter.bot.send_message.call_args.kwargs["text"]
        assert "WARNING" in text
        assert "High API latency detected" in text


class TestTelegramAlerterSendTradeAlert:
    """Tests for TelegramAlerter.send_trade_alert()."""

    @pytest.mark.asyncio
    async def test_send_trade_alert_formats_all_fields(self):
        """send_trade_alert() should format message with all trade data fields."""
        alerter = TelegramAlerter(bot_token="test_token", chat_id="12345")
        alerter.bot = AsyncMock()

        trade_data = {
            "executed": True,
            "action": "BUY",
            "symbol": "RELIANCE",
            "timeframe": "5m",
            "pattern": "Bullish Engulfing",
            "confidence": 78,
            "entry_price": 2450.50,
            "sl_price": 2430.00,
            "target_price": 2490.00,
            "risk_amount": 1025.00,
        }
        await alerter.send_trade_alert(trade_data)

        alerter.bot.send_message.assert_called_once()
        text = alerter.bot.send_message.call_args.kwargs["text"]
        assert "RELIANCE" in text
        assert "5m" in text
        assert "Bullish Engulfing" in text
        assert "78" in text
        assert "2450" in text
        assert "Executed" in text

    @pytest.mark.asyncio
    async def test_send_trade_alert_skipped_trade(self):
        """send_trade_alert() should show skip reason for non-executed trades."""
        alerter = TelegramAlerter(bot_token="test_token", chat_id="12345")
        alerter.bot = AsyncMock()

        trade_data = {
            "executed": False,
            "action": "BUY",
            "symbol": "TCS",
            "timeframe": "15m",
            "pattern": "Hammer",
            "confidence": 45,
            "entry_price": 3800.00,
            "sl_price": 3780.00,
            "target_price": 3850.00,
            "risk_amount": 500.00,
            "skip_reason": "Low confidence",
        }
        await alerter.send_trade_alert(trade_data)

        text = alerter.bot.send_message.call_args.kwargs["text"]
        assert "Skipped" in text
        assert "Low confidence" in text


class TestTelegramAlerterSendDailySummary:
    """Tests for TelegramAlerter.send_daily_summary()."""

    @pytest.mark.asyncio
    async def test_send_daily_summary_formats_all_fields(self):
        """send_daily_summary() should format P&L, win rate, and trade count."""
        alerter = TelegramAlerter(bot_token="test_token", chat_id="12345")
        alerter.bot = AsyncMock()

        summary = {
            "date": "2026-03-07",
            "total_trades": 5,
            "winners": 3,
            "win_rate": 60.0,
            "losers": 2,
            "total_pnl": 12500.50,
            "best_trade": 8000.00,
            "worst_trade": -3000.00,
            "avg_pnl": 2500.10,
            "ops_peak": 4,
            "max_drawdown_pct": 1.2,
        }
        await alerter.send_daily_summary(summary)

        alerter.bot.send_message.assert_called_once()
        text = alerter.bot.send_message.call_args.kwargs["text"]
        assert "Daily Summary" in text
        assert "2026-03-07" in text
        assert "5" in text  # total_trades
        assert "60" in text  # win_rate
        assert "12,500" in text  # total_pnl formatted


# --- DiscordAlerter Tests ---


class TestDiscordAlerterSendAlert:
    """Tests for DiscordAlerter.send_alert()."""

    @pytest.mark.asyncio
    async def test_send_alert_calls_webhook_execute(self):
        """send_alert() should create DiscordWebhook and call execute()."""
        alerter = DiscordAlerter(webhook_url="https://discord.com/api/webhooks/test")

        with patch(
            "backend.services.notification.DiscordWebhook"
        ) as mock_webhook_cls:
            mock_webhook = MagicMock()
            mock_webhook_cls.return_value = mock_webhook

            await alerter.send_alert("Critical failure")

            mock_webhook_cls.assert_called_once()
            assert "Critical failure" in mock_webhook_cls.call_args.kwargs["content"]
            mock_webhook.execute.assert_called_once()

    @pytest.mark.asyncio
    async def test_send_alert_logs_warning_on_failure(self, caplog):
        """send_alert() should log WARNING and not raise on webhook failure."""
        alerter = DiscordAlerter(webhook_url="https://discord.com/api/webhooks/test")

        with patch(
            "backend.services.notification.DiscordWebhook"
        ) as mock_webhook_cls:
            mock_webhook_cls.return_value.execute.side_effect = Exception("HTTP error")

            with caplog.at_level(logging.WARNING):
                await alerter.send_alert("test")  # Should not raise

            assert any(
                "Failed to send Discord" in r.message for r in caplog.records
            )


class TestDiscordAlerterSendTradeAlert:
    """Tests for DiscordAlerter.send_trade_alert()."""

    @pytest.mark.asyncio
    async def test_send_trade_alert_formats_fields(self):
        """send_trade_alert() should format trade data in Discord message."""
        alerter = DiscordAlerter(webhook_url="https://discord.com/api/webhooks/test")

        with patch(
            "backend.services.notification.DiscordWebhook"
        ) as mock_webhook_cls:
            mock_webhook_cls.return_value = MagicMock()

            await alerter.send_trade_alert(
                {
                    "executed": True,
                    "action": "BUY",
                    "symbol": "INFY",
                    "timeframe": "15m",
                    "pattern": "Morning Star",
                    "confidence": 82,
                    "entry_price": 1500,
                    "sl_price": 1480,
                    "target_price": 1540,
                    "risk_amount": 200,
                }
            )

            content = mock_webhook_cls.call_args.kwargs["content"]
            assert "INFY" in content
            assert "Morning Star" in content
            assert "82" in content
            assert "Executed" in content


class TestDiscordAlerterSendDailySummary:
    """Tests for DiscordAlerter.send_daily_summary()."""

    @pytest.mark.asyncio
    async def test_send_daily_summary_formats_fields(self):
        """send_daily_summary() should format summary data in Discord message."""
        alerter = DiscordAlerter(webhook_url="https://discord.com/api/webhooks/test")

        with patch(
            "backend.services.notification.DiscordWebhook"
        ) as mock_webhook_cls:
            mock_webhook_cls.return_value = MagicMock()

            await alerter.send_daily_summary(
                {
                    "date": "2026-03-07",
                    "total_trades": 3,
                    "winners": 2,
                    "win_rate": 66.7,
                    "losers": 1,
                    "total_pnl": 5000.00,
                    "best_trade": 4000.00,
                    "worst_trade": -1000.00,
                    "avg_pnl": 1666.67,
                    "ops_peak": 3,
                    "max_drawdown_pct": 0.8,
                }
            )

            content = mock_webhook_cls.call_args.kwargs["content"]
            assert "Daily Summary" in content
            assert "2026-03-07" in content
            assert "3" in content  # total_trades
            assert "5,000" in content  # total_pnl formatted


# --- NotificationManager Tests ---


class TestNotificationManager:
    """Tests for NotificationManager orchestration."""

    @pytest.mark.asyncio
    async def test_dispatches_to_both_channels(self):
        """NotificationManager should send to both Telegram and Discord."""
        telegram = TelegramAlerter(bot_token="token", chat_id="123")
        telegram.bot = AsyncMock()
        discord = DiscordAlerter(webhook_url="https://discord.com/api/webhooks/test")

        manager = NotificationManager(telegram=telegram, discord=discord)

        with patch(
            "backend.services.notification.DiscordWebhook"
        ) as mock_webhook_cls:
            mock_webhook_cls.return_value = MagicMock()
            await manager.send_alert("Both channels test")

        telegram.bot.send_message.assert_called_once()

    @pytest.mark.asyncio
    async def test_continues_when_telegram_fails(self, caplog):
        """NotificationManager should continue to Discord when Telegram fails."""
        telegram = TelegramAlerter(bot_token="token", chat_id="123")
        telegram.bot = AsyncMock()
        telegram.bot.send_message.side_effect = Exception("Telegram down")
        discord = DiscordAlerter(webhook_url="https://discord.com/api/webhooks/test")

        manager = NotificationManager(telegram=telegram, discord=discord)

        with patch(
            "backend.services.notification.DiscordWebhook"
        ) as mock_webhook_cls:
            mock_webhook = MagicMock()
            mock_webhook_cls.return_value = mock_webhook

            with caplog.at_level(logging.WARNING):
                await manager.send_alert("Failover test")

            # Discord should still be called even though Telegram failed
            mock_webhook.execute.assert_called_once()

    @pytest.mark.asyncio
    async def test_continues_when_discord_fails(self, caplog):
        """NotificationManager should succeed with Telegram when Discord fails."""
        telegram = TelegramAlerter(bot_token="token", chat_id="123")
        telegram.bot = AsyncMock()
        discord = DiscordAlerter(webhook_url="https://discord.com/api/webhooks/test")

        manager = NotificationManager(telegram=telegram, discord=discord)

        with patch(
            "backend.services.notification.DiscordWebhook"
        ) as mock_webhook_cls:
            mock_webhook_cls.return_value.execute.side_effect = Exception(
                "Discord down"
            )

            with caplog.at_level(logging.WARNING):
                await manager.send_alert("Discord fail test")

        # Telegram should have been called successfully
        telegram.bot.send_message.assert_called_once()

    @pytest.mark.asyncio
    async def test_skips_discord_when_url_is_none(self):
        """NotificationManager should skip Discord when discord is None."""
        telegram = TelegramAlerter(bot_token="token", chat_id="123")
        telegram.bot = AsyncMock()

        manager = NotificationManager(telegram=telegram, discord=None)

        await manager.send_alert("Telegram only test")

        telegram.bot.send_message.assert_called_once()

    @pytest.mark.asyncio
    async def test_all_methods_do_not_raise(self, caplog):
        """All NotificationManager methods should never raise exceptions."""
        telegram = TelegramAlerter(bot_token="token", chat_id="123")
        telegram.bot = AsyncMock()
        telegram.bot.send_message.side_effect = Exception("Always fails")

        manager = NotificationManager(telegram=telegram, discord=None)

        with caplog.at_level(logging.WARNING):
            await manager.send_alert("test")
            await manager.send_warning("test")
            await manager.send_trade_alert(
                {
                    "executed": True,
                    "action": "BUY",
                    "symbol": "TEST",
                    "timeframe": "5m",
                    "pattern": "Test",
                    "confidence": 50,
                    "entry_price": 100,
                    "sl_price": 95,
                    "target_price": 110,
                    "risk_amount": 50,
                }
            )
            await manager.send_daily_summary(
                {
                    "date": "2026-03-07",
                    "total_trades": 0,
                    "winners": 0,
                    "win_rate": 0,
                    "losers": 0,
                    "total_pnl": 0,
                    "best_trade": 0,
                    "worst_trade": 0,
                    "avg_pnl": 0,
                    "ops_peak": 0,
                    "max_drawdown_pct": 0,
                }
            )
        # If we got here, no exceptions were raised


# --- Alert Dispatcher Tests ---


class TestDispatchPendingAlerts:
    """Tests for dispatch_pending_alerts() utility."""

    @pytest.mark.asyncio
    async def test_polls_all_services_and_dispatches(self):
        """dispatch_pending_alerts() should poll all services and send alerts."""
        from backend.utils.alert_dispatcher import dispatch_pending_alerts

        # Create mock services with pending alerts
        broker_manager = MagicMock()
        broker_manager.get_pending_alerts.return_value = [
            {
                "event": "broker_failover",
                "from_broker": "fyers",
                "to_broker": "zerodha",
                "primary_error": "Auth failed",
                "timestamp": "2026-03-07T10:00:00Z",
            }
        ]

        ws_manager = MagicMock()
        ws_manager.get_pending_alerts.return_value = []

        depth_manager = MagicMock()
        depth_manager.get_pending_alerts.return_value = []

        order_manager = MagicMock()
        order_manager.get_pending_alerts.return_value = []

        # Create mock notification manager
        notification_manager = AsyncMock()

        await dispatch_pending_alerts(
            notification_manager=notification_manager,
            broker_manager=broker_manager,
            ws_manager=ws_manager,
            depth_manager=depth_manager,
            order_manager=order_manager,
        )

        # Should have called send_alert for the broker_failover event
        notification_manager.send_alert.assert_called_once()
        call_text = notification_manager.send_alert.call_args[0][0]
        assert "broker_failover" in call_text or "failover" in call_text.lower()

    @pytest.mark.asyncio
    async def test_clears_alerts_after_dispatch(self):
        """dispatch_pending_alerts() should call clear_pending_alerts() on each service."""
        from backend.utils.alert_dispatcher import dispatch_pending_alerts

        broker_manager = MagicMock()
        broker_manager.get_pending_alerts.return_value = []

        ws_manager = MagicMock()
        ws_manager.get_pending_alerts.return_value = []

        depth_manager = MagicMock()
        depth_manager.get_pending_alerts.return_value = []

        order_manager = MagicMock()
        order_manager.get_pending_alerts.return_value = []

        notification_manager = AsyncMock()

        await dispatch_pending_alerts(
            notification_manager=notification_manager,
            broker_manager=broker_manager,
            ws_manager=ws_manager,
            depth_manager=depth_manager,
            order_manager=order_manager,
        )

        broker_manager.clear_pending_alerts.assert_called_once()
        ws_manager.clear_pending_alerts.assert_called_once()
        depth_manager.clear_pending_alerts.assert_called_once()
        order_manager.clear_pending_alerts.assert_called_once()
