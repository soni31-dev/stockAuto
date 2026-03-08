"""
Tests for triple candlestick pattern detection (Story 2.3).
"""

from datetime import datetime, timezone
from decimal import Decimal

from backend.core.pattern_detector import (
    CandleData,
    Direction,
    PatternDetector,
    PatternResult,
)


def _candle(
    open_: str, high: str, low: str, close: str,
    symbol: str = "RELIANCE", timeframe: str = "15M",
) -> CandleData:
    """Helper to build a CandleData with Decimal prices."""
    return CandleData(
        open=Decimal(open_),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        volume=100000,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=datetime(2026, 3, 8, 10, 0, tzinfo=timezone.utc),
    )


# --- Morning Star Tests (AC: #1) ---


class TestMorningStarDetection:
    """Tests for Morning Star pattern detection."""

    def test_textbook_morning_star_detected(self):
        """Textbook Morning Star: bearish strong first, doji-like second, bullish third penetrating 50%."""
        # First: bearish, O=110 C=100, body=10, range=12, ratio=0.83 (strong)
        # Second: doji-like, O=99 C=99.5, body=0.5, range=4, ratio=0.125 (small)
        # Third: bullish, O=98 C=106, penetration: 100 + 0.5*10 = 105, 106 >= 105 ✓
        first = _candle("110", "111", "99", "100")
        second = _candle("99", "101", "97", "99.5")
        third = _candle("98", "107", "97", "106")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Morning Star" in names

    def test_morning_star_direction_is_long(self):
        """Morning Star should signal LONG (bullish reversal)."""
        first = _candle("110", "111", "99", "100")
        second = _candle("99", "101", "97", "99.5")
        third = _candle("98", "107", "97", "106")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        star = next(r for r in results if r.name == "Morning Star")
        assert star.direction == Direction.LONG

    def test_morning_star_confidence_is_75(self):
        """Morning Star confidence should be 75 (+20 over single-candle)."""
        first = _candle("110", "111", "99", "100")
        second = _candle("99", "101", "97", "99.5")
        third = _candle("98", "107", "97", "106")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        star = next(r for r in results if r.name == "Morning Star")
        assert star.confidence == 75
        assert 0 <= star.confidence <= 100


# --- Evening Star Tests (AC: #2) ---


class TestEveningStarDetection:
    """Tests for Evening Star pattern detection."""

    def test_textbook_evening_star_detected(self):
        """Textbook Evening Star: bullish strong first, doji-like second, bearish third penetrating 50%."""
        # First: bullish, O=100 C=110, body=10, range=12, ratio=0.83 (strong)
        # Second: doji-like, O=111 C=111.5, body=0.5, range=4, ratio=0.125 (small)
        # Third: bearish, O=112 C=104, penetration: 110 - 0.5*10 = 105, 104 <= 105 ✓
        first = _candle("100", "111", "99", "110")
        second = _candle("111", "113", "109", "111.5")
        third = _candle("112", "113", "103", "104")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Evening Star" in names

    def test_evening_star_direction_is_short(self):
        """Evening Star should signal SHORT (bearish reversal)."""
        first = _candle("100", "111", "99", "110")
        second = _candle("111", "113", "109", "111.5")
        third = _candle("112", "113", "103", "104")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        star = next(r for r in results if r.name == "Evening Star")
        assert star.direction == Direction.SHORT

    def test_evening_star_confidence_is_75(self):
        """Evening Star confidence should be 75 (+20 over single-candle)."""
        first = _candle("100", "111", "99", "110")
        second = _candle("111", "113", "109", "111.5")
        third = _candle("112", "113", "103", "104")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        star = next(r for r in results if r.name == "Evening Star")
        assert star.confidence == 75
        assert 0 <= star.confidence <= 100


# --- Three White Soldiers Tests (AC: #3) ---


class TestThreeWhiteSoldiersDetection:
    """Tests for Three White Soldiers pattern detection."""

    def test_textbook_three_white_soldiers_detected(self):
        """Textbook Three White Soldiers: 3 strong bullish candles, progressive closes."""
        # First: bullish, O=100 C=110, body=10, range=12, ratio=0.83 (strong)
        # Second: bullish, O=105 C=115, body=10, range=12, opens within [100,110] ✓, close > 110 ✓
        # Third: bullish, O=110 C=120, body=10, range=12, opens within [105,115] ✓, close > 115 ✓
        first = _candle("100", "111", "99", "110")
        second = _candle("105", "116", "104", "115")
        third = _candle("110", "121", "109", "120")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Three White Soldiers" in names

    def test_three_white_soldiers_direction_is_long(self):
        """Three White Soldiers should signal LONG (bullish trend)."""
        first = _candle("100", "111", "99", "110")
        second = _candle("105", "116", "104", "115")
        third = _candle("110", "121", "109", "120")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        soldiers = next(r for r in results if r.name == "Three White Soldiers")
        assert soldiers.direction == Direction.LONG

    def test_three_white_soldiers_confidence_is_75(self):
        """Three White Soldiers confidence should be 75 (+20 over single-candle)."""
        first = _candle("100", "111", "99", "110")
        second = _candle("105", "116", "104", "115")
        third = _candle("110", "121", "109", "120")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        soldiers = next(r for r in results if r.name == "Three White Soldiers")
        assert soldiers.confidence == 75
        assert 0 <= soldiers.confidence <= 100


