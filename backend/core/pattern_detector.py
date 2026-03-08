"""Candlestick and chart pattern detection engine.

Detects single-candle patterns (Hammer, Shooting Star, Doji, Marubozu),
dual-candle patterns (Engulfing, Piercing, Dark Cloud Cover),
triple-candle patterns (Morning Star, Evening Star, Three White Soldiers,
Three Black Crows), and chart patterns (Double Top, Double Bottom,
Head & Shoulders, Triangle Breakout) from OHLC candle data using
ratio-based analysis.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)


class Direction(str, Enum):
    """Trade direction signal from a detected pattern."""

    LONG = "LONG"
    SHORT = "SHORT"
    NEUTRAL = "NEUTRAL"


@dataclass(frozen=True)
class CandleData:
    """OHLC candle data for pattern analysis."""

    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    symbol: str
    timeframe: str
    timestamp: datetime


@dataclass(frozen=True)
class PatternResult:
    """Detected pattern with direction and confidence."""

    name: str
    direction: Direction
    confidence: int
    symbol: str
    timeframe: str
    timestamp: datetime


@dataclass(frozen=True)
class ChartPatternResult:
    """Detected chart pattern with direction, confidence, and S/R levels."""

    name: str
    direction: Direction
    confidence: int
    symbol: str
    timeframe: str
    timestamp: datetime
    support_level: Decimal
    resistance_level: Decimal


# Detection thresholds
SMALL_BODY_MAX_RATIO = Decimal("0.30")
LONG_SHADOW_MIN_RATIO = Decimal("2.0")
SHORT_SHADOW_MAX_RATIO = Decimal("0.10")
DOJI_TOLERANCE = Decimal("0.001")
MARUBOZU_BODY_MIN_RATIO = Decimal("0.90")

# Base confidence scores for single-candle patterns
HAMMER_CONFIDENCE = 55
SHOOTING_STAR_CONFIDENCE = 55
DOJI_CONFIDENCE = 40
MARUBOZU_CONFIDENCE = 60

# Base confidence scores for dual-candle patterns (+10 over single-candle)
BULLISH_ENGULFING_CONFIDENCE = 65
BEARISH_ENGULFING_CONFIDENCE = 65
PIERCING_PATTERN_CONFIDENCE = 65
DARK_CLOUD_COVER_CONFIDENCE = 65

# Dual-candle detection thresholds
PIERCING_PENETRATION_RATIO = Decimal("0.5")

# Base confidence scores for triple-candle patterns (+20 over single-candle)
MORNING_STAR_CONFIDENCE = 75
EVENING_STAR_CONFIDENCE = 75
THREE_WHITE_SOLDIERS_CONFIDENCE = 75
THREE_BLACK_CROWS_CONFIDENCE = 75

# Triple-candle detection thresholds
STAR_FIRST_BODY_MIN_RATIO = Decimal("0.50")  # 1st candle strong body ≥ 50% of its range
STAR_SMALL_BODY_RATIO = Decimal("0.30")      # 2nd candle body ≤ 30% of its range
STAR_PENETRATION_RATIO = Decimal("0.5")      # 3rd candle penetrates 50% into 1st body
SOLDIERS_MIN_BODY_RATIO = Decimal("0.50")    # Each candle body ≥ 50% of its range

# Base confidence scores for chart patterns (highest tier — multi-candle structural)
DOUBLE_TOP_CONFIDENCE = 80
DOUBLE_BOTTOM_CONFIDENCE = 80
HEAD_AND_SHOULDERS_CONFIDENCE = 80
TRIANGLE_BREAKOUT_CONFIDENCE = 80

# Chart pattern detection thresholds
SWING_WINDOW_SIZE = 5                                 # Candles on each side for swing detection
PRICE_SIMILARITY_TOLERANCE = Decimal("0.015")         # 1.5% for similar price matching
SHOULDER_HEIGHT_TOLERANCE = Decimal("0.02")           # 2% for H&S shoulder height matching
MIN_CHART_PATTERN_CANDLES = 20                        # Minimum candles required
MAX_CHART_PATTERN_CANDLES = 50                        # Maximum candles to analyze
TRIANGLE_MIN_TOUCH_POINTS = 4                         # Min swing points (2 highs + 2 lows)


class PatternDetector:
    """Stateless candlestick and chart pattern detector. Thread-safe."""

    def detect_single_patterns(self, candle: CandleData) -> list[PatternResult]:
        """Detect all matching single-candle patterns.

        Returns a list of PatternResult for each pattern found.
        Returns empty list if no patterns match or candle has zero range.
        """
        total_range = candle.high - candle.low
        if total_range <= 0:
            return []

        logger.debug(
            "Analyzing candle %s %s at %s: O=%s H=%s L=%s C=%s",
            candle.symbol, candle.timeframe, candle.timestamp,
            candle.open, candle.high, candle.low, candle.close,
        )

        results: list[PatternResult] = []

        for detector in (
            self._is_hammer,
            self._is_shooting_star,
            self._is_doji,
            self._is_marubozu,
        ):
            result = detector(candle, total_range)
            if result is not None:
                results.append(result)

        if results:
            logger.debug(
                "Detected %d pattern(s) for %s %s: %s",
                len(results), candle.symbol, candle.timeframe,
                ", ".join(f"{r.name}({r.confidence})" for r in results),
            )

        return results

    def detect_dual_patterns(
        self, prev_candle: CandleData, curr_candle: CandleData
    ) -> list[PatternResult]:
        """Detect all matching dual-candle patterns.

        Returns a list of PatternResult for each pattern found.
        Returns empty list if no patterns match or both candles have zero body.
        """
        prev_body = abs(prev_candle.close - prev_candle.open)
        curr_body = abs(curr_candle.close - curr_candle.open)

        if prev_body <= 0 and curr_body <= 0:
            return []

        logger.debug(
            "Analyzing dual candles %s %s: prev O=%s C=%s, curr O=%s C=%s",
            curr_candle.symbol, curr_candle.timeframe,
            prev_candle.open, prev_candle.close,
            curr_candle.open, curr_candle.close,
        )

        results: list[PatternResult] = []

        for detector in (
            self._is_bullish_engulfing,
            self._is_bearish_engulfing,
            self._is_piercing_pattern,
            self._is_dark_cloud_cover,
        ):
            result = detector(prev_candle, curr_candle, prev_body, curr_body)
            if result is not None:
                results.append(result)

        if results:
            logger.debug(
                "Detected %d dual pattern(s) for %s %s: %s",
                len(results), curr_candle.symbol, curr_candle.timeframe,
                ", ".join(f"{r.name}({r.confidence})" for r in results),
            )

        return results

    def _is_bullish_engulfing(
        self,
        prev: CandleData,
        curr: CandleData,
        _prev_body: Decimal,
        _curr_body: Decimal,
    ) -> Optional[PatternResult]:
        # Prior must be bearish, current must be bullish
        if prev.close >= prev.open or curr.close <= curr.open:
            return None

        # Current body must fully engulf prior body
        # Bullish engulfing: curr_open <= prev_close AND curr_close >= prev_open
        if curr.open > prev.close or curr.close < prev.open:
            return None

        return PatternResult(
            name="Bullish Engulfing",
            direction=Direction.LONG,
            confidence=BULLISH_ENGULFING_CONFIDENCE,
            symbol=curr.symbol,
            timeframe=curr.timeframe,
            timestamp=curr.timestamp,
        )

    def _is_bearish_engulfing(
        self,
        prev: CandleData,
        curr: CandleData,
        _prev_body: Decimal,
        _curr_body: Decimal,
    ) -> Optional[PatternResult]:
        # Prior must be bullish, current must be bearish
        if prev.close <= prev.open or curr.close >= curr.open:
            return None

        # Current body must fully engulf prior body
        # Bearish engulfing: curr_open >= prev_close AND curr_close <= prev_open
        if curr.open < prev.close or curr.close > prev.open:
            return None

        return PatternResult(
            name="Bearish Engulfing",
            direction=Direction.SHORT,
            confidence=BEARISH_ENGULFING_CONFIDENCE,
            symbol=curr.symbol,
            timeframe=curr.timeframe,
            timestamp=curr.timestamp,
        )

    def _is_piercing_pattern(
        self,
        prev: CandleData,
        curr: CandleData,
        prev_body: Decimal,
        _curr_body: Decimal,
    ) -> Optional[PatternResult]:
        # Prior must be bearish, current must be bullish
        if prev.close >= prev.open or curr.close <= curr.open:
            return None

        # Current must open below prior close
        if curr.open >= prev.close:
            return None

        # Current must close above 50% into prior body
        # Prior body midpoint: prev.close + 0.5 * (prev.open - prev.close)
        midpoint = prev.close + PIERCING_PENETRATION_RATIO * prev_body
        if curr.close < midpoint:
            return None

        return PatternResult(
            name="Piercing Pattern",
            direction=Direction.LONG,
            confidence=PIERCING_PATTERN_CONFIDENCE,
            symbol=curr.symbol,
            timeframe=curr.timeframe,
            timestamp=curr.timestamp,
        )

    def _is_dark_cloud_cover(
        self,
        prev: CandleData,
        curr: CandleData,
        prev_body: Decimal,
        _curr_body: Decimal,
    ) -> Optional[PatternResult]:
        # Prior must be bullish, current must be bearish
        if prev.close <= prev.open or curr.close >= curr.open:
            return None

        # Current must open above prior close
        if curr.open <= prev.close:
            return None

        # Current must close below 50% into prior body
        # Prior body midpoint: prev.close - 0.5 * (prev.close - prev.open)
        midpoint = prev.close - PIERCING_PENETRATION_RATIO * prev_body
        if curr.close > midpoint:
            return None

        return PatternResult(
            name="Dark Cloud Cover",
            direction=Direction.SHORT,
            confidence=DARK_CLOUD_COVER_CONFIDENCE,
            symbol=curr.symbol,
            timeframe=curr.timeframe,
            timestamp=curr.timestamp,
        )

    def detect_triple_patterns(
        self,
        first: CandleData,
        second: CandleData,
        third: CandleData,
    ) -> list[PatternResult]:
        """Detect all matching triple-candle patterns.

        Returns a list of PatternResult for each pattern found.
        Returns empty list if no patterns match or all candles have zero body.
        """
        first_body = abs(first.close - first.open)
        second_body = abs(second.close - second.open)
        third_body = abs(third.close - third.open)

        if first_body <= 0 and second_body <= 0 and third_body <= 0:
            return []

        first_range = first.high - first.low
        second_range = second.high - second.low
        third_range = third.high - third.low

        logger.debug(
            "Analyzing triple candles %s %s: "
            "first O=%s C=%s, second O=%s C=%s, third O=%s C=%s",
            third.symbol, third.timeframe,
            first.open, first.close,
            second.open, second.close,
            third.open, third.close,
        )

        results: list[PatternResult] = []

        for detector in (
            self._is_morning_star,
            self._is_evening_star,
            self._is_three_white_soldiers,
            self._is_three_black_crows,
        ):
            result = detector(
                first, second, third,
                first_body, second_body, third_body,
                first_range, second_range, third_range,
            )
            if result is not None:
                results.append(result)

        if results:
            logger.debug(
                "Detected %d triple pattern(s) for %s %s: %s",
                len(results), third.symbol, third.timeframe,
                ", ".join(f"{r.name}({r.confidence})" for r in results),
            )

        return results

    def _is_morning_star(
        self,
        first: CandleData,
        _second: CandleData,
        third: CandleData,
        first_body: Decimal,
        second_body: Decimal,
        _third_body: Decimal,
        first_range: Decimal,
        second_range: Decimal,
        _third_range: Decimal,
    ) -> Optional[PatternResult]:
        # 1st candle: bearish with strong body
        if first.close >= first.open:
            return None
        if first_range <= 0 or first_body / first_range < STAR_FIRST_BODY_MIN_RATIO:
            return None

        # 2nd candle: small body (doji-like)
        if second_range > 0 and second_body / second_range > STAR_SMALL_BODY_RATIO:
            return None

        # 3rd candle: bullish, penetrates 50% into 1st body
        if third.close <= third.open:
            return None
        midpoint = first.close + STAR_PENETRATION_RATIO * first_body
        if third.close < midpoint:
            return None

        return PatternResult(
            name="Morning Star",
            direction=Direction.LONG,
            confidence=MORNING_STAR_CONFIDENCE,
            symbol=third.symbol,
            timeframe=third.timeframe,
            timestamp=third.timestamp,
        )

    def _is_evening_star(
        self,
        first: CandleData,
        _second: CandleData,
        third: CandleData,
        first_body: Decimal,
        second_body: Decimal,
        _third_body: Decimal,
        first_range: Decimal,
        second_range: Decimal,
        _third_range: Decimal,
    ) -> Optional[PatternResult]:
        # 1st candle: bullish with strong body
        if first.close <= first.open:
            return None
        if first_range <= 0 or first_body / first_range < STAR_FIRST_BODY_MIN_RATIO:
            return None

        # 2nd candle: small body (doji-like)
        if second_range > 0 and second_body / second_range > STAR_SMALL_BODY_RATIO:
            return None

        # 3rd candle: bearish, penetrates 50% into 1st body
        if third.close >= third.open:
            return None
        midpoint = first.close - STAR_PENETRATION_RATIO * first_body
        if third.close > midpoint:
            return None

        return PatternResult(
            name="Evening Star",
            direction=Direction.SHORT,
            confidence=EVENING_STAR_CONFIDENCE,
            symbol=third.symbol,
            timeframe=third.timeframe,
            timestamp=third.timestamp,
        )

    def _is_three_white_soldiers(
        self,
        first: CandleData,
        second: CandleData,
        third: CandleData,
        first_body: Decimal,
        second_body: Decimal,
        third_body: Decimal,
        first_range: Decimal,
        second_range: Decimal,
        third_range: Decimal,
    ) -> Optional[PatternResult]:
        # All 3 candles must be bullish
        if first.close <= first.open:
            return None
        if second.close <= second.open:
            return None
        if third.close <= third.open:
            return None

        # Each candle must have strong body (≥50% of its range)
        if first_range <= 0 or first_body / first_range < SOLDIERS_MIN_BODY_RATIO:
            return None
        if second_range <= 0 or second_body / second_range < SOLDIERS_MIN_BODY_RATIO:
            return None
        if third_range <= 0 or third_body / third_range < SOLDIERS_MIN_BODY_RATIO:
            return None

        # Each candle opens within prior candle's body
        # For bullish: prev_open <= curr_open <= prev_close
        if not (first.open <= second.open <= first.close):
            return None
        if not (second.open <= third.open <= second.close):
            return None

        # Closes progressively higher
        if not (first.close < second.close < third.close):
            return None

        return PatternResult(
            name="Three White Soldiers",
            direction=Direction.LONG,
            confidence=THREE_WHITE_SOLDIERS_CONFIDENCE,
            symbol=third.symbol,
            timeframe=third.timeframe,
            timestamp=third.timestamp,
        )

    def _is_three_black_crows(
        self,
        first: CandleData,
        second: CandleData,
        third: CandleData,
        first_body: Decimal,
        second_body: Decimal,
        third_body: Decimal,
        first_range: Decimal,
        second_range: Decimal,
        third_range: Decimal,
    ) -> Optional[PatternResult]:
        # All 3 candles must be bearish
        if first.close >= first.open:
            return None
        if second.close >= second.open:
            return None
        if third.close >= third.open:
            return None

        # Each candle must have strong body (≥50% of its range)
        if first_range <= 0 or first_body / first_range < SOLDIERS_MIN_BODY_RATIO:
            return None
        if second_range <= 0 or second_body / second_range < SOLDIERS_MIN_BODY_RATIO:
            return None
        if third_range <= 0 or third_body / third_range < SOLDIERS_MIN_BODY_RATIO:
            return None

        # Each candle opens within prior candle's body
        # For bearish: prev_close <= curr_open <= prev_open
        if not (first.close <= second.open <= first.open):
            return None
        if not (second.close <= third.open <= second.open):
            return None

        # Closes progressively lower
        if not (first.close > second.close > third.close):
            return None

        return PatternResult(
            name="Three Black Crows",
            direction=Direction.SHORT,
            confidence=THREE_BLACK_CROWS_CONFIDENCE,
            symbol=third.symbol,
            timeframe=third.timeframe,
            timestamp=third.timestamp,
        )

    # --- Chart Pattern Detection (20-50 candles) ---

    def detect_chart_patterns(
        self, candles: list[CandleData]
    ) -> list[ChartPatternResult]:
        """Detect chart patterns from a list of 20-50 historical candles.

        Returns a list of ChartPatternResult for each pattern found.
        Returns empty list if candle count is outside [20, 50] or no patterns match.
        """
        if len(candles) < MIN_CHART_PATTERN_CANDLES or len(candles) > MAX_CHART_PATTERN_CANDLES:
            return []

        # Pre-compute swing highs and swing lows
        swing_highs = self._find_swing_highs(candles, SWING_WINDOW_SIZE)
        swing_lows = self._find_swing_lows(candles, SWING_WINDOW_SIZE)

        logger.debug(
            "Analyzing %d candles for chart patterns %s %s: "
            "%d swing highs, %d swing lows",
            len(candles), candles[-1].symbol, candles[-1].timeframe,
            len(swing_highs), len(swing_lows),
        )

        results: list[ChartPatternResult] = []

        for detector in (
            self._is_double_top,
            self._is_double_bottom,
            self._is_head_and_shoulders,
            self._is_triangle_breakout,
        ):
            result = detector(candles, swing_highs, swing_lows)
            if result is not None:
                results.append(result)

        if results:
            logger.debug(
                "Detected %d chart pattern(s) for %s %s: %s",
                len(results), candles[-1].symbol, candles[-1].timeframe,
                ", ".join(f"{r.name}({r.confidence})" for r in results),
            )

        return results

    @staticmethod
    def _find_swing_highs(
        candles: list[CandleData], window: int
    ) -> list[tuple[int, CandleData]]:
        """Find swing high points. A swing high at index i has a higher high
        than all candles within `window` positions on each side."""
        swing_highs = []
        for i in range(window, len(candles) - window):
            is_swing = True
            for j in range(1, window + 1):
                if candles[i].high <= candles[i - j].high or candles[i].high <= candles[i + j].high:
                    is_swing = False
                    break
            if is_swing:
                swing_highs.append((i, candles[i]))
        return swing_highs

    @staticmethod
    def _find_swing_lows(
        candles: list[CandleData], window: int
    ) -> list[tuple[int, CandleData]]:
        """Find swing low points. A swing low at index i has a lower low
        than all candles within `window` positions on each side."""
        swing_lows = []
        for i in range(window, len(candles) - window):
            is_swing = True
            for j in range(1, window + 1):
                if candles[i].low >= candles[i - j].low or candles[i].low >= candles[i + j].low:
                    is_swing = False
                    break
            if is_swing:
                swing_lows.append((i, candles[i]))
        return swing_lows

    @staticmethod
    def _prices_similar(price_a: Decimal, price_b: Decimal, tolerance: Decimal) -> bool:
        """Check if two prices are within tolerance of each other (percentage-based)."""
        max_price = max(price_a, price_b)
        if max_price <= 0:
            return price_a == price_b
        return abs(price_a - price_b) / max_price <= tolerance

    def _is_double_top(
        self,
        candles: list[CandleData],
        swing_highs: list[tuple[int, CandleData]],
        swing_lows: list[tuple[int, CandleData]],
    ) -> Optional[ChartPatternResult]:
        """Detect Double Top: two swing highs at similar price with valley between."""
        if len(swing_highs) < 2:
            return None

        # Check all pairs of swing highs for similar price
        for i in range(len(swing_highs) - 1):
            idx1, sh1 = swing_highs[i]
            for j in range(i + 1, len(swing_highs)):
                idx2, sh2 = swing_highs[j]

                # Peaks must be separated enough
                if idx2 - idx1 < SWING_WINDOW_SIZE:
                    continue

                # Peaks must be at similar price
                if not self._prices_similar(sh1.high, sh2.high, PRICE_SIMILARITY_TOLERANCE):
                    continue

                # Must have at least one swing low between the peaks
                valley_lows = [
                    (idx, sl) for idx, sl in swing_lows if idx1 < idx < idx2
                ]
                if not valley_lows:
                    continue

                # Use the deepest valley as the neckline
                _neckline_idx, neckline_candle = min(valley_lows, key=lambda x: x[1].low)
                support = neckline_candle.low
                resistance = (sh1.high + sh2.high) / 2

                return ChartPatternResult(
                    name="Double Top",
                    direction=Direction.SHORT,
                    confidence=DOUBLE_TOP_CONFIDENCE,
                    symbol=candles[-1].symbol,
                    timeframe=candles[-1].timeframe,
                    timestamp=candles[-1].timestamp,
                    support_level=support,
                    resistance_level=resistance,
                )
        return None

    def _is_double_bottom(
        self,
        candles: list[CandleData],
        swing_highs: list[tuple[int, CandleData]],
        swing_lows: list[tuple[int, CandleData]],
    ) -> Optional[ChartPatternResult]:
        """Detect Double Bottom: two swing lows at similar price with peak between."""
        if len(swing_lows) < 2:
            return None

        for i in range(len(swing_lows) - 1):
            idx1, sl1 = swing_lows[i]
            for j in range(i + 1, len(swing_lows)):
                idx2, sl2 = swing_lows[j]

                if idx2 - idx1 < SWING_WINDOW_SIZE:
                    continue

                if not self._prices_similar(sl1.low, sl2.low, PRICE_SIMILARITY_TOLERANCE):
                    continue

                # Must have at least one swing high between troughs
                peak_highs = [
                    (idx, sh) for idx, sh in swing_highs if idx1 < idx < idx2
                ]
                if not peak_highs:
                    continue

                # Use the highest peak as the neckline
                _neckline_idx, neckline_candle = max(peak_highs, key=lambda x: x[1].high)
                support = (sl1.low + sl2.low) / 2
                resistance = neckline_candle.high

                return ChartPatternResult(
                    name="Double Bottom",
                    direction=Direction.LONG,
                    confidence=DOUBLE_BOTTOM_CONFIDENCE,
                    symbol=candles[-1].symbol,
                    timeframe=candles[-1].timeframe,
                    timestamp=candles[-1].timestamp,
                    support_level=support,
                    resistance_level=resistance,
                )
        return None

    def _is_head_and_shoulders(
        self,
        candles: list[CandleData],
        swing_highs: list[tuple[int, CandleData]],
        swing_lows: list[tuple[int, CandleData]],
    ) -> Optional[ChartPatternResult]:
        """Detect Head & Shoulders: three swing highs where middle is highest,
        left and right shoulders at similar height."""
        if len(swing_highs) < 3:
            return None

        # Check all triplets of swing highs
        for i in range(len(swing_highs) - 2):
            idx_l, left = swing_highs[i]
            for j in range(i + 1, len(swing_highs) - 1):
                idx_h, head = swing_highs[j]
                for k in range(j + 1, len(swing_highs)):
                    idx_r, right = swing_highs[k]

                    # Head must be highest
                    if head.high <= left.high or head.high <= right.high:
                        continue

                    # Shoulders must be at similar height
                    if not self._prices_similar(left.high, right.high, SHOULDER_HEIGHT_TOLERANCE):
                        continue

                    # Must have swing lows between left–head and head–right (neckline)
                    left_head_lows = [
                        (idx, sl) for idx, sl in swing_lows if idx_l < idx < idx_h
                    ]
                    head_right_lows = [
                        (idx, sl) for idx, sl in swing_lows if idx_h < idx < idx_r
                    ]
                    if not left_head_lows or not head_right_lows:
                        continue

                    # Neckline = average of deepest lows between shoulder-head pairs
                    nl1 = min(left_head_lows, key=lambda x: x[1].low)[1].low
                    nl2 = min(head_right_lows, key=lambda x: x[1].low)[1].low
                    neckline = (nl1 + nl2) / 2

                    return ChartPatternResult(
                        name="Head & Shoulders",
                        direction=Direction.SHORT,
                        confidence=HEAD_AND_SHOULDERS_CONFIDENCE,
                        symbol=candles[-1].symbol,
                        timeframe=candles[-1].timeframe,
                        timestamp=candles[-1].timestamp,
                        support_level=neckline,
                        resistance_level=head.high,
                    )
        return None

    def _is_triangle_breakout(
        self,
        candles: list[CandleData],
        swing_highs: list[tuple[int, CandleData]],
        swing_lows: list[tuple[int, CandleData]],
    ) -> Optional[ChartPatternResult]:
        """Detect Triangle Breakout: converging trendlines with breakout on last candle."""
        if len(swing_highs) < 2 or len(swing_lows) < 2:
            return None
        if len(swing_highs) + len(swing_lows) < TRIANGLE_MIN_TOUCH_POINTS:
            return None

        # Use first and last swing highs for upper trendline
        idx_h1, sh1 = swing_highs[0]
        idx_h2, sh2 = swing_highs[-1]
        # Use first and last swing lows for lower trendline
        idx_l1, sl1 = swing_lows[0]
        idx_l2, sl2 = swing_lows[-1]

        # Need separation for trendline calculation
        if idx_h2 == idx_h1 or idx_l2 == idx_l1:
            return None

        # Check convergence: upper must be descending or flat, lower must be ascending or flat
        # At least one must be converging (not both flat)
        upper_slope = (sh2.high - sh1.high) / Decimal(str(idx_h2 - idx_h1))
        lower_slope = (sl2.low - sl1.low) / Decimal(str(idx_l2 - idx_l1))

        if upper_slope > 0 or lower_slope < 0:
            return None  # Not converging
        if upper_slope == 0 and lower_slope == 0:
            return None  # Parallel, not converging

        # Calculate trendline values at the last candle index
        last_idx = len(candles) - 1
        upper_at_last = sh1.high + upper_slope * Decimal(str(last_idx - idx_h1))
        lower_at_last = sl1.low + lower_slope * Decimal(str(last_idx - idx_l1))

        # Check breakout on last candle
        last_candle = candles[-1]
        if last_candle.close > upper_at_last:
            direction = Direction.LONG
        elif last_candle.close < lower_at_last:
            direction = Direction.SHORT
        else:
            return None  # No breakout

        return ChartPatternResult(
            name="Triangle Breakout",
            direction=direction,
            confidence=TRIANGLE_BREAKOUT_CONFIDENCE,
            symbol=candles[-1].symbol,
            timeframe=candles[-1].timeframe,
            timestamp=candles[-1].timestamp,
            support_level=lower_at_last,
            resistance_level=upper_at_last,
        )

    def _is_hammer(
        self, candle: CandleData, total_range: Decimal
    ) -> Optional[PatternResult]:
        body = abs(candle.close - candle.open)
        body_ratio = body / total_range

        if body_ratio > SMALL_BODY_MAX_RATIO:
            return None

        body_bottom = min(candle.open, candle.close)
        body_top = max(candle.open, candle.close)
        lower_shadow = body_bottom - candle.low
        upper_shadow = candle.high - body_top

        # Long lower shadow >= 2x body
        if body > 0 and lower_shadow < LONG_SHADOW_MIN_RATIO * body:
            return None

        # Minimal upper shadow <= 10% of range
        if upper_shadow > SHORT_SHADOW_MAX_RATIO * total_range:
            return None

        return PatternResult(
            name="Hammer",
            direction=Direction.LONG,
            confidence=HAMMER_CONFIDENCE,
            symbol=candle.symbol,
            timeframe=candle.timeframe,
            timestamp=candle.timestamp,
        )

    def _is_shooting_star(
        self, candle: CandleData, total_range: Decimal
    ) -> Optional[PatternResult]:
        body = abs(candle.close - candle.open)
        body_ratio = body / total_range

        if body_ratio > SMALL_BODY_MAX_RATIO:
            return None

        body_bottom = min(candle.open, candle.close)
        body_top = max(candle.open, candle.close)
        upper_shadow = candle.high - body_top
        lower_shadow = body_bottom - candle.low

        # Long upper shadow >= 2x body
        if body > 0 and upper_shadow < LONG_SHADOW_MIN_RATIO * body:
            return None

        # Minimal lower shadow <= 10% of range
        if lower_shadow > SHORT_SHADOW_MAX_RATIO * total_range:
            return None

        return PatternResult(
            name="Shooting Star",
            direction=Direction.SHORT,
            confidence=SHOOTING_STAR_CONFIDENCE,
            symbol=candle.symbol,
            timeframe=candle.timeframe,
            timestamp=candle.timestamp,
        )

    def _is_doji(
        self, candle: CandleData, total_range: Decimal
    ) -> Optional[PatternResult]:
        body = abs(candle.close - candle.open)

        if body > DOJI_TOLERANCE * total_range:
            return None

        return PatternResult(
            name="Doji",
            direction=Direction.NEUTRAL,
            confidence=DOJI_CONFIDENCE,
            symbol=candle.symbol,
            timeframe=candle.timeframe,
            timestamp=candle.timestamp,
        )

    def _is_marubozu(
        self, candle: CandleData, total_range: Decimal
    ) -> Optional[PatternResult]:
        body = abs(candle.close - candle.open)
        body_ratio = body / total_range

        if body_ratio < MARUBOZU_BODY_MIN_RATIO:
            return None

        direction = Direction.LONG if candle.close > candle.open else Direction.SHORT

        return PatternResult(
            name="Marubozu",
            direction=direction,
            confidence=MARUBOZU_CONFIDENCE,
            symbol=candle.symbol,
            timeframe=candle.timeframe,
            timestamp=candle.timestamp,
        )
