"""Stock selection calculation engines.

Story 7.1: Relative Strength Calculation vs Nifty 50.
Story 7.2: Liquidity Filter (Minimum Average Daily Turnover).
Story 7.3: ATR% Volatility Filter (Minimum Daily Range).
Story 7.4: Market Cap Classification and Filter.
Story 7.5: Final Watchlist Scoring and Daily Selection.

Computes RS using PRD ratio-based formula, filters stocks by
minimum liquidity requirements, filters by ATR% volatility,
classifies stocks by market capitalization, and combines all
scores into a ranked daily watchlist.
Each criterion has its own Config + Result + Calculator/Filter class.
"""

import json
import logging
from dataclasses import dataclass
from types import MappingProxyType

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
                    "FROM system_config WHERE category = 'stock_selection' "
                    "AND parameter_name LIKE 'rs_%%'"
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


# ═══════════════════════════════════════════════════════════════════════
# Story 7.3: ATR% Volatility Filter
# ═══════════════════════════════════════════════════════════════════════

# Module-level defaults for ATR volatility filter
DEFAULT_ATR_VOL_PERIOD_DAYS = 14
DEFAULT_ATR_VOL_MIN_PCT = 0.5
DEFAULT_ATR_VOL_MAX_PCT = 5.0
DEFAULT_ATR_VOL_SCORING_THRESHOLDS: tuple[tuple[str, float], ...] = (
    ("high", 1.5),
    ("medium", 1.0),
    ("low", 0.5),
)
DEFAULT_ATR_VOL_SCORING_POINTS: tuple[tuple[str, int], ...] = (
    ("high", 15),
    ("medium", 10),
    ("low", 5),
)

# DB parameter names → processing keys for ATR volatility
_ATR_VOL_DB_PARAM_MAP: dict[str, str] = {
    "atr_vol_period_days": "period_days",
    "atr_vol_min_pct": "min_pct",
    "atr_vol_max_pct": "max_pct",
    "atr_vol_scoring_thresholds": "scoring_thresholds",
    "atr_vol_scoring_points": "scoring_points",
}


@dataclass(frozen=True)
class ATRVolatilityConfig:
    """Immutable configuration for ATR% volatility filtering."""

    # period_days is used by the filter to call ATRCalculator.calculate_atr()
    # and also by the watchlist builder (Story 7.5) to fetch enough daily candles.
    period_days: int = DEFAULT_ATR_VOL_PERIOD_DAYS
    min_pct: float = DEFAULT_ATR_VOL_MIN_PCT
    max_pct: float = DEFAULT_ATR_VOL_MAX_PCT
    scoring_thresholds: tuple[tuple[str, float], ...] = DEFAULT_ATR_VOL_SCORING_THRESHOLDS
    scoring_points: tuple[tuple[str, int], ...] = DEFAULT_ATR_VOL_SCORING_POINTS

    @classmethod
    def defaults(cls) -> "ATRVolatilityConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "ATRVolatilityConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'stock_selection' "
                    "AND parameter_name LIKE 'atr_vol_%'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load ATR volatility config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        period_days = DEFAULT_ATR_VOL_PERIOD_DAYS
        min_pct = DEFAULT_ATR_VOL_MIN_PCT
        max_pct = DEFAULT_ATR_VOL_MAX_PCT
        scoring_thresholds = DEFAULT_ATR_VOL_SCORING_THRESHOLDS
        scoring_points = DEFAULT_ATR_VOL_SCORING_POINTS

        for row in result:
            field = _ATR_VOL_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "period_days":
                    period_days = int(row.parameter_value)
                elif field == "min_pct":
                    min_pct = float(row.parameter_value)
                elif field == "max_pct":
                    max_pct = float(row.parameter_value)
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
                logger.warning("Invalid value for ATR volatility config param '%s': %s, using default", row.parameter_name, e)

        return cls(
            period_days=period_days,
            min_pct=min_pct,
            max_pct=max_pct,
            scoring_thresholds=scoring_thresholds,
            scoring_points=scoring_points,
        )


