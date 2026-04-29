"""Time-of-day entry filter.

Blocks new entries during high-noise windows:
  - Before configured `entry_start` (default 09:30 IST) — opening volatility.
  - After configured `entry_end` (default 14:30 IST) — too close to 15:20
    auto-squareoff, trades cannot reach targets.

Pure calculation; caller provides current time.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time as dt_time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


@dataclass(frozen=True)
class TimeFilterConfig:
    """Configuration for time-of-day filter (IST)."""

    enabled: bool = True
    entry_start: dt_time = dt_time(9, 30)   # Block before this
    entry_end: dt_time = dt_time(14, 30)    # Block after this

    @classmethod
    def defaults(cls) -> "TimeFilterConfig":
        return cls()

    @classmethod
    def from_strings(
        cls,
        enabled: bool = True,
        entry_start_str: str = "09:30",
        entry_end_str: str = "14:30",
    ) -> "TimeFilterConfig":
        return cls(
            enabled=enabled,
            entry_start=_parse_hhmm(entry_start_str),
            entry_end=_parse_hhmm(entry_end_str),
        )


@dataclass(frozen=True)
class TimeFilterResult:
    """Result of time-of-day check."""

    allowed: bool
    reason: str
    current_time_ist: str


def _parse_hhmm(s: str) -> dt_time:
    h, m = s.split(":")
    return dt_time(int(h), int(m))


def check_entry_time(
    config: TimeFilterConfig | None = None,
    now: datetime | None = None,
) -> TimeFilterResult:
    """Return (allowed, reason). Caller may inject `now` for testing."""
    cfg = config if config is not None else TimeFilterConfig.defaults()
    now_ist = now.astimezone(IST) if now is not None else datetime.now(IST)
    current_t = now_ist.time()
    current_str = now_ist.strftime("%H:%M:%S")

    if not cfg.enabled:
        return TimeFilterResult(True, "TIME_FILTER_DISABLED", current_str)

    if current_t < cfg.entry_start:
        return TimeFilterResult(
            False,
            f"TIME_BLOCKED_PRE_{cfg.entry_start.strftime('%H%M')}",
            current_str,
        )

    if current_t > cfg.entry_end:
        return TimeFilterResult(
            False,
            f"TIME_BLOCKED_POST_{cfg.entry_end.strftime('%H%M')}",
            current_str,
        )

    return TimeFilterResult(True, "TIME_OK", current_str)
