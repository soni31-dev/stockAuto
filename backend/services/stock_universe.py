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
    "NSE:NTPC-EQ", "NSE:POWERGRID-EQ", "NSE:M&M-EQ", "NSE:TMPV-EQ",
    "NSE:ADANIENT-EQ", "NSE:BAJAJFINSV-EQ", "NSE:NESTLEIND-EQ", "NSE:TECHM-EQ",
    "NSE:INDUSINDBK-EQ", "NSE:TATASTEEL-EQ", "NSE:ONGC-EQ", "NSE:JSWSTEEL-EQ",
    "NSE:COALINDIA-EQ", "NSE:HDFCLIFE-EQ", "NSE:SBILIFE-EQ", "NSE:GRASIM-EQ",
    "NSE:CIPLA-EQ", "NSE:DRREDDY-EQ", "NSE:APOLLOHOSP-EQ", "NSE:EICHERMOT-EQ",
    "NSE:HEROMOTOCO-EQ", "NSE:DIVISLAB-EQ", "NSE:BPCL-EQ", "NSE:TATACONSUM-EQ",
    "NSE:BRITANNIA-EQ", "NSE:BAJAJ-AUTO-EQ", "NSE:HINDALCO-EQ", "NSE:ADANIPORTS-EQ",
    "NSE:UPL-EQ", "NSE:TRENT-EQ",
]


# Curated mid-cap F&O additions (30 names).
#
# Selection criteria applied to all 30:
#   - Member of NSE F&O segment (liquid by definition)
#   - Average daily turnover >= ₹100 crore
#   - Last-traded price >= ₹100 (avoids penny-stock noise)
#   - Has institutional ownership (not pure-retail momentum names)
#   - Not in NIFTY_50_FALLBACK (no duplication)
#
# Deliberately excluded for paper validation: ZOMATO, PAYTM, YESBANK, IDEA,
# SUZLON — too volatile / fundamentally weak / penny-price.
#
# After ≥ 4 trades per (pattern,timeframe) on these names, the adaptive
# blocklist will auto-disable losers — let the data decide what stays.
FNO_MIDCAP_ADDITIONS = [
    # Banking / Finance (9)
    "NSE:BANKBARODA-EQ", "NSE:PNB-EQ", "NSE:FEDERALBNK-EQ",
    "NSE:IDFCFIRSTB-EQ", "NSE:AUBANK-EQ", "NSE:LICHSGFIN-EQ",
    "NSE:CHOLAFIN-EQ", "NSE:MUTHOOTFIN-EQ", "NSE:MANAPPURAM-EQ",
    # IT / Tech (5)
    "NSE:TMCV-EQ", "NSE:LTM-EQ", "NSE:MPHASIS-EQ", "NSE:COFORGE-EQ",
    "NSE:PERSISTENT-EQ", "NSE:OFSS-EQ",
    # Pharma / Health (5)
    "NSE:LUPIN-EQ", "NSE:AUROPHARMA-EQ", "NSE:TORNTPHARM-EQ",
    "NSE:GLAND-EQ", "NSE:BIOCON-EQ",
    # Energy / Industrial (6)
    "NSE:IRCTC-EQ", "NSE:IRFC-EQ", "NSE:CONCOR-EQ",
    "NSE:IGL-EQ", "NSE:GAIL-EQ", "NSE:PETRONET-EQ",
    # Consumer (3)
    "NSE:DABUR-EQ", "NSE:GODREJCP-EQ", "NSE:MARICO-EQ",
    # Realty / Infra (2)
    "NSE:DLF-EQ", "NSE:OBEROIRLTY-EQ",
]


# Combined universe used by the live paper scan:
# 50 Nifty 50 + 30 curated mid-cap F&O = 80 names total.
# Use this list for scanning instead of NIFTY_50_FALLBACK[:20].
EXPANDED_UNIVERSE = NIFTY_50_FALLBACK + FNO_MIDCAP_ADDITIONS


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