@dataclass(frozen=True)
class ATRVolatilityResult:
    """Result of ATR% volatility evaluation for a single stock."""

    symbol: str
    atr_pct: float | None
    atr_volatility_score: int
    is_excluded: bool
    exclusion_reason: str | None


class ATRVolatilityFilter:
    """Filters stocks by ATR% volatility range. Reuses ATRCalculator from atr_engine."""

    def __init__(self, config: ATRVolatilityConfig | None = None) -> None:
        self.config = config if config is not None else ATRVolatilityConfig.defaults()
        self._points_map: dict[str, int] = dict(self.config.scoring_points)
        # Reuse ATRCalculator for Wilder's smoothing ATR computation
        from backend.core.indicators.atr_engine import ATRCalculator
        self._atr_calculator = ATRCalculator()

    def score_atr_volatility(self, atr_pct: float) -> int:
        """Score ATR% based on configurable thresholds.

        Uses strict > for boundaries (ATR% exactly at threshold goes to lower bucket).
        """
        for label, threshold in self.config.scoring_thresholds:
            if atr_pct > threshold:
                return self._points_map.get(label, 0)
        return 0

    def evaluate_stock(
        self,
        symbol: str,
        highs: list[float],
        lows: list[float],
        closes: list[float],
    ) -> ATRVolatilityResult:
        """Evaluate a single stock's ATR% volatility."""
        # Calculate ATR using reused ATRCalculator
        atr_values = self._atr_calculator.calculate_atr(
            highs, lows, closes, self.config.period_days
        )

        if not atr_values:
            logger.warning("Stock %s has insufficient data for ATR calculation, excluding", symbol)
            return ATRVolatilityResult(
                symbol=symbol,
                atr_pct=None,
                atr_volatility_score=0,
                is_excluded=True,
                exclusion_reason="ATR_DATA_INSUFFICIENT",
            )

        atr_value = atr_values[-1]
        close_price = closes[-1]

        # Check for zero or negative close price (AC#6)
        if close_price <= 0:
            logger.warning("Stock %s has zero/negative close price, cannot calculate ATR%%, excluding", symbol)
            return ATRVolatilityResult(
                symbol=symbol,
                atr_pct=None,
                atr_volatility_score=0,
                is_excluded=True,
                exclusion_reason="ATR_CALCULATION_ERROR",
            )

        # Calculate ATR%
        atr_pct = self._atr_calculator.calculate_atr_pct(atr_value, close_price)

        if atr_pct is None:  # pragma: no cover — defensive guard, close_price > 0 checked above
            logger.warning("Stock %s has invalid ATR%% calculation result, excluding", symbol)
            return ATRVolatilityResult(
                symbol=symbol,
                atr_pct=None,
                atr_volatility_score=0,
                is_excluded=True,
                exclusion_reason="ATR_CALCULATION_ERROR",
            )

        # Check max exclusion first (> max_pct → too volatile)
        if atr_pct > self.config.max_pct:
            logger.warning("Stock %s ATR%% %.2f exceeds max %.1f%%, excluding", symbol, atr_pct, self.config.max_pct)
            return ATRVolatilityResult(
                symbol=symbol,
                atr_pct=atr_pct,
                atr_volatility_score=0,
                is_excluded=True,
                exclusion_reason="VOLATILITY_TOO_HIGH",
            )

        # Check min exclusion (<= min_pct → too low)
        if atr_pct <= self.config.min_pct:
            logger.warning("Stock %s ATR%% %.2f below min %.1f%%, excluding", symbol, atr_pct, self.config.min_pct)
            return ATRVolatilityResult(
                symbol=symbol,
                atr_pct=atr_pct,
                atr_volatility_score=0,
                is_excluded=True,
                exclusion_reason="VOLATILITY_TOO_LOW",
            )

        # Score normally
        atr_volatility_score = self.score_atr_volatility(atr_pct)

        return ATRVolatilityResult(
            symbol=symbol,
            atr_pct=atr_pct,
            atr_volatility_score=atr_volatility_score,
            is_excluded=False,
            exclusion_reason=None,
        )

    def filter_batch(
        self,
        stock_data: dict[str, tuple[list[float], list[float], list[float]]],
    ) -> list[ATRVolatilityResult]:
        """Filter all stocks by ATR% volatility, handle errors per-stock."""
        if not stock_data:
            return []

        results: list[ATRVolatilityResult] = []
        for symbol, (highs, lows, closes) in stock_data.items():
            try:
                result = self.evaluate_stock(symbol, highs, lows, closes)
            except Exception:
                logger.exception("Unexpected error evaluating ATR volatility for %s, excluding", symbol)
                result = ATRVolatilityResult(
                    symbol=symbol,
                    atr_pct=None,
                    atr_volatility_score=0,
                    is_excluded=True,
                    exclusion_reason="ATR_CALCULATION_ERROR",
                )
            results.append(result)

        return results


