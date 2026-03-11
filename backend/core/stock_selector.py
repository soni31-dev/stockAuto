"""Stock selection calculation engines.

Story 7.1: Relative Strength Calculation vs Nifty 50.
Story 7.2: Liquidity Filter (Minimum Average Daily Turnover).

Computes RS using PRD ratio-based formula and filters stocks by
minimum liquidity requirements. Each criterion has its own
Config + Result + Calculator/Filter class.
"""

import json
import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# Module-level defaults
DEFAULT_RS_LOOKBACK_DAYS = 5
DEFAULT_RS_EXCLUDE_THRESHOLD = -5.0
DEFAULT_RS_SCORING_THRESHOLDS: tuple[tuple[str, float], ...] = (
    ("high", 5.0),
    ("medium", 3.0),
    ("low", 1.0),
)
DEFAULT_RS_SCORING_POINTS: tuple[tuple[str, int], ...] = (
    ("high", 30),
    ("medium", 25),
    ("low", 20),
    ("minimal", 10),
)

# DB parameter names → processing keys
_DB_PARAM_MAP: dict[str, str] = {
    "rs_lookback_days": "lookback_days",
    "rs_exclude_threshold": "exclude_threshold",
    "rs_scoring_thresholds": "scoring_thresholds",
    "rs_scoring_points": "scoring_points",
}


@dataclass(frozen=True)
class RSConfig:
    """Immutable configuration for relative strength calculation."""

    lookback_days: int = DEFAULT_RS_LOOKBACK_DAYS
    exclude_threshold: float = DEFAULT_RS_EXCLUDE_THRESHOLD
    scoring_thresholds: tuple[tuple[str, float], ...] = DEFAULT_RS_SCORING_THRESHOLDS
    scoring_points: tuple[tuple[str, int], ...] = DEFAULT_RS_SCORING_POINTS

    @classmethod
    def defaults(cls) -> "RSConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "RSConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'stock_selection'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load RS config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        lookback_days = DEFAULT_RS_LOOKBACK_DAYS
        exclude_threshold = DEFAULT_RS_EXCLUDE_THRESHOLD
        scoring_thresholds = DEFAULT_RS_SCORING_THRESHOLDS
        scoring_points = DEFAULT_RS_SCORING_POINTS

        for row in result:
            field = _DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "lookback_days":
                    lookback_days = int(row.parameter_value)
                elif field == "exclude_threshold":
                    exclude_threshold = float(row.parameter_value)
                elif field == "scoring_thresholds":
                    parsed = json.loads(row.parameter_value)
                    scoring_thresholds = tuple(
                        (k, float(v)) for k, v in sorted(parsed.items(), key=lambda x: -x[1])
                    )
                elif field == "scoring_points":
                    parsed = json.loads(row.parameter_value)
                    scoring_points = tuple(
                        (k, int(v)) for k, v in sorted(parsed.items(), key=lambda x: -x[1])
                    )
            except (json.JSONDecodeError, ValueError, TypeError) as e:
                logger.warning("Invalid value for RS config param '%s': %s, using default", row.parameter_name, e)

        return cls(
            lookback_days=lookback_days,
            exclude_threshold=exclude_threshold,
            scoring_thresholds=scoring_thresholds,
            scoring_points=scoring_points,
        )


@dataclass(frozen=True)
class RSResult:
    """Result of relative strength calculation for a single stock."""

    symbol: str
    rs_value: float | None
    rs_score: int
    rs_rank: int | None
    is_excluded: bool
    exclusion_reason: str | None


