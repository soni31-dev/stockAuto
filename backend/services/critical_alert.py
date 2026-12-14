"""Operator alerts for conditions that need a human (real money at risk).

Always logs at CRITICAL; additionally notifies Telegram (and Discord when a
webhook is configured). Repeats of the same ``key`` within the window are
logged but not re-sent, so a 5-minute scan loop doesn't spam the channel.
Never raises: alerting must not break the path that is reporting a failure.
"""

from __future__ import annotations

import asyncio
import logging
import time

logger = logging.getLogger(__name__)

REPEAT_WINDOW_SECONDS = 15 * 60
SEND_TIMEOUT_SECONDS = 10

_last_sent: dict[str, float] = {}


async def send_critical_alert(key: str, message: str) -> None:
    logger.critical("%s", message)

    now = time.monotonic()
    last = _last_sent.get(key)
    if last is not None and now - last < REPEAT_WINDOW_SECONDS:
        return
    _last_sent[key] = now
    await deliver(message)


async def deliver(message: str) -> bool:
    """Send it to Telegram (and Discord) now. True only if Telegram took it."""
    try:
        from backend.core.config import get_settings
        from backend.services.notification import DiscordAlerter, TelegramAlerter

        settings = get_settings()
        if not (settings.telegram_bot_token and settings.telegram_chat_id):
            logger.error("Alert not delivered — Telegram is not configured: %s", message)
            return False
        telegram = TelegramAlerter(settings.telegram_bot_token, settings.telegram_chat_id)
        if settings.discord_webhook_url:
            try:
                await asyncio.wait_for(DiscordAlerter(settings.discord_webhook_url)
                                       .send_alert(message), SEND_TIMEOUT_SECONDS)
            except Exception as exc:
                logger.warning("Discord alert failed: %s", exc)
        # Telegram must have taken it: send_alert raises if it didn't.
        await asyncio.wait_for(telegram.send_alert(message), SEND_TIMEOUT_SECONDS)
        return True
    except Exception as exc:
        logger.error("Alert delivery failed: %s", exc)
        return False
