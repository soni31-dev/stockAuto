"""Build higher-timeframe candles from 5-minute FYERS candles.

The scan needs 5M, 15M, 1H (and 4H) candles per symbol. Fetching each from
FYERS costs 3-4 history calls per symbol, which blows through the account's
per-minute API budget (Standard plan: 50/min) after ~15 of 74 symbols. One
5M fetch, resampled here, costs one call.

Buckets are anchored to the NSE open (09:15 IST) each day, matching how
FYERS forms its own intraday candles: 15M = 09:15, 09:30, ...; 1H = 09:15,
10:15, ..., 15:15 (short last bucket); 4H = 09:15, 13:15. The last bucket of
the current session is partial — exactly like the live candle FYERS itself
returns for the in-progress period.

Pure functions over FYERS raw rows ``[epoch_s, open, high, low, close, volume]``.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
SESSION_OPEN_MINUTES = 9 * 60 + 15


def _bucket_start(epoch: int, minutes: int) -> int:
    dt = datetime.fromtimestamp(epoch, tz=IST)
    mins_since_open = dt.hour * 60 + dt.minute - SESSION_OPEN_MINUTES
    bucket_offset = (mins_since_open // minutes) * minutes
    open_dt = dt.replace(hour=9, minute=15, second=0, microsecond=0)
    return int((open_dt + timedelta(minutes=bucket_offset)).timestamp())


def resample(rows: list[list], minutes: int) -> list[list]:
    """Aggregate 5M rows (sorted by time) into ``minutes``-sized buckets."""
    if minutes == 5:
        return [list(r) for r in rows]
    out: list[list] = []
    current_key = None
    for ts, o, h, l, c, v in (r[:6] for r in rows):
        key = _bucket_start(int(ts), minutes)
        if key != current_key:
            out.append([key, o, h, l, c, v])
            current_key = key
        else:
            bar = out[-1]
            bar[2] = max(bar[2], h)
            bar[3] = min(bar[3], l)
            bar[4] = c
            bar[5] += v
    return out


def closed_only(rows: list[list], minutes: int, now: datetime) -> list[list]:
    """Drop candles whose interval has not finished by ``now``.

    Decided from each candle's own timestamp: when FYERS has not yet returned
    a new in-progress candle the last row is already complete and is kept,
    which blindly dropping ``rows[-1]`` would get wrong. The day's last bucket
    ends at the 15:30 close, not at its nominal end (a 1H bar from 15:15).
    """
    now_ts = now.timestamp()

    def end_ts(start: float) -> float:
        close = datetime.fromtimestamp(start, tz=IST).replace(
            hour=15, minute=30, second=0, microsecond=0)
        return min(start + minutes * 60, close.timestamp())

    return [r for r in rows if end_ts(r[0]) <= now_ts]


def since(rows: list[list], days: int, today: date) -> list[list]:
    """Keep rows on or after ``today - days`` (the window the old per-TF fetch used)."""
    cutoff = datetime.combine(today - timedelta(days=days), datetime.min.time(), tzinfo=IST)
    cutoff_ts = cutoff.timestamp()
    return [r for r in rows if r[0] >= cutoff_ts]
