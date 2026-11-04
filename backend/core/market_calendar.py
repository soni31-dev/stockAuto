"""NSE market calendar — trading day detection.

Pure function: given a date (or datetime), determine whether NSE equity
markets are open. Excludes weekends and the published NSE holiday list.

The 2026 holiday list is hardcoded; review and update annually around
December when NSE publishes the next year's calendar.

Source: NSE published calendar 2026 (https://www.nseindia.com/resources/exchange-communication-holidays).
Includes only trading holidays (markets closed all day). Muhurat trading
sessions are not included since they are special evening sessions.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))


# NSE Trading Holidays — 2026
# Reviewed: 2026-11-04 against NSE's 15 weekday equity holidays for 2026.
# Weekend holidays (Mahashivratri 15 Feb, Id-Ul-Fitr 21 Mar, Independence Day
# 15 Aug, Diwali Laxmi Pujan 8 Nov — muhurat session) need no entry.
# Update before Jan 2027 with NSE's published list.
NSE_HOLIDAYS_2026: frozenset[date] = frozenset({
    date(2026, 1, 26),    # Republic Day
    date(2026, 3, 3),     # Holi
    date(2026, 3, 26),    # Shri Ram Navami
    date(2026, 3, 31),    # Shri Mahavir Jayanti
    date(2026, 4, 3),     # Good Friday
    date(2026, 4, 14),    # Dr Baba Saheb Ambedkar Jayanti
    date(2026, 5, 1),     # Maharashtra Day
    date(2026, 5, 28),    # Bakri Id
    date(2026, 6, 26),    # Muharram
    date(2026, 9, 14),    # Ganesh Chaturthi
    date(2026, 10, 2),    # Mahatma Gandhi Jayanti
    date(2026, 10, 20),   # Dussehra
    date(2026, 11, 10),   # Diwali Balipratipada
    date(2026, 11, 24),   # Prakash Gurpurb Sri Guru Nanak Dev
    date(2026, 12, 25),   # Christmas
})


# 2027 holidays — NOT YET PUBLISHED by NSE at the time of writing.
#
# Deliberately left empty rather than guessed: a wrong entry makes the system
# trade on a closed exchange (orders rejected) or sit out a real session. Fill
# this from NSE's official calendar once released, then add 2027 to
# _YEARS_WITH_HOLIDAY_DATA below.
NSE_HOLIDAYS_2027: frozenset[date] = frozenset()

# Years whose holiday list has actually been populated and reviewed.
_YEARS_WITH_HOLIDAY_DATA: frozenset[int] = frozenset({2026})

_HOLIDAYS_BY_YEAR: dict[int, frozenset[date]] = {
    2026: NSE_HOLIDAYS_2026,
    2027: NSE_HOLIDAYS_2027,
}


def has_holiday_data(year: int) -> bool:
    """Return True if a reviewed NSE holiday list exists for this year.

    When False, is_trading_day() falls back to weekend-only detection and will
    treat exchange holidays as trading days.
    """
    return year in _YEARS_WITH_HOLIDAY_DATA


def _holiday_set_for_year(year: int) -> frozenset[date]:
    """Return the holiday set for the requested year.

    Returns an empty frozenset for years without a maintained list — the caller
    then falls back to weekend-only detection, so warn loudly: silently
    treating every holiday as a trading day is how bad orders get placed.
    """
    if not has_holiday_data(year):
        logger.warning(
            "No reviewed NSE holiday list for %d — falling back to weekend-only "
            "detection. Exchange holidays will be treated as trading days until "
            "NSE_HOLIDAYS_%d is populated in backend/core/market_calendar.py",
            year, year,
        )
        return frozenset()
    return _HOLIDAYS_BY_YEAR.get(year, frozenset())


def is_trading_day(d: date | datetime) -> bool:
    """Return True if NSE equity markets trade on this date.

    Rules:
      1. Saturday/Sunday → False
      2. Listed holiday for that year → False
      3. Otherwise → True

    Accepts a date or datetime; datetime is converted to its IST date.
    """
    if isinstance(d, datetime):
        d_local = d.astimezone(IST).date() if d.tzinfo else d.date()
    else:
        d_local = d

    # Mon=0 ... Fri=4, Sat=5, Sun=6
    if d_local.weekday() >= 5:
        return False

    if d_local in _holiday_set_for_year(d_local.year):
        return False

    return True


def is_trading_now() -> bool:
    """Convenience: is today a trading day in IST?"""
    return is_trading_day(datetime.now(IST))


def next_trading_day(d: date | datetime, lookahead_days: int = 14) -> date | None:
    """Return the next trading day strictly after the given date.

    Returns None if no trading day is found within `lookahead_days`.
    """
    if isinstance(d, datetime):
        d_local = d.astimezone(IST).date() if d.tzinfo else d.date()
    else:
        d_local = d
    for i in range(1, lookahead_days + 1):
        candidate = d_local + timedelta(days=i)
        if is_trading_day(candidate):
            return candidate
    return None


def previous_trading_day(d: date | datetime, lookback_days: int = 14) -> date | None:
    """Return the previous trading day strictly before the given date.

    Returns None if no trading day is found within `lookback_days`.
    """
    if isinstance(d, datetime):
        d_local = d.astimezone(IST).date() if d.tzinfo else d.date()
    else:
        d_local = d
    for i in range(1, lookback_days + 1):
        candidate = d_local - timedelta(days=i)
        if is_trading_day(candidate):
            return candidate
    return None
