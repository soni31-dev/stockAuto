"""
Alert dispatcher utility for polling pending alerts from services
and dispatching them via the notification system.
"""

import logging
from enum import Enum

logger = logging.getLogger(__name__)


class AlertLevel(str, Enum):
    RED = "RED"        # Critical: crash, SL failure, kill switch
    YELLOW = "YELLOW"  # Warnings: trade events, entry, exit, SL hit
    GREEN = "GREEN"    # Info: startup, daily report, config change


async def dispatch_pending_alerts(
    notification_manager,
    broker_manager=None,
    ws_manager=None,
    depth_manager=None,
    order_manager=None,
) -> None:
    """
    Poll pending alerts from all services and dispatch via NotificationManager.

    Each service's alerts are dispatched, then cleared regardless of send success.
    Failures are logged but never raised.
    """
    services = [
        ("broker_manager", broker_manager),
        ("ws_manager", ws_manager),
        ("depth_manager", depth_manager),
        ("order_manager", order_manager),
    ]

    for service_name, service in services:
        if service is None:
            continue

        try:
            alerts = service.get_pending_alerts()
            for alert in alerts:
                event = alert.get("event", "unknown")
                await _dispatch_alert(notification_manager, alert, event)
        except Exception as e:
            logger.warning(
                "Failed to poll alerts from %s: %s", service_name, e
            )
        finally:
            try:
                service.clear_pending_alerts()
            except Exception as e:
                logger.warning(
                    "Failed to clear alerts for %s: %s", service_name, e
                )


async def _dispatch_alert(notification_manager, alert: dict, event: str) -> None:
    """Map alert event type to notification method and dispatch."""
    try:
        if event == "broker_failover":
            alert["level"] = AlertLevel.RED
            message = (
                f"[{AlertLevel.RED.value}] Broker failover: "
                f"{alert.get('from_broker', '?')} → "
                f"{alert.get('to_broker', '?')}\n"
                f"Error: {alert.get('primary_error', 'Unknown')}\n"
                f"Time: {alert.get('timestamp', '?')}"
            )
            await notification_manager.send_alert(message)

        elif event == "websocket_disconnect":
            alert["level"] = AlertLevel.RED
            ws_name = alert.get("ws_name", "unknown")
            message = (
                f"[{AlertLevel.RED.value}] WebSocket disconnected: {ws_name}\n"
                f"Backoff: {alert.get('backoff_seconds', '?')}s\n"
                f"Reconnect attempts: {alert.get('reconnect_attempts', '?')}\n"
                f"Time: {alert.get('timestamp', '?')}"
            )
            await notification_manager.send_alert(message)

        else:
            alert["level"] = AlertLevel.YELLOW
            message = (
                f"[{AlertLevel.YELLOW.value}] Unknown alert event: {event}\n"
                f"Payload: {alert}"
            )
            await notification_manager.send_warning(message)

    except Exception as e:
        logger.warning("Failed to dispatch alert event=%s: %s", event, e)
