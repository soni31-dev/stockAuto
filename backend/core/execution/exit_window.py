"""Timeframe-specific exit window configuration and checking.

Defines maximum position hold durations per timeframe (5M=15min, 15M=60min,
1H=4hr). Checks whether a position has exceeded its exit window based on
elapsed time since entry. Does NOT close positions or place orders — that
is Epic 4/10 scope.
"""

import logging
from dataclasses import dataclass
from datetime import datetime

logger = logging.getLogger(__name__)

# Module-level defaults (match database/seeds/exit_window_config.sql)
DEFAULT_EXIT_WINDOWS = (("5m", 15), ("15m", 60), ("1h", 240))

# DB parameter names use 'exit_window_' prefix for namespace safety.
_DB_PARAM_MAP: dict[str, str] = {
    "exit_window_5m": "5m",
    "exit_window_15m": "15m",
    "exit_window_1h": "1h",
}


@dataclass(frozen=True)
class ExitWindowConfig:
    """Immutable configuration for timeframe exit window durations (minutes)."""

    windows: tuple[tuple[str, int], ...] = DEFAULT_EXIT_WINDOWS

    @classmethod
    def defaults(cls) -> "ExitWindowConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "ExitWindowConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'exit_window'"
                )
            ).fetchall()
        except Exception:
            logger.warning(
                "Failed to load exit window config from DB, using defaults"
            )
            return cls.defaults()

        if not result:
            return cls.defaults()

        # Build windows from individual DB params
        window_map: dict[str, int] = dict(DEFAULT_EXIT_WINDOWS)

        for row in result:
            tf = _DB_PARAM_MAP.get(row.parameter_name)
            if tf is None:
                continue
            if row.data_type == "int":
                window_map[tf] = int(row.parameter_value)

        return cls(
            windows=tuple(sorted(window_map.items(), key=lambda x: x[1]))
        )

    def get_window_minutes(self, timeframe: str) -> int | None:
        """Get max duration in minutes for a timeframe. Returns None for unknown."""
        for tf, minutes in self.windows:
            if tf == timeframe:
                return minutes
        return None


@dataclass(frozen=True)
class ExitWindowResult:
    """Result of checking whether a position has exceeded its exit window."""

    symbol: str
    timeframe: str
    eligible: bool
    exit_reason: str  # "" or "MAX_TIME_EXIT"
    elapsed_minutes: float
    window_minutes: int


class ExitWindowChecker:
    """Checks whether positions have exceeded their timeframe exit windows.

    Pure time-math checker — does NOT close positions or place orders.
    """

    def __init__(self, config: ExitWindowConfig | None = None) -> None:
        self.config = config if config is not None else ExitWindowConfig.defaults()

    def check_exit_window(
        self,
        symbol: str,
        timeframe: str,
        entry_time: datetime,
        current_time: datetime,
    ) -> ExitWindowResult:
        """Check if a single position has exceeded its exit window.

        Uses strict greater-than: at exactly the window boundary the position
        is NOT yet eligible.
        """
        window_minutes = self.config.get_window_minutes(timeframe)
        elapsed_minutes = (current_time - entry_time).total_seconds() / 60

        if window_minutes is None:
            logger.warning(
                "Unknown timeframe '%s' for symbol %s — not eligible for exit",
                timeframe,
                symbol,
            )
            return ExitWindowResult(
                symbol=symbol,
                timeframe=timeframe,
                eligible=False,
                exit_reason="UNKNOWN_TIMEFRAME",
                elapsed_minutes=elapsed_minutes,
                window_minutes=0,
            )

        if elapsed_minutes > window_minutes:
            return ExitWindowResult(
                symbol=symbol,
                timeframe=timeframe,
                eligible=True,
                exit_reason="MAX_TIME_EXIT",
                elapsed_minutes=elapsed_minutes,
                window_minutes=window_minutes,
            )

        return ExitWindowResult(
            symbol=symbol,
            timeframe=timeframe,
            eligible=False,
            exit_reason="",
            elapsed_minutes=elapsed_minutes,
            window_minutes=window_minutes,
        )

    def check_multiple(
        self,
        positions: list[dict],
        current_time: datetime,
    ) -> list[ExitWindowResult]:
        """Batch check multiple positions for exit window eligibility.

        Each dict must have keys: symbol, timeframe, entry_time.
        Per-position error handling: bad positions are skipped with a warning.
        """
        results: list[ExitWindowResult] = []

        for pos in positions:
            try:
                result = self.check_exit_window(
                    symbol=pos["symbol"],
                    timeframe=pos["timeframe"],
                    entry_time=pos["entry_time"],
                    current_time=current_time,
                )
                results.append(result)
            except Exception:
                logger.warning(
                    "Error checking exit window for position %s, skipping",
                    pos.get("symbol", "unknown"),
                )

        return results