# --- Three Black Crows Tests (AC: #4) ---


class TestThreeBlackCrowsDetection:
    """Tests for Three Black Crows pattern detection."""

    def test_textbook_three_black_crows_detected(self):
        """Textbook Three Black Crows: 3 strong bearish candles, progressive closes."""
        # First: bearish, O=120 C=110, body=10, range=12, ratio=0.83 (strong)
        # Second: bearish, O=115 C=105, body=10, range=12, opens within [110,120] ✓, close < 110 ✓
        # Third: bearish, O=110 C=100, body=10, range=12, opens within [105,115] ✓, close < 105 ✓
        first = _candle("120", "121", "109", "110")
        second = _candle("115", "116", "104", "105")
        third = _candle("110", "111", "99", "100")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Three Black Crows" in names

    def test_three_black_crows_direction_is_short(self):
        """Three Black Crows should signal SHORT (bearish trend)."""
        first = _candle("120", "121", "109", "110")
        second = _candle("115", "116", "104", "105")
        third = _candle("110", "111", "99", "100")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        crows = next(r for r in results if r.name == "Three Black Crows")
        assert crows.direction == Direction.SHORT

    def test_three_black_crows_confidence_is_75(self):
        """Three Black Crows confidence should be 75 (+20 over single-candle)."""
        first = _candle("120", "121", "109", "110")
        second = _candle("115", "116", "104", "105")
        third = _candle("110", "111", "99", "100")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        crows = next(r for r in results if r.name == "Three Black Crows")
        assert crows.confidence == 75
        assert 0 <= crows.confidence <= 100


# --- Morning Star Boundary Tests ---


class TestMorningStarBoundary:
    """Tests for Morning Star boundary conditions."""

    def test_morning_star_at_exactly_50_percent_boundary(self):
        """Third candle closing exactly at 50% of first body should match."""
        # First: bearish O=110 C=100, body=10, penetration point = 100 + 0.5*10 = 105
        # Third: close at exactly 105
        first = _candle("110", "111", "99", "100")
        second = _candle("99", "101", "97", "99.5")
        third = _candle("98", "106", "97", "105")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Morning Star" in names

    def test_morning_star_rejected_below_50_percent(self):
        """Third candle closing just below 50% of first body should NOT match."""
        # Penetration point = 105, third closes at 104.9
        first = _candle("110", "111", "99", "100")
        second = _candle("99", "101", "97", "99.5")
        third = _candle("98", "106", "97", "104.9")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Morning Star" not in names

    def test_morning_star_rejected_second_candle_body_too_large(self):
        """Second candle body > 30% of its range should NOT match (not doji-like)."""
        # Second: O=97 C=99, body=2, range=4, ratio=0.50 > 0.30 → rejected
        first = _candle("110", "111", "99", "100")
        second = _candle("97", "101", "97", "99")
        third = _candle("98", "107", "97", "106")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Morning Star" not in names

    def test_morning_star_rejected_first_candle_weak_body(self):
        """First candle with weak body (< 50% of range) should NOT match."""
        # First: bearish, O=105 C=100, body=5, range=16, ratio=0.3125 < 0.50 → rejected
        first = _candle("105", "108", "92", "100")
        second = _candle("99", "101", "97", "99.5")
        third = _candle("98", "107", "97", "106")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Morning Star" not in names


# --- Evening Star Boundary Tests ---