class RelativeStrengthCalculator:
    """Calculates relative strength of stocks vs Nifty 50."""

    def __init__(self, config: RSConfig | None = None) -> None:
        self.config = config if config is not None else RSConfig.defaults()
        self._points_map: dict[str, int] = dict(self.config.scoring_points)

    def calculate_return(self, prices: list[float]) -> float | None:
        """Calculate return from first to last price.

        Returns (prices[-1] / prices[0]) - 1 as fractional return.
        Returns None if fewer than 2 prices or first price <= 0.
        """
        if len(prices) < 2:
            return None
        if prices[0] <= 0:
            return None
        return (prices[-1] / prices[0]) - 1

    def calculate_rs(self, stock_return: float, nifty_return: float) -> float:
        """Calculate relative strength using PRD ratio-based formula.

        RS = ((1 + stock_return) / (1 + nifty_return)) - 1
        Returns RS as percentage (e.g., 2.86 for +2.86%).

        Raises ValueError if 1 + nifty_return <= 0 (would cause division by zero).
        """
        denominator = 1 + nifty_return
        if denominator <= 0:
            raise ValueError(
                f"Invalid Nifty return {nifty_return}: "
                f"1 + nifty_return = {denominator} <= 0"
            )
        rs_fraction = ((1 + stock_return) / denominator) - 1
        return rs_fraction * 100

    def score_rs(self, rs_value: float) -> int:
        """Score RS value based on configurable thresholds.

        Uses strict > for boundaries (RS exactly at threshold goes to lower bucket).
        """
        for label, threshold in self.config.scoring_thresholds:
            if rs_value > threshold:
                return self._points_map.get(label, 0)
        # Check for minimal (0 to lowest threshold)
        if rs_value > 0:
            return self._points_map.get("minimal", 0)
        return 0

    def evaluate_stock(
        self,
        symbol: str,
        stock_prices: list[float],
        nifty_prices: list[float],
    ) -> RSResult:
        """Evaluate a single stock's relative strength."""
        stock_return = self.calculate_return(stock_prices)
        nifty_return = self.calculate_return(nifty_prices)

        if nifty_return is None:
            logger.warning("Nifty data unavailable or insufficient for RS calculation")
            return RSResult(
                symbol=symbol,
                rs_value=None,
                rs_score=0,
                rs_rank=None,
                is_excluded=True,
                exclusion_reason="NIFTY_DATA_UNAVAILABLE",
            )

        if stock_return is None:
            logger.warning("Stock %s data unavailable or insufficient, skipping", symbol)
            return RSResult(
                symbol=symbol,
                rs_value=None,
                rs_score=0,
                rs_rank=None,
                is_excluded=True,
                exclusion_reason="STOCK_DATA_UNAVAILABLE",
            )

        try:
            rs_value = self.calculate_rs(stock_return, nifty_return)
        except ValueError as e:
            logger.warning("RS calculation error for %s: %s", symbol, e)
            return RSResult(
                symbol=symbol,
                rs_value=None,
                rs_score=0,
                rs_rank=None,
                is_excluded=True,
                exclusion_reason="RS_CALCULATION_ERROR",
            )

        rs_score = self.score_rs(rs_value)
        is_excluded = rs_value < self.config.exclude_threshold
        exclusion_reason = "RS_TOO_LOW" if is_excluded else None

        return RSResult(
            symbol=symbol,
            rs_value=rs_value,
            rs_score=rs_score,
            rs_rank=None,
            is_excluded=is_excluded,
            exclusion_reason=exclusion_reason,
        )

    def calculate_batch(
        self,
        stock_prices: dict[str, list[float]],
        nifty_prices: list[float],
    ) -> list[RSResult]:
        """Calculate RS for all stocks, sort descending, assign ranks."""
        if not stock_prices:
            return []

        # Check Nifty data upfront — abort for all stocks if unavailable (AC #4)
        nifty_return = self.calculate_return(nifty_prices)
        if nifty_return is None:
            logger.warning("Nifty data unavailable or insufficient, aborting RS calculation for all %d stocks", len(stock_prices))
            return [
                RSResult(
                    symbol=symbol,
                    rs_value=None,
                    rs_score=0,
                    rs_rank=None,
                    is_excluded=True,
                    exclusion_reason="NIFTY_DATA_UNAVAILABLE",
                )
                for symbol in stock_prices
            ]

        results: list[RSResult] = []
        for symbol, prices in stock_prices.items():
            result = self.evaluate_stock(symbol, prices, nifty_prices)
            results.append(result)

        # Sort by rs_value descending (None values go to end)
        results.sort(key=lambda r: r.rs_value if r.rs_value is not None else float("-inf"), reverse=True)

        # Assign ranks
        ranked = []
        for i, result in enumerate(results):
            ranked.append(RSResult(
                symbol=result.symbol,
                rs_value=result.rs_value,
                rs_score=result.rs_score,
                rs_rank=i + 1,
                is_excluded=result.is_excluded,
                exclusion_reason=result.exclusion_reason,
            ))

        return ranked


