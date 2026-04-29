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

from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


# NSE Trading Holidays — 2026
# Reviewed: 2026-04-30. Update before Jan 2027 with NSE's published list.
NSE_HOLIDAYS_2026: frozenset[date] = frozenset({
    date(2026, 1, 26),    # Republic Day
    date(2026, 2, 19),    # Mahashivratri
    date(2026, 3, 4),     # Holi
    date(2026, 3, 31),    # Eid-ul-Fitr (Ramzan Id)
    date(2026, 4, 3),     # Good Friday
    date(2026, 4, 14),    # Dr Ambedkar Jayanti / Mahavir Jayanti
    date(2026, 5, 1),     # Maharashtra Day
    date(2026, 5, 27),    # Eid-ul-Adha (Bakri Id)
    date(2026, 8, 15),    # Independence Day  (Saturday — already weekend)
    date(2026, 8, 26),    # Ganesh Chaturthi
    date(2026, 10, 2),    # Mahatma Gandhi Jayanti
    date(2026, 10, 21),   # Diwali Laxmi Pujan (special muhurat session — full day off)
    date(2026, 11, 4),    # Guru Nanak Jayanti
    date(2026, 12, 25),   # Christmas
})


# 2027 holidays — placeholder. Replace once NSE publishes.
NSE_HOLIDAYS_2027: frozenset[date] = frozenset()


def _holiday_set_for_year(year: int) -> frozenset[date]:
    """Return the holiday set for the requested year.

    Returns an empty frozenset for years without a maintained list — caller
    will fall back to weekend-only detection. Log a warning so operators
    notice missing data.
    """
    if year == 2026:
        return NSE_HOLIDAYS_2026
    if year == 2027:
        return NSE_HOLIDAYS_2027
    return frozenset()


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
