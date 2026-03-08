"""Candlestick pattern detection engine.

Detects single-candle patterns (Hammer, Shooting Star, Doji, Marubozu),
dual-candle patterns (Engulfing, Piercing, Dark Cloud Cover),
and triple-candle patterns (Morning Star, Evening Star, Three White Soldiers,
Three Black Crows) from OHLC candle data using ratio-based analysis.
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


class PatternDetector:
    """Stateless candlestick pattern detector. Thread-safe."""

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
