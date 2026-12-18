"""Daily load of tick sizes from the public FYERS symbol master."""

from __future__ import annotations

import asyncio
import csv
import io
import logging
from decimal import Decimal, InvalidOperation

import aiohttp

from backend.core.tick_size import set_ticks

logger = logging.getLogger(__name__)

URL = "https://public.fyers.in/sym_details/NSE_CM.csv"
# Columns of the (header-less) file.
_COL_TICK, _COL_SYMBOL = 4, 9
# The real file lists ~10,000 symbols; far fewer means a truncated download.
_MIN_SYMBOLS = 1000
_ATTEMPTS = 3
_RETRY_SECONDS = 10


def parse(text: str) -> dict[str, Decimal]:
    """{"NSE:SBIN-EQ": Decimal("0.1"), ...}; unusable rows are skipped."""
    ticks: dict[str, Decimal] = {}
    for row in csv.reader(io.StringIO(text)):
        if len(row) <= _COL_SYMBOL or not row[_COL_SYMBOL].startswith("NSE:"):
            continue
        try:
            tick = Decimal(row[_COL_TICK])
        except InvalidOperation:
            continue
        if tick.is_finite() and tick > 0:
            ticks[row[_COL_SYMBOL]] = tick
    return ticks


async def _download() -> str:
    timeout = aiohttp.ClientTimeout(total=30)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(URL) as resp:
            resp.raise_for_status()
            return await resp.text()


async def warn_missing_symbols(ticks: dict[str, Decimal]) -> list[str]:
    """Warn about every configured symbol FYERS doesn't list (renamed, delisted)."""
    from backend.services.stock_universe import EXPANDED_UNIVERSE

    configured = set(EXPANDED_UNIVERSE)
    try:
        from sqlalchemy import text
        from backend.database import get_async_session
        async with get_async_session() as session:
            rows = await session.execute(text(
                "SELECT symbol FROM daily_watchlist WHERE selection_date = CURRENT_DATE"))
            configured |= {r[0] for r in rows}
    except Exception as exc:
        logger.warning("Watchlist not checked against the symbol master: %s", exc)

    missing = sorted(configured - ticks.keys())
    for symbol in missing:
        logger.warning("Configured symbol %s is not in the FYERS symbol master "
                       "(renamed or delisted?) — it can't be traded", symbol)
    return missing


async def load_symbol_master() -> bool:
    """Download and install tick sizes. On failure keeps whatever was loaded."""
    for attempt in range(1, _ATTEMPTS + 1):
        try:
            ticks = parse(await _download())
            if len(ticks) < _MIN_SYMBOLS:
                raise ValueError(f"only {len(ticks)} symbols — file looks truncated")
            set_ticks(ticks)
            logger.info("Symbol master loaded: tick sizes for %d symbols", len(ticks))
            await warn_missing_symbols(ticks)
            return True
        except Exception as exc:
            logger.warning("Symbol master load failed (attempt %d/%d): %s",
                           attempt, _ATTEMPTS, exc)
            if attempt < _ATTEMPTS:
                await asyncio.sleep(_RETRY_SECONDS)
    logger.error("Symbol master unavailable — keeping previously loaded tick sizes, "
                 "or NSE price tiers if there are none")
    return False
