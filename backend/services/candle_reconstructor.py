"""Candle reconstruction service: builds 15M and 1H candles from 5M data.

Story 15.1: Historical Data Loader with Candle Reconstruction
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger(__name__)

# IST offset
IST = timezone(timedelta(hours=5, minutes=30))

# Market hours in IST
MARKET_OPEN_HOUR, MARKET_OPEN_MIN = 9, 15
MARKET_CLOSE_HOUR, MARKET_CLOSE_MIN = 15, 30


def _align_to_window(ts: datetime, window_minutes: int) -> datetime:
    """Align a timestamp to the start of its aggregation window.

    Windows are anchored at market open (9:15 IST).
    """
    market_open = ts.replace(
        hour=MARKET_OPEN_HOUR, minute=MARKET_OPEN_MIN, second=0, microsecond=0
    )
    minutes_since_open = int((ts - market_open).total_seconds() / 60)
    window_index = minutes_since_open // window_minutes
    return market_open + timedelta(minutes=window_index * window_minutes)


def reconstruct_candles(
    candles_5m: list[dict[str, Any]],
    target_timeframe: str,
) -> list[dict[str, Any]]:
    """Reconstruct higher-timeframe candles from 5M data.

    Args:
        candles_5m: List of 5M candle dicts with keys:
            timestamp, open, high, low, close, volume
        target_timeframe: '15M' or '1H'

    Returns:
        List of aggregated candle dicts.
    """
    window_minutes = {"15M": 15, "1H": 60}.get(target_timeframe)
    if window_minutes is None:
        raise ValueError(f"Unsupported target timeframe: {target_timeframe}")

    if not candles_5m:
        return []

    # Group candles by window
    windows: dict[datetime, list[dict]] = {}
    for candle in candles_5m:
        ts = candle["timestamp"]
        if isinstance(ts, (int, float)):
            ts = datetime.fromtimestamp(ts, tz=IST)
        elif isinstance(ts, datetime) and ts.tzinfo is None:
            ts = ts.replace(tzinfo=IST)

        window_start = _align_to_window(ts, window_minutes)
        windows.setdefault(window_start, []).append(candle)

    # Aggregate each window
    result = []
    for window_ts in sorted(windows.keys()):
        group = windows[window_ts]
        # Sort by timestamp to ensure correct open/close
        group.sort(key=lambda c: c["timestamp"])

        agg = {
            "timestamp": window_ts,
            "open": group[0]["open"],
            "high": max(c["high"] for c in group),
            "low": min(c["low"] for c in group),
            "close": group[-1]["close"],
            "volume": sum(c["volume"] for c in group),
        }
        result.append(agg)

    logger.info(
        "Reconstructed %d %s candles from %d 5M candles",
        len(result), target_timeframe, len(candles_5m),
    )
    return result


def reconstruct_all_timeframes(
    candles_5m: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Reconstruct all timeframes from 5M candles.

    Returns:
        Dict keyed by timeframe: {"5M": [...], "15M": [...], "1H": [...]}
    """
    return {
        "5M": candles_5m,
        "15M": reconstruct_candles(candles_5m, "15M"),
        "1H": reconstruct_candles(candles_5m, "1H"),
    }
