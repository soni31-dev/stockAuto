"""Historical data loader: fetches and caches OHLCV data from FYERS API.

Story 15.1: Historical Data Loader with Candle Reconstruction
"""

import asyncio
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.backtest_candle import BacktestCandle
from backend.services.candle_reconstructor import reconstruct_all_timeframes

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))

# Exponential backoff settings
MAX_RETRIES = 3
BASE_DELAY_SECONDS = 1.0


async def _fetch_from_fyers(
    fyers_client: Any,
    symbol: str,
    range_from: str,
    range_to: str,
) -> list[dict[str, Any]]:
    """Fetch 5M candles from FYERS API with exponential backoff.

    Args:
        fyers_client: Authenticated FYERS API client instance.
        symbol: NSE symbol (e.g., 'NSE:RELIANCE-EQ').
        range_from: Start date as 'YYYY-MM-DD'.
        range_to: End date as 'YYYY-MM-DD'.

    Returns:
        List of candle dicts with keys: timestamp, open, high, low, close, volume.
    """
    data = {
        "symbol": symbol,
        "resolution": "5",
        "date_format": "1",
        "range_from": range_from,
        "range_to": range_to,
        "cont_flag": "1",
    }

    for attempt in range(MAX_RETRIES):
        try:
            # In a worker thread: there the rate limiter waits for a free slot and
            # keeps the reserve for the live quotes, and nothing else is blocked.
            response = await asyncio.to_thread(fyers_client.history, data=data)

            if response.get("s") != "ok":
                error_msg = response.get("message", "Unknown FYERS API error")
                logger.warning(
                    "FYERS API error for %s (attempt %d/%d): %s",
                    symbol, attempt + 1, MAX_RETRIES, error_msg,
                )
                if attempt < MAX_RETRIES - 1:
                    delay = BASE_DELAY_SECONDS * (2 ** attempt)
                    await asyncio.sleep(delay)
                    continue
                return []

            raw_candles = response.get("candles", [])
            candles = []
            for c in raw_candles:
                candles.append({
                    "timestamp": datetime.fromtimestamp(c[0], tz=IST),
                    "open": float(c[1]),
                    "high": float(c[2]),
                    "low": float(c[3]),
                    "close": float(c[4]),
                    "volume": int(c[5]),
                })

            logger.info(
                "Fetched %d 5M candles for %s (%s to %s)",
                len(candles), symbol, range_from, range_to,
            )
            return candles

        except Exception:
            logger.exception(
                "Exception fetching %s (attempt %d/%d)",
                symbol, attempt + 1, MAX_RETRIES,
            )
            if attempt < MAX_RETRIES - 1:
                delay = BASE_DELAY_SECONDS * (2 ** attempt)
                await asyncio.sleep(delay)

    return []


async def _check_cache(
    db: AsyncSession,
    symbol: str,
    start_date: date,
    end_date: date,
) -> list[dict[str, Any]] | None:
    """Check if 5M candles are cached for the given date range.

    Returns cached candles if complete coverage exists, else None.
    """
    start_dt = datetime(start_date.year, start_date.month, start_date.day, tzinfo=IST)
    end_dt = datetime(
        end_date.year, end_date.month, end_date.day, 23, 59, 59, tzinfo=IST
    )

    result = await db.execute(
        select(BacktestCandle)
        .where(
            and_(
                BacktestCandle.symbol == symbol,
                BacktestCandle.timeframe == "5M",
                BacktestCandle.timestamp >= start_dt,
                BacktestCandle.timestamp <= end_dt,
            )
        )
        .order_by(BacktestCandle.timestamp)
    )
    rows = result.scalars().all()

    if not rows:
        return None

    logger.info(
        "Cache hit: %d 5M candles for %s (%s to %s)",
        len(rows), symbol, start_date, end_date,
    )
    return [
        {
            "timestamp": row.timestamp,
            "open": row.open,
            "high": row.high,
            "low": row.low,
            "close": row.close,
            "volume": row.volume,
        }
        for row in rows
    ]


async def _save_to_cache(
    db: AsyncSession,
    symbol: str,
    candles: list[dict[str, Any]],
    timeframe: str = "5M",
) -> None:
    """Bulk upsert candles to cache table."""
    if not candles:
        return

    values = [
        {
            "symbol": symbol,
            "timeframe": timeframe,
            "timestamp": c["timestamp"],
            "open": c["open"],
            "high": c["high"],
            "low": c["low"],
            "close": c["close"],
            "volume": c["volume"],
        }
        for c in candles
    ]

    stmt = pg_insert(BacktestCandle).values(values)
    stmt = stmt.on_conflict_do_nothing(
        index_elements=["symbol", "timeframe", "timestamp"]
    )
    await db.execute(stmt)
    await db.commit()

    logger.info(
        "Cached %d %s candles for %s", len(candles), timeframe, symbol
    )


async def load_historical_data(
    db: AsyncSession,
    symbols: list[str],
    start_date: date,
    end_date: date,
    fyers_client: Any | None = None,
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Load historical OHLCV data for multiple symbols with caching.

    Returns:
        Dict keyed by symbol, each containing timeframe candles:
        {
            "NSE:RELIANCE-EQ": {
                "5M": [...], "15M": [...], "1H": [...]
            },
            ...
        }
    """
    result: dict[str, dict[str, list[dict]]] = {}

    for symbol in symbols:
        # FYERS first: the cache can't tell whether it holds the whole range.
        if fyers_client is not None:
            candles_5m = await _fetch_from_fyers(
                fyers_client,
                symbol,
                str(start_date),
                str(end_date),
            )
            # Save to cache
            await _save_to_cache(db, symbol, candles_5m, "5M")
        else:
            candles_5m = await _check_cache(db, symbol, start_date, end_date) or []

        # Reconstruct all timeframes
        result[symbol] = reconstruct_all_timeframes(candles_5m)

    logger.info(
        "Loaded historical data for %d symbols (%s to %s)",
        len(symbols), start_date, end_date,
    )
    return result