# ═══════════════════════════════════════════════════════════════════════
# Story 7.4: Market Cap Classification and Filter
# ═══════════════════════════════════════════════════════════════════════

# Module-level defaults for market cap classification
DEFAULT_MC_LARGE_CAP_THRESHOLD_CR = 20000.0
DEFAULT_MC_MID_CAP_THRESHOLD_CR = 5000.0
DEFAULT_MC_SCORING_POINTS: tuple[tuple[str, int], ...] = (
    ("large_cap", 5),
    ("mid_cap", 0),
    ("small_cap", -100),
)
DEFAULT_MC_ALLOW_SMALL_CAP = False

# DB parameter names → processing keys for market cap
_MC_DB_PARAM_MAP: dict[str, str] = {
    "mc_large_cap_threshold_cr": "large_cap_threshold_cr",
    "mc_mid_cap_threshold_cr": "mid_cap_threshold_cr",
    "mc_scoring_points": "scoring_points",
    "mc_allow_small_cap": "allow_small_cap",
}


@dataclass(frozen=True)
class MarketCapConfig:
    """Immutable configuration for market cap classification."""

    large_cap_threshold_cr: float = DEFAULT_MC_LARGE_CAP_THRESHOLD_CR
    mid_cap_threshold_cr: float = DEFAULT_MC_MID_CAP_THRESHOLD_CR
    scoring_points: tuple[tuple[str, int], ...] = DEFAULT_MC_SCORING_POINTS
    allow_small_cap: bool = DEFAULT_MC_ALLOW_SMALL_CAP

    @classmethod
    def defaults(cls) -> "MarketCapConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "MarketCapConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'stock_selection' "
                    "AND parameter_name LIKE 'mc_%'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load market cap config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        large_cap_threshold_cr = DEFAULT_MC_LARGE_CAP_THRESHOLD_CR
        mid_cap_threshold_cr = DEFAULT_MC_MID_CAP_THRESHOLD_CR
        scoring_points = DEFAULT_MC_SCORING_POINTS
        allow_small_cap = DEFAULT_MC_ALLOW_SMALL_CAP

        for row in result:
            field = _MC_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "large_cap_threshold_cr":
                    large_cap_threshold_cr = float(row.parameter_value)
                elif field == "mid_cap_threshold_cr":
                    mid_cap_threshold_cr = float(row.parameter_value)
                elif field == "scoring_points":
                    parsed = json.loads(row.parameter_value)
                    # No sort needed — lookup is by category name, not threshold scan
                    scoring_points = tuple(
                        (k, int(v)) for k, v in parsed.items()
                    )
                elif field == "allow_small_cap":
                    val = row.parameter_value
                    if val is None:
                        raise ValueError("NULL value for boolean param")
                    allow_small_cap = val.lower() in ("true", "1", "yes")
            except (json.JSONDecodeError, ValueError, TypeError, AttributeError) as e:
                logger.warning("Invalid value for market cap config param '%s': %s, using default", row.parameter_name, e)

        return cls(
            large_cap_threshold_cr=large_cap_threshold_cr,
            mid_cap_threshold_cr=mid_cap_threshold_cr,
            scoring_points=scoring_points,
            allow_small_cap=allow_small_cap,
        )