class TestEveningStarBoundary:
    """Tests for Evening Star boundary conditions."""

    def test_evening_star_at_exactly_50_percent_boundary(self):
        """Third candle closing exactly at 50% of first body should match."""
        # First: bullish O=100 C=110, body=10, penetration point = 110 - 0.5*10 = 105
        # Third: close at exactly 105
        first = _candle("100", "111", "99", "110")
        second = _candle("111", "113", "109", "111.5")
        third = _candle("112", "113", "104", "105")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Evening Star" in names

    def test_evening_star_rejected_above_50_percent(self):
        """Third candle closing just above 50% of first body should NOT match."""
        # Penetration point = 105, third closes at 105.1
        first = _candle("100", "111", "99", "110")
        second = _candle("111", "113", "109", "111.5")
        third = _candle("112", "113", "104", "105.1")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Evening Star" not in names

    def test_evening_star_rejected_second_candle_body_too_large(self):
        """Second candle body > 30% of its range should NOT match (not doji-like)."""
        # Second: O=111 C=113, body=2, range=4, ratio=0.50 > 0.30 → rejected
        first = _candle("100", "111", "99", "110")
        second = _candle("111", "115", "111", "113")
        third = _candle("112", "113", "103", "104")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Evening Star" not in names

    def test_evening_star_rejected_first_candle_weak_body(self):
        """First candle with weak body (< 50% of range) should NOT match."""
        # First: bullish, O=105 C=110, body=5, range=16, ratio=0.3125 < 0.50 → rejected
        first = _candle("105", "118", "102", "110")
        second = _candle("111", "113", "109", "111.5")
        third = _candle("112", "113", "103", "104")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Evening Star" not in names


# --- Three White Soldiers Boundary Tests ---


class TestThreeWhiteSoldiersBoundary:
    """Tests for Three White Soldiers boundary conditions."""

    def test_rejected_when_candle_opens_outside_prior_body(self):
        """Second candle opening outside first candle's body should NOT match."""
        # First: bullish O=100 C=110, body [100, 110]
        # Second: O=112 (outside [100, 110]) → rejected
        first = _candle("100", "111", "99", "110")
        second = _candle("112", "123", "111", "122")
        third = _candle("117", "128", "116", "127")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Three White Soldiers" not in names

    def test_rejected_when_closes_not_progressively_higher(self):
        """Closes must be progressively higher: first < second < third."""
        # First: C=110, Second: C=115, Third: C=114 (not higher than second) → rejected
        first = _candle("100", "111", "99", "110")
        second = _candle("105", "116", "104", "115")
        third = _candle("110", "115", "109", "114")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Three White Soldiers" not in names


# --- Three Black Crows Boundary Tests ---


class TestThreeBlackCrowsBoundary:
    """Tests for Three Black Crows boundary conditions."""

    def test_rejected_when_candle_opens_outside_prior_body(self):
        """Second candle opening outside first candle's body should NOT match."""
        # First: bearish O=120 C=110, body [110, 120]
        # Second: O=108 (outside [110, 120], below first.close) → rejected
        first = _candle("120", "121", "109", "110")
        second = _candle("108", "109", "97", "98")
        third = _candle("103", "104", "92", "93")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Three Black Crows" not in names

    def test_rejected_when_closes_not_progressively_lower(self):
        """Closes must be progressively lower: first > second > third."""
        # First: C=110, Second: C=105, Third: C=106 (not lower than second) → rejected
        first = _candle("120", "121", "109", "110")
        second = _candle("115", "116", "104", "105")
        third = _candle("110", "111", "105", "106")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        names = [r.name for r in results]
        assert "Three Black Crows" not in names


# --- No Pattern / Empty Result Tests (AC: #6) ---


class TestNoTriplePatternDetected:
    """Tests for candle triplets that match no triple patterns."""

    def test_ordinary_triplet_returns_empty(self):
        """Three ordinary candles matching no triple pattern return empty list."""
        # Mixed candles: bullish, bearish, bullish with no pattern relationship
        first = _candle("95", "100", "90", "97")
        second = _candle("98", "99", "93", "94")
        third = _candle("95", "98", "92", "96")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        assert isinstance(results, list)
        assert len(results) == 0

    def test_all_zero_range_candles_returns_empty(self):
        """All zero-range candles should return empty list, not crash."""
        first = _candle("100", "100", "100", "100")
        second = _candle("100", "100", "100", "100")
        third = _candle("100", "100", "100", "100")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        assert results == []


# --- Confidence Score Tests (AC: #5) ---


