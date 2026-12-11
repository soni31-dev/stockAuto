"""Sector concentration limit.

Caps simultaneous exposure to a single sector and to a single direction.
Without this, the system can hold three banking longs (HDFCBANK +
ICICIBANK + SBIN) and one Bank-Nifty drawdown wipes them all together.

Mapping covers the symbols the system actually trades today
(see Apr-2026 paper-trading data). Add new symbols when the watchlist
expands.

Rules:
  - max_per_sector: 1 — only one position per sector at a time.
  - max_per_direction: 2 — at most two LONGs or two SHORTs simultaneously.
  - Symbols not in the map are treated as sector="OTHER" (still subject to
    the same limit, but they don't conflict with mapped sectors).

Pure decision logic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


# Sector mapping — based on actual NSE sector classification + the symbols
# the paper trader has touched as of 2026-04. Extend as the watchlist grows.
SECTOR_MAP: dict[str, str] = {
    # Banking & Financials
    "HDFCBANK":   "BANKING",
    "ICICIBANK":  "BANKING",
    "SBIN":       "BANKING",
    "AXISBANK":   "BANKING",
    "KOTAKBANK":  "BANKING",
    "INDUSINDBK": "BANKING",
    "BAJFINANCE": "FINANCIALS",
    "BAJAJFINSV": "FINANCIALS",
    "HDFCLIFE":   "FINANCIALS",
    "SBILIFE":    "FINANCIALS",

    # IT
    "TCS":        "IT",
    "INFY":       "IT",
    "WIPRO":      "IT",
    "HCLTECH":    "IT",
    "TECHM":      "IT",
    "LTM":        "IT",

    # Energy & Utilities
    "RELIANCE":   "ENERGY",
    "ONGC":       "ENERGY",
    "BPCL":       "ENERGY",
    "IOC":        "ENERGY",
    "POWERGRID":  "UTILITIES",
    "NTPC":       "UTILITIES",
    "ADANIENT":   "ENERGY",
    "ADANIPORTS": "INFRA",

    # FMCG
    "HINDUNILVR": "FMCG",
    "ITC":        "FMCG",
    "NESTLEIND":  "FMCG",
    "BRITANNIA":  "FMCG",

    # Auto
    "MARUTI":     "AUTO",
    "TMPV":       "AUTO",
    "TMCV":       "AUTO",
    "M&M":        "AUTO",
    "BAJAJ-AUTO": "AUTO",
    "EICHERMOT":  "AUTO",
    "HEROMOTOCO": "AUTO",

    # Pharma
    "SUNPHARMA":  "PHARMA",
    "DRREDDY":    "PHARMA",
    "CIPLA":      "PHARMA",
    "DIVISLAB":   "PHARMA",
    "APOLLOHOSP": "HEALTHCARE",

    # Metals
    "TATASTEEL":  "METALS",
    "JSWSTEEL":   "METALS",
    "HINDALCO":   "METALS",
    "COALINDIA":  "METALS",

    # Telecom & Consumer
    "BHARTIARTL": "TELECOM",
    "TITAN":      "CONSUMER",
    "ASIANPAINT": "CONSUMER",

    # Cement & Infra
    "ULTRACEMCO": "CEMENT",
    "GRASIM":     "CEMENT",
    "LT":         "INFRA",
}


@dataclass(frozen=True)
class SectorLimitConfig:
    """Configuration for sector concentration."""

    enabled: bool = True
    max_per_sector: int = 1
    max_per_direction: int = 2

    @classmethod
    def defaults(cls) -> "SectorLimitConfig":
        return cls()


@dataclass(frozen=True)
class SectorCheckResult:
    """Result of pre-trade sector concentration check."""

    allowed: bool
    reason: str
    sector: str
    same_sector_count: int
    same_direction_count: int


def normalize_symbol(symbol: str) -> str:
    """Strip exchange and -EQ suffix, return upper-case core symbol.

    'NSE:HDFCBANK-EQ' → 'HDFCBANK'
    """
    s = (symbol or "").upper()
    s = re.sub(r"^[A-Z]+:", "", s)         # strip exchange
    s = re.sub(r"-EQ$", "", s)             # strip -EQ
    return s.strip()


def get_sector(symbol: str) -> str:
    """Return sector for a symbol, or 'OTHER' if unknown."""
    return SECTOR_MAP.get(normalize_symbol(symbol), "OTHER")


def check_sector_limits(
    candidate_symbol: str,
    candidate_direction: str,
    open_positions: list[dict],
    config: SectorLimitConfig | None = None,
) -> SectorCheckResult:
    """Decide if a candidate trade respects sector + direction caps.

    Args:
        candidate_symbol: e.g. 'NSE:HDFCBANK-EQ'.
        candidate_direction: 'LONG' or 'SHORT'.
        open_positions: list of dicts with at least {'symbol', 'direction'}.
                        Only OPEN positions should be passed in.
    """
    cfg = config if config is not None else SectorLimitConfig.defaults()
    candidate_sector = get_sector(candidate_symbol)
    direction_u = candidate_direction.upper()

    same_sector = 0
    same_direction = 0
    for p in open_positions:
        sec = get_sector(p.get("symbol", ""))
        if sec == candidate_sector:
            same_sector += 1
        if (p.get("direction", "") or "").upper() == direction_u:
            same_direction += 1

    if not cfg.enabled:
        return SectorCheckResult(
            True, "SECTOR_LIMIT_DISABLED", candidate_sector,
            same_sector, same_direction,
        )

    if same_sector >= cfg.max_per_sector:
        return SectorCheckResult(
            False,
            f"SECTOR_LIMIT: {same_sector} open in {candidate_sector} >= max {cfg.max_per_sector}",
            candidate_sector, same_sector, same_direction,
        )

    if same_direction >= cfg.max_per_direction:
        return SectorCheckResult(
            False,
            f"DIRECTION_LIMIT: {same_direction} open {direction_u}s >= max {cfg.max_per_direction}",
            candidate_sector, same_sector, same_direction,
        )

    return SectorCheckResult(
        True, "SECTOR_OK", candidate_sector, same_sector, same_direction,
    )