@dataclass(frozen=True)
class MarketCapResult:
    """Result of market cap classification for a single stock."""

    symbol: str
    market_cap_cr: float | None
    market_cap_category: str
    market_cap_score: int
    confidence_threshold_adjustment: int
    position_size_pct: int
    is_excluded: bool
    exclusion_reason: str | None


# Metadata per category: (confidence_threshold_adjustment, position_size_pct)
_MC_CATEGORY_METADATA: MappingProxyType[str, tuple[int, int]] = MappingProxyType({
    "large_cap": (0, 100),
    "mid_cap": (5, 80),
    "small_cap": (0, 0),
})


class MarketCapClassifier:
    """Classifies stocks by market capitalization tier."""

    def __init__(self, config: MarketCapConfig | None = None) -> None:
        self.config = config if config is not None else MarketCapConfig.defaults()
        self._points_map: dict[str, int] = dict(self.config.scoring_points)

    def classify_stock(self, symbol: str, market_cap_cr: float | None) -> MarketCapResult:
        """Classify a single stock by market cap.

        None, zero, or negative market cap defaults to mid_cap (safer approach per PRD FR-3.4).
        """
        # Handle missing/invalid market cap data
        if market_cap_cr is None or market_cap_cr <= 0:
            logger.warning("Stock %s has unavailable/invalid market cap data (MARKET_CAP_DATA_UNAVAILABLE), defaulting to mid_cap", symbol)
            conf_adj, pos_pct = _MC_CATEGORY_METADATA["mid_cap"]
            return MarketCapResult(
                symbol=symbol,
                market_cap_cr=None,
                market_cap_category="mid_cap",
                market_cap_score=self._points_map.get("mid_cap", 0),
                confidence_threshold_adjustment=conf_adj,
                position_size_pct=pos_pct,
                is_excluded=False,
                exclusion_reason=None,
            )

        # Classify by thresholds: strict > for large, >= for mid
        if market_cap_cr > self.config.large_cap_threshold_cr:
            category = "large_cap"
        elif market_cap_cr >= self.config.mid_cap_threshold_cr:
            category = "mid_cap"
        else:
            category = "small_cap"

        score = self._points_map.get(category, 0)
        conf_adj, pos_pct = _MC_CATEGORY_METADATA.get(category, (0, 0))

        # Check small cap exclusion
        is_excluded = False
        exclusion_reason = None
        if category == "small_cap" and not self.config.allow_small_cap:
            is_excluded = True
            exclusion_reason = "SMALL_CAP_BLOCKED"
            logger.warning("Stock %s is Small Cap (%.0f Cr), blocked from watchlist (SMALL_CAP_BLOCKED)", symbol, market_cap_cr)

        return MarketCapResult(
            symbol=symbol,
            market_cap_cr=market_cap_cr,
            market_cap_category=category,
            market_cap_score=score,
            confidence_threshold_adjustment=conf_adj,
            position_size_pct=pos_pct,
            is_excluded=is_excluded,
            exclusion_reason=exclusion_reason,
        )

    def classify_batch(
        self,
        stock_data: dict[str, float | None],
    ) -> list[MarketCapResult]:
        """Classify all stocks by market cap, handle errors per-stock."""
        if not stock_data:
            return []

        results: list[MarketCapResult] = []
        for symbol, market_cap_cr in stock_data.items():
            try:
                result = self.classify_stock(symbol, market_cap_cr)
            except Exception:
                logger.exception("Unexpected error classifying market cap for %s, defaulting to mid_cap", symbol)
                conf_adj, pos_pct = _MC_CATEGORY_METADATA["mid_cap"]
                result = MarketCapResult(
                    symbol=symbol,
                    market_cap_cr=None,
                    market_cap_category="mid_cap",
                    market_cap_score=self._points_map.get("mid_cap", 0),
                    confidence_threshold_adjustment=conf_adj,
                    position_size_pct=pos_pct,
                    is_excluded=False,
                    exclusion_reason=None,
                )
            results.append(result)

        return results