class TestTriplePatternConfidence:
    """Tests for triple-candle pattern confidence scores."""

    def test_confidence_scores_within_range_and_plus_20(self):
        """All triple-candle patterns should have confidence 0-100 and +20 over single-candle."""
        detector = PatternDetector()

        # Morning Star
        first = _candle("110", "111", "99", "100")
        second = _candle("99", "101", "97", "99.5")
        third = _candle("98", "107", "97", "106")
        ms_results = detector.detect_triple_patterns(first, second, third)
        ms = next(r for r in ms_results if r.name == "Morning Star")
        assert 0 <= ms.confidence <= 100
        assert ms.confidence >= 55 + 20  # +20 over single-candle base (Hammer=55)

        # Evening Star
        first = _candle("100", "111", "99", "110")
        second = _candle("111", "113", "109", "111.5")
        third = _candle("112", "113", "103", "104")
        es_results = detector.detect_triple_patterns(first, second, third)
        es = next(r for r in es_results if r.name == "Evening Star")
        assert 0 <= es.confidence <= 100
        assert es.confidence >= 55 + 20  # +20 over single-candle base (Shooting Star=55)

        # Three White Soldiers
        first = _candle("100", "111", "99", "110")
        second = _candle("105", "116", "104", "115")
        third = _candle("110", "121", "109", "120")
        tws_results = detector.detect_triple_patterns(first, second, third)
        tws = next(r for r in tws_results if r.name == "Three White Soldiers")
        assert 0 <= tws.confidence <= 100
        assert tws.confidence >= 55 + 20

        # Three Black Crows
        first = _candle("120", "121", "109", "110")
        second = _candle("115", "116", "104", "105")
        third = _candle("110", "111", "99", "100")
        tbc_results = detector.detect_triple_patterns(first, second, third)
        tbc = next(r for r in tbc_results if r.name == "Three Black Crows")
        assert 0 <= tbc.confidence <= 100
        assert tbc.confidence >= 55 + 20


# --- PatternResult Structure Tests (AC: #5) ---


class TestTriplePatternResultFields:
    """Tests for PatternResult data structure from triple patterns."""

    def test_pattern_result_has_all_required_fields(self):
        """PatternResult must contain name, direction, confidence, symbol, timeframe, timestamp."""
        first = _candle("110", "111", "99", "100")
        second = _candle("99", "101", "97", "99.5")
        third = _candle("98", "107", "97", "106")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        assert len(results) > 0
        result = results[0]
        assert hasattr(result, "name")
        assert hasattr(result, "direction")
        assert hasattr(result, "confidence")
        assert hasattr(result, "symbol")
        assert hasattr(result, "timeframe")
        assert hasattr(result, "timestamp")

    def test_pattern_result_symbol_matches_candle(self):
        """PatternResult symbol should match the input candle's symbol."""
        first = _candle("110", "111", "99", "100", symbol="INFY")
        second = _candle("99", "101", "97", "99.5", symbol="INFY")
        third = _candle("98", "107", "97", "106", symbol="INFY")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        for r in results:
            assert r.symbol == "INFY"

    def test_pattern_result_timeframe_matches_candle(self):
        """PatternResult timeframe should match the input candle's timeframe."""
        first = _candle("110", "111", "99", "100", timeframe="1H")
        second = _candle("99", "101", "97", "99.5", timeframe="1H")
        third = _candle("98", "107", "97", "106", timeframe="1H")
        detector = PatternDetector()
        results = detector.detect_triple_patterns(first, second, third)
        for r in results:
            assert r.timeframe == "1H"


# --- Performance Tests (AC: #7) ---


class TestTriplePatternPerformance:
    """Tests for triple detection performance."""

    def test_detection_completes_quickly(self):
        """detect_triple_patterns should complete in <50ms for a single candle triplet."""
        import time

        first = _candle("110", "111", "99", "100")
        second = _candle("99", "101", "97", "99.5")
        third = _candle("98", "107", "97", "106")
        detector = PatternDetector()

        start = time.perf_counter()
        for _ in range(100):
            detector.detect_triple_patterns(first, second, third)
        elapsed = time.perf_counter() - start

        avg_ms = (elapsed / 100) * 1000
        assert avg_ms < 50, f"Average detection took {avg_ms:.2f}ms, exceeds 50ms budget"


# --- Thread Safety Tests (AC: #7) ---


class TestTriplePatternThreadSafety:
    """Tests for thread-safe triple pattern usage."""

    def test_concurrent_detection_no_errors(self):
        """Multiple threads calling detect_triple_patterns should not raise."""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        detector = PatternDetector()
        triplets = [
            # Morning Star
            (_candle("110", "111", "99", "100"),
             _candle("99", "101", "97", "99.5"),
             _candle("98", "107", "97", "106")),
            # Evening Star
            (_candle("100", "111", "99", "110"),
             _candle("111", "113", "109", "111.5"),
             _candle("112", "113", "103", "104")),
            # Three White Soldiers
            (_candle("100", "111", "99", "110"),
             _candle("105", "116", "104", "115"),
             _candle("110", "121", "109", "120")),
            # Three Black Crows
            (_candle("120", "121", "109", "110"),
             _candle("115", "116", "104", "105"),
             _candle("110", "111", "99", "100")),
        ]

        results = []
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [
                executor.submit(detector.detect_triple_patterns, f, s, t)
                for f, s, t in triplets * 10
            ]
            for future in as_completed(futures):
                results.append(future.result())

        assert len(results) == 40
        for r in results:
            assert isinstance(r, list)