# ═══════════════════════════════════════════════════════════════════════
# Story 7.2: Liquidity Filter
# ═══════════════════════════════════════════════════════════════════════

# Module-level defaults for liquidity
DEFAULT_LIQ_LOOKBACK_DAYS = 5
DEFAULT_LIQ_MIN_TURNOVER_CR = 50.0
DEFAULT_LIQ_SCORING_THRESHOLDS: tuple[tuple[str, float], ...] = (
    ("high", 100.0),
    ("medium", 50.0),
)
DEFAULT_LIQ_SCORING_POINTS: tuple[tuple[str, int], ...] = (
    ("high", 15),
    ("medium", 10),
)

# 1 Crore = 10,000,000
_ONE_CRORE = 1_00_00_000

# DB parameter names → processing keys for liquidity
_LIQ_DB_PARAM_MAP: dict[str, str] = {
    "liq_lookback_days": "lookback_days",
    "liq_min_turnover_cr": "min_turnover_cr",
    "liq_scoring_thresholds": "scoring_thresholds",
    "liq_scoring_points": "scoring_points",
}


@dataclass(frozen=True)
class LiquidityConfig:
    """Immutable configuration for liquidity filtering."""

    # lookback_days is caller-side config: the watchlist builder (Story 7.5)
    # uses it to fetch the correct number of days of price/volume data.
    lookback_days: int = DEFAULT_LIQ_LOOKBACK_DAYS
    min_turnover_cr: float = DEFAULT_LIQ_MIN_TURNOVER_CR
    scoring_thresholds: tuple[tuple[str, float], ...] = DEFAULT_LIQ_SCORING_THRESHOLDS
    scoring_points: tuple[tuple[str, int], ...] = DEFAULT_LIQ_SCORING_POINTS

    @classmethod
    def defaults(cls) -> "LiquidityConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "LiquidityConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'stock_selection' "
                    "AND parameter_name LIKE 'liq_%'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load liquidity config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        lookback_days = DEFAULT_LIQ_LOOKBACK_DAYS
        min_turnover_cr = DEFAULT_LIQ_MIN_TURNOVER_CR
        scoring_thresholds = DEFAULT_LIQ_SCORING_THRESHOLDS
        scoring_points = DEFAULT_LIQ_SCORING_POINTS

        for row in result:
            field = _LIQ_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "lookback_days":
                    lookback_days = int(row.parameter_value)
                elif field == "min_turnover_cr":
                    min_turnover_cr = float(row.parameter_value)
                elif field == "scoring_thresholds":
                    parsed = json.loads(row.parameter_value)
                    scoring_thresholds = tuple(
                        (k, float(v)) for k, v in sorted(parsed.items(), key=lambda x: -x[1])
                    )
                elif field == "scoring_points":
                    parsed = json.loads(row.parameter_value)
                    scoring_points = tuple(
                        (k, int(v)) for k, v in sorted(parsed.items(), key=lambda x: -x[1])
                    )
            except (json.JSONDecodeError, ValueError, TypeError) as e:
                logger.warning("Invalid value for liquidity config param '%s': %s, using default", row.parameter_name, e)

        return cls(
            lookback_days=lookback_days,
            min_turnover_cr=min_turnover_cr,
            scoring_thresholds=scoring_thresholds,
            scoring_points=scoring_points,
        )


@dataclass(frozen=True)
class LiquidityResult:
    """Result of liquidity evaluation for a single stock."""

    symbol: str
    avg_daily_turnover_cr: float | None
    liquidity_score: int
    is_excluded: bool
    exclusion_reason: str | None


