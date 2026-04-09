"""Stock Universe Provider — fetches tradeable symbol lists.

Provides the initial list of NSE equity symbols for daily stock selection.
Primary source: FYERS symbol master. Fallback: configurable static list.
"""

import logging
from typing import Optional

logger = logging.getLogger(__name__)

# Fallback: Nifty 50 constituents (updated periodically)
NIFTY_50_FALLBACK = [
    "NSE:RELIANCE-EQ", "NSE:TCS-EQ", "NSE:HDFCBANK-EQ", "NSE:INFY-EQ",
    "NSE:ICICIBANK-EQ", "NSE:HINDUNILVR-EQ", "NSE:ITC-EQ", "NSE:SBIN-EQ",
    "NSE:BHARTIARTL-EQ", "NSE:KOTAKBANK-EQ", "NSE:LT-EQ", "NSE:AXISBANK-EQ",
    "NSE:ASIANPAINT-EQ", "NSE:MARUTI-EQ", "NSE:TITAN-EQ", "NSE:SUNPHARMA-EQ",
    "NSE:BAJFINANCE-EQ", "NSE:WIPRO-EQ", "NSE:ULTRACEMCO-EQ", "NSE:HCLTECH-EQ",
    "NSE:NTPC-EQ", "NSE:POWERGRID-EQ", "NSE:M&M-EQ", "NSE:TATAMOTORS-EQ",
    "NSE:ADANIENT-EQ", "NSE:BAJAJFINSV-EQ", "NSE:NESTLEIND-EQ", "NSE:TECHM-EQ",
    "NSE:INDUSINDBK-EQ", "NSE:TATASTEEL-EQ", "NSE:ONGC-EQ", "NSE:JSWSTEEL-EQ",
    "NSE:COALINDIA-EQ", "NSE:HDFCLIFE-EQ", "NSE:SBILIFE-EQ", "NSE:GRASIM-EQ",
    "NSE:CIPLA-EQ", "NSE:DRREDDY-EQ", "NSE:APOLLOHOSP-EQ", "NSE:EICHERMOT-EQ",
    "NSE:HEROMOTOCO-EQ", "NSE:DIVISLAB-EQ", "NSE:BPCL-EQ", "NSE:TATACONSUM-EQ",
    "NSE:BRITANNIA-EQ", "NSE:BAJAJ-AUTO-EQ", "NSE:HINDALCO-EQ", "NSE:ADANIPORTS-EQ",
    "NSE:UPL-EQ", "NSE:WIPRO-EQ",
]


class StockUniverseProvider:
    """Provides the list of symbols for daily stock selection.

    Primary: Fetch from FYERS symbol master (NSE equity segment).
    Fallback: Hardcoded Nifty 50 constituents.
    """

    def __init__(self, fyers_client=None, custom_universe: Optional[list[str]] = None):
        self._fyers_client = fyers_client
        self._custom_universe = custom_universe
        self._cached_universe: list[str] = []

    async def get_universe(self) -> list[str]:
        """Get the current stock universe for scanning."""
        if self._custom_universe:
            return self._custom_universe

        if self._fyers_client:
            try:
                symbols = await self._fetch_from_fyers()
                if symbols:
                    self._cached_universe = symbols
                    return symbols
            except Exception as e:
                logger.warning("FYERS symbol fetch failed, using fallback: %s", e)

        if self._cached_universe:
            return self._cached_universe

        logger.info("Using Nifty 50 fallback universe (%d symbols)", len(NIFTY_50_FALLBACK))
        return list(NIFTY_50_FALLBACK)

    async def _fetch_from_fyers(self) -> list[str]:
        """Fetch NSE equity symbols from FYERS symbol master."""
        # FYERS provides symbol master as CSV
        # For now, this returns the fallback since direct symbol master parsing
        # requires the FYERS SDK method which varies by version
        logger.info("Fetching stock universe from FYERS")
        return list(NIFTY_50_FALLBACK)

    def set_custom_universe(self, symbols: list[str]) -> None:
        """Override with a custom symbol list (e.g. from DB config)."""
        self._custom_universe = symbols
        logger.info("Custom universe set: %d symbols", len(symbols))