# ═══════════════════════════════════════════════════════════════════════
# Story 7.5: Final Watchlist Scoring and Daily Selection
# ═══════════════════════════════════════════════════════════════════════

# Module-level defaults for watchlist scoring
DEFAULT_WS_FINAL_SIZE = 20
DEFAULT_WS_MIN_SCORE = 25

# DB parameter names → processing keys for watchlist scoring
_WS_DB_PARAM_MAP: dict[str, str] = {
    "ws_final_size": "final_size",
    "ws_min_score": "min_score",
}


@dataclass(frozen=True)
class WatchlistScoringConfig:
    """Immutable configuration for watchlist scoring and selection."""

    final_size: int = DEFAULT_WS_FINAL_SIZE
    min_score: int = DEFAULT_WS_MIN_SCORE

    @classmethod
    def defaults(cls) -> "WatchlistScoringConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "WatchlistScoringConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'stock_selection' "
                    "AND parameter_name LIKE 'ws_%'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load watchlist scoring config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        final_size = DEFAULT_WS_FINAL_SIZE
        min_score = DEFAULT_WS_MIN_SCORE

        for row in result:
            field = _WS_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "final_size":
                    final_size = int(row.parameter_value)
                elif field == "min_score":
                    min_score = int(row.parameter_value)
            except (ValueError, TypeError) as e:
                logger.warning("Invalid value for watchlist scoring config param '%s': %s, using default", row.parameter_name, e)

        return cls(
            final_size=final_size,
            min_score=min_score,
        )


@dataclass(frozen=True)
class WatchlistEntry:
    """A single stock entry in the ranked daily watchlist."""

    symbol: str
    rs_score: int
    liquidity_score: int
    atr_volatility_score: int
    market_cap_score: int
    market_cap_category: str
    confidence_threshold_adjustment: int
    position_size_pct: int
    composite_score: int
    rank: int