class LiquidityFilter:
    """Filters stocks by minimum average daily turnover."""

    def __init__(self, config: LiquidityConfig | None = None) -> None:
        self.config = config if config is not None else LiquidityConfig.defaults()
        self._points_map: dict[str, int] = dict(self.config.scoring_points)

    def calculate_daily_turnover(self, close_price: float, volume: int) -> float:
        """Calculate daily turnover in Crores.

        Returns (close_price * volume) / 1_00_00_000.
        """
        return (close_price * volume) / _ONE_CRORE

    def calculate_avg_turnover(self, daily_turnovers: list[float]) -> float | None:
        """Calculate average of daily turnover values.

        Returns None if list is empty.
        """
        if not daily_turnovers:
            return None
        return sum(daily_turnovers) / len(daily_turnovers)

    def score_liquidity(self, avg_turnover_cr: float) -> int:
        """Score liquidity based on configurable thresholds.

        Uses strict > for boundaries (turnover exactly at threshold goes to lower bucket).
        """
        for label, threshold in self.config.scoring_thresholds:
            if avg_turnover_cr > threshold:
                return self._points_map.get(label, 0)
        return 0

    def evaluate_stock(
        self,
        symbol: str,
        close_prices: list[float],
        volumes: list[int],
    ) -> LiquidityResult:
        """Evaluate a single stock's liquidity."""
        # Validate data completeness
        if not volumes:
            logger.warning("Stock %s has no volume data available, excluding", symbol)
            return LiquidityResult(
                symbol=symbol,
                avg_daily_turnover_cr=None,
                liquidity_score=0,
                is_excluded=True,
                exclusion_reason="VOLUME_DATA_UNAVAILABLE",
            )

        if not close_prices:
            logger.warning("Stock %s has incomplete turnover data (empty prices), excluding", symbol)
            return LiquidityResult(
                symbol=symbol,
                avg_daily_turnover_cr=None,
                liquidity_score=0,
                is_excluded=True,
                exclusion_reason="TURNOVER_DATA_INCOMPLETE",
            )

        if len(close_prices) != len(volumes):
            logger.warning("Stock %s has mismatched price/volume data lengths (%d vs %d), excluding",
                           symbol, len(close_prices), len(volumes))
            return LiquidityResult(
                symbol=symbol,
                avg_daily_turnover_cr=None,
                liquidity_score=0,
                is_excluded=True,
                exclusion_reason="TURNOVER_DATA_INCOMPLETE",
            )

        # Calculate per-day turnovers, skipping days with negative/zero close price
        daily_turnovers: list[float] = []
        for price, vol in zip(close_prices, volumes):
            if price <= 0:
                continue
            daily_turnovers.append(self.calculate_daily_turnover(price, vol))

        if not daily_turnovers:
            logger.warning("Stock %s has no valid price data for turnover calculation, excluding", symbol)
            return LiquidityResult(
                symbol=symbol,
                avg_daily_turnover_cr=None,
                liquidity_score=0,
                is_excluded=True,
                exclusion_reason="TURNOVER_DATA_INCOMPLETE",
            )

        avg_turnover = self.calculate_avg_turnover(daily_turnovers)
        # avg_turnover cannot be None here since daily_turnovers is non-empty
        if avg_turnover is None:  # pragma: no cover — defensive guard
            avg_turnover = 0.0

        liquidity_score = self.score_liquidity(avg_turnover)
        is_excluded = avg_turnover <= self.config.min_turnover_cr
        exclusion_reason = "LIQUIDITY_TOO_LOW" if is_excluded else None

        return LiquidityResult(
            symbol=symbol,
            avg_daily_turnover_cr=avg_turnover,
            liquidity_score=liquidity_score,
            is_excluded=is_excluded,
            exclusion_reason=exclusion_reason,
        )

    def filter_batch(
        self,
        stock_data: dict[str, tuple[list[float], list[int]]],
    ) -> list[LiquidityResult]:
        """Filter all stocks by liquidity, handle errors per-stock."""
        if not stock_data:
            return []

        results: list[LiquidityResult] = []
        for symbol, (close_prices, volumes) in stock_data.items():
            result = self.evaluate_stock(symbol, close_prices, volumes)
            results.append(result)

        return results
