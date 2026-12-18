"""
Telegram and Discord notification services for the Stock Automation Trading System.

Provides:
- TelegramAlerter: Sends alerts via Telegram Bot API (primary channel)
- DiscordAlerter: Sends alerts via Discord webhook (secondary/optional channel)
- NotificationManager: Orchestrates sending to both channels with graceful failure
"""

import asyncio
import logging
from typing import Optional

from discord_webhook import DiscordWebhook
from telegram import Bot

logger = logging.getLogger(__name__)


class TelegramAlerter:
    """Telegram bot for real-time alerts."""

    def __init__(self, bot_token: str, chat_id: str):
        self.bot = Bot(token=bot_token)
        self.chat_id = chat_id

    async def send_trade_alert(self, trade_data: dict) -> None:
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
            f"{'Executed' if trade_data['executed'] else 'Skipped: ' + trade_data.get('skip_reason', 'N/A')}"
        )
        await self._send(message)

    async def send_daily_summary(self, summary: dict) -> None:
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

    async def send_alert(self, message: str) -> None:
        """Send critical alert (errors, kill switch, WebSocket down).

        Raises if Telegram didn't take it: whether alerts arrive is checked.
        """
        await self.bot.send_message(chat_id=self.chat_id, text=f"🔴 ALERT:\n{message}")

    async def send_warning(self, message: str) -> None:
        """Send warning (approaching limits, degraded performance)."""
        await self._send(f"⚠️ WARNING:\n{message}")

    async def _send(self, message: str) -> None:
        """Internal send with error handling."""
        try:
            await self.bot.send_message(
                chat_id=self.chat_id,
                text=message,
            )
        except Exception as e:
            logger.warning("Failed to send Telegram message: %s", e)


class DiscordAlerter:
    """Discord webhook for alerts (secondary channel)."""

    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url

    async def send_alert(self, message: str) -> None:
        """Send critical alert via Discord webhook."""
        await self._send(f"🔴 **ALERT:**\n{message}")

    async def send_warning(self, message: str) -> None:
        """Send warning via Discord webhook."""
        await self._send(f"⚠️ **WARNING:**\n{message}")

    async def send_trade_alert(self, trade_data: dict) -> None:
        """Send trade alert via Discord webhook."""
        executed = trade_data["executed"]
        message = (
            f"{'✅' if executed else '⏭️'} "
            f"{trade_data['action']} **{trade_data['symbol']}** {trade_data['timeframe']}\n"
            f"Pattern: {trade_data['pattern']}\n"
            f"Confidence: {trade_data['confidence']}/100\n"
            f"{'Executed' if executed else 'Skipped: ' + trade_data.get('skip_reason', 'N/A')}"
        )
        await self._send(message)

    async def send_daily_summary(self, summary: dict) -> None:
        """Send daily summary via Discord webhook."""
        message = (
            f"📊 **Daily Summary - {summary['date']}**\n\n"
            f"Total Trades: {summary['total_trades']}\n"
            f"Winners: {summary['winners']} ({summary['win_rate']}%)\n"
            f"Total P&L: ₹{summary['total_pnl']:,.2f}\n"
            f"Max DD: {summary['max_drawdown_pct']}%"
        )
        await self._send(message)

    async def _send(self, content: str) -> None:
        """Internal send via webhook with error handling."""
        try:
            webhook = DiscordWebhook(url=self.webhook_url, content=content)
            await asyncio.to_thread(webhook.execute)
        except Exception as e:
            logger.warning("Failed to send Discord message: %s", e)


class NotificationManager:
    """Orchestrates sending notifications to all configured channels."""

    def __init__(
        self,
        telegram: TelegramAlerter,
        discord: Optional[DiscordAlerter] = None,
    ):
        self.telegram = telegram
        self.discord = discord

    async def send_alert(self, message: str) -> None:
        """Send critical alert to all channels independently."""
        tasks = [self.telegram.send_alert(message)]
        if self.discord:
            tasks.append(self.discord.send_alert(message))
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.warning("Notification channel %d failed in send_alert: %s", i, result)

    async def send_warning(self, message: str) -> None:
        """Send warning to all channels independently."""
        tasks = [self.telegram.send_warning(message)]
        if self.discord:
            tasks.append(self.discord.send_warning(message))
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.warning("Notification channel %d failed in send_warning: %s", i, result)

    async def send_trade_alert(self, trade_data: dict) -> None:
        """Send trade alert to all channels independently."""
        tasks = [self.telegram.send_trade_alert(trade_data)]
        if self.discord:
            tasks.append(self.discord.send_trade_alert(trade_data))
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.warning("Notification channel %d failed in send_trade_alert: %s", i, result)

    async def send_daily_summary(self, summary: dict) -> None:
        """Send daily summary to all channels independently."""
        tasks = [self.telegram.send_daily_summary(summary)]
        if self.discord:
            tasks.append(self.discord.send_daily_summary(summary))
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.warning("Notification channel %d failed in send_daily_summary: %s", i, result)