class WatchlistScorer:
    """Combines all filter engine results into a ranked daily watchlist."""

    def __init__(self, config: WatchlistScoringConfig | None = None) -> None:
        self.config = config if config is not None else WatchlistScoringConfig.defaults()

    def score_and_rank(
        self,
        rs_results: list[RSResult],
        liquidity_results: list[LiquidityResult],
        atr_results: list[ATRVolatilityResult],
        market_cap_results: list[MarketCapResult],
    ) -> list[WatchlistEntry]:
        """Merge results from all 4 engines, score, rank, and select top N.

        Returns ranked list of WatchlistEntry (rank 1 = highest composite score).
        Stocks excluded by ANY engine are removed. Stocks below min_score are removed.
        """
        # Build per-symbol lookups
        rs_map = {r.symbol: r for r in rs_results}
        liq_map = {r.symbol: r for r in liquidity_results}
        atr_map = {r.symbol: r for r in atr_results}
        mc_map = {r.symbol: r for r in market_cap_results}

        # Inner join: only stocks present in ALL 4 engines
        all_symbols = set(rs_map) & set(liq_map) & set(atr_map) & set(mc_map)

        if not all_symbols:
            logger.error("No stocks available for watchlist scoring — empty intersection from engines")
            return []

        # Filter excluded stocks and calculate composite scores
        candidates: list[WatchlistEntry] = []
        for symbol in all_symbols:
            rs = rs_map[symbol]
            liq = liq_map[symbol]
            atr = atr_map[symbol]
            mc = mc_map[symbol]

            # Skip if ANY engine excluded this stock
            if rs.is_excluded or liq.is_excluded or atr.is_excluded or mc.is_excluded:
                continue

            composite = rs.rs_score + liq.liquidity_score + atr.atr_volatility_score + mc.market_cap_score
            candidates.append(WatchlistEntry(
                symbol=symbol,
                rs_score=rs.rs_score,
                liquidity_score=liq.liquidity_score,
                atr_volatility_score=atr.atr_volatility_score,
                market_cap_score=mc.market_cap_score,
                market_cap_category=mc.market_cap_category,
                confidence_threshold_adjustment=mc.confidence_threshold_adjustment,
                position_size_pct=mc.position_size_pct,
                composite_score=composite,
                rank=0,  # placeholder, assigned after sorting
            ))

        if not candidates:
            logger.error("No stocks qualified for watchlist — all excluded or empty after filtering")
            return []

        # Filter by minimum score threshold
        qualified: list[WatchlistEntry] = []
        for entry in candidates:
            if entry.composite_score < self.config.min_score:
                logger.warning(
                    "Stock %s excluded: composite score %d < min_score %d (SCORE_BELOW_THRESHOLD)",
                    entry.symbol, entry.composite_score, self.config.min_score,
                )
                continue
            qualified.append(entry)

        if not qualified:
            logger.error("No stocks qualified for watchlist — all below min_score threshold %d", self.config.min_score)
            return []

        # Sort: composite desc, rs_score desc, symbol asc
        qualified.sort(key=lambda e: (-e.composite_score, -e.rs_score, e.symbol))

        # Select top N and assign final ranks
        selected = qualified[: self.config.final_size]
        entries: list[WatchlistEntry] = []
        for rank, entry in enumerate(selected, start=1):
            # Frozen dataclass — create new instance with final rank
            entries.append(WatchlistEntry(
                symbol=entry.symbol,
                rs_score=entry.rs_score,
                liquidity_score=entry.liquidity_score,
                atr_volatility_score=entry.atr_volatility_score,
                market_cap_score=entry.market_cap_score,
                market_cap_category=entry.market_cap_category,
                confidence_threshold_adjustment=entry.confidence_threshold_adjustment,
                position_size_pct=entry.position_size_pct,
                composite_score=entry.composite_score,
                rank=rank,
            ))

        return entries


# Category display names for alert formatting
_MC_DISPLAY_NAMES: MappingProxyType[str, str] = MappingProxyType({
    "large_cap": "Large Cap",
    "mid_cap": "Mid Cap",
    "small_cap": "Small Cap",
})


def format_watchlist_alert(
    entries: list[WatchlistEntry],
    selection_date: "date",
) -> str:
    """Format daily watchlist for Telegram alert message.

    Shows date, count, top 5 highlighted, and score range.
    """
    date_str = str(selection_date)

    if not entries:
        return (
            f"\u26a0\ufe0f Daily Watchlist \u2014 {date_str}\n\n"
            "No stocks qualified for today's watchlist.\n"
            "All candidates were excluded or scored below threshold."
        )

    count = len(entries)
    min_score = entries[-1].composite_score
    max_score = entries[0].composite_score
    stock_word = "stock" if count == 1 else "stocks"

    lines = [
        f"\U0001f4ca Daily Watchlist \u2014 {date_str}\n",
        f"Selected: {count} {stock_word} | Score range: {min_score}-{max_score}\n",
        "\U0001f3c6 Top 5:",
    ]

    for entry in entries[:5]:
        cap_label = _MC_DISPLAY_NAMES.get(entry.market_cap_category, entry.market_cap_category)
        lines.append(f"{entry.rank}. {entry.symbol} \u2014 {entry.composite_score} pts ({cap_label})")

    lines.append("\nFull watchlist loaded for trading.")
    return "\n".join(lines)
