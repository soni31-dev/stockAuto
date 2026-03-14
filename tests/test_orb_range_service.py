"""Tests for ORBRangeService — Story 11.1.

Tests the persistence/service layer on top of ORBSetupDetector (Story 2.6).
Uses mocked AsyncSession to verify SQL generation and data flow.
"""

import logging
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.core.orb_detector import ORBConfig, ORBRangeData, ORBSetupDetector
from backend.core.pattern_detector import CandleData


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_range_data(
    symbol: str = "RELIANCE",
    trade_date: date | None = None,
    orb_high: Decimal = Decimal("2550.00"),
    orb_low: Decimal = Decimal("2530.00"),
    range_pct: Decimal = Decimal("0.79"),
    is_valid: bool = True,
) -> ORBRangeData:
    td = trade_date or date(2026, 3, 13)
    return ORBRangeData(
        symbol=symbol,
        trade_date=td,
        orb_high=orb_high,
        orb_low=orb_low,
        range_pct=range_pct,
        breakout_high_level=orb_high,
        breakout_low_level=orb_low,
        is_valid=is_valid,
        capture_start=datetime(td.year, td.month, td.day, 9, 15),
        capture_end=datetime(td.year, td.month, td.day, 9, 45),
    )


def _make_candle(
    symbol: str = "RELIANCE",
    high: float = 2550.0,
    low: float = 2530.0,
    open_: float = 2535.0,
    close: float = 2545.0,
    volume: int = 10000,
) -> CandleData:
    return CandleData(
        open=Decimal(str(open_)),
        high=Decimal(str(high)),
        low=Decimal(str(low)),
        close=Decimal(str(close)),
        volume=volume,
        symbol=symbol,
        timeframe="5m",
        timestamp=datetime(2026, 3, 13, 9, 20),
    )


def _mock_session() -> AsyncMock:
    """Create a mock AsyncSession with async execute."""
    session = AsyncMock()
    session.execute = AsyncMock()
    session.commit = AsyncMock()
    return session


def _make_db_row(range_data: ORBRangeData, account_id=None) -> SimpleNamespace:
    """Create a SimpleNamespace mimicking a DB row from SELECT."""
    return SimpleNamespace(
        symbol=range_data.symbol,
        trade_date=range_data.trade_date,
        orb_high=float(range_data.orb_high),
        orb_low=float(range_data.orb_low),
        range_pct=float(range_data.range_pct),
        breakout_high_level=float(range_data.breakout_high_level),
        breakout_low_level=float(range_data.breakout_low_level),
        is_valid=range_data.is_valid,
        capture_start=range_data.capture_start,
        capture_end=range_data.capture_end,
        account_id=account_id,
    )


# ===========================================================================
# Task 4.1 — ORBRangeService init: default config, custom config
# ===========================================================================

class TestORBRangeServiceInit:
    """Test ORBRangeService initialization."""

    def test_default_config(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        assert service.config == ORBConfig.defaults()
        assert isinstance(service.detector, ORBSetupDetector)

    def test_custom_config(self):
        from backend.services.orb_range_service import ORBRangeService

        custom = ORBConfig(min_range_pct=Decimal("1.0"))
        service = ORBRangeService(config=custom)
        assert service.config.min_range_pct == Decimal("1.0")


# ===========================================================================
# Task 4.2 — store_range: UPSERT single range (AC #1, #6)
# ===========================================================================

class TestStoreRange:
    """Test store_range UPSERT."""

    @pytest.mark.asyncio
    async def test_store_range_success(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()
        rd = _make_range_data()

        result = await service.store_range(session, rd)
        assert result is True
        session.execute.assert_called_once()

    @pytest.mark.asyncio
    async def test_store_range_with_account_id(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()
        rd = _make_range_data()
        acct = "abc-123"

        result = await service.store_range(session, rd, account_id=acct)
        assert result is True
        # Verify the SQL params include account_id
        call_args = session.execute.call_args
        params = call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("parameters", {})
        assert params["account_id"] == acct

    @pytest.mark.asyncio
    async def test_store_range_account_id_none(self):
        """AC #8: account_id defaults to NULL."""
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()
        rd = _make_range_data()

        await service.store_range(session, rd)
        call_args = session.execute.call_args
        params = call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("parameters", {})
        assert params["account_id"] is None


# ===========================================================================
# Task 4.3 — store_ranges: batch store (AC #1)
# ===========================================================================

class TestStoreRanges:
    """Test store_ranges batch."""

    @pytest.mark.asyncio
    async def test_store_multiple(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()
        ranges = [
            _make_range_data("RELIANCE"),
            _make_range_data("INFY", orb_high=Decimal("1800"), orb_low=Decimal("1790")),
        ]

        count = await service.store_ranges(session, ranges)
        assert count == 2
        assert session.execute.call_count == 2

    @pytest.mark.asyncio
    async def test_store_empty_list(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()

        count = await service.store_ranges(session, [])
        assert count == 0


# ===========================================================================
# Task 4.4 — capture_and_store: full pipeline (AC #1)
# ===========================================================================

class TestCaptureAndStore:
    """Test capture_and_store pipeline."""

    @pytest.mark.asyncio
    async def test_full_pipeline(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()
        candle_groups = {
            "RELIANCE": [_make_candle("RELIANCE", high=2550, low=2530)],
            "INFY": [_make_candle("INFY", high=1800, low=1790)],
        }
        td = date(2026, 3, 13)

        results = await service.capture_and_store(session, candle_groups, td)
        assert len(results) == 2  # Both symbols produce valid ranges
        assert session.execute.call_count == 2  # Both stored via UPSERT


# ===========================================================================
# Task 4.5 — Valid range stored with is_valid=TRUE (AC #2)
# ===========================================================================

class TestValidRangeStorage:
    """AC #2: valid range (>= 0.5%) has is_valid=TRUE."""

    @pytest.mark.asyncio
    async def test_valid_range_is_valid_true(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()
        rd = _make_range_data(range_pct=Decimal("0.79"), is_valid=True)

        await service.store_range(session, rd)
        call_args = session.execute.call_args
        params = call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("parameters", {})
        assert params["is_valid"] is True


# ===========================================================================
# Task 4.6 — Invalid range stored with is_valid=FALSE (AC #3)
# ===========================================================================

class TestInvalidRangeStorage:
    """AC #3: invalid range (< 0.5%) has is_valid=FALSE."""

    @pytest.mark.asyncio
    async def test_invalid_range_is_valid_false(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()
        rd = _make_range_data(range_pct=Decimal("0.3"), is_valid=False)

        await service.store_range(session, rd)
        call_args = session.execute.call_args
        params = call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("parameters", {})
        assert params["is_valid"] is False


# ===========================================================================
# Task 4.7 — get_valid_ranges: only is_valid=TRUE (AC #4)
# ===========================================================================

class TestGetValidRanges:
    """AC #4: get_valid_ranges returns only valid ranges."""

    @pytest.mark.asyncio
    async def test_returns_only_valid(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()

        valid_rd = _make_range_data("RELIANCE", is_valid=True)
        mock_result = MagicMock()
        mock_result.fetchall.return_value = [_make_db_row(valid_rd)]
        session.execute.return_value = mock_result

        ranges = await service.get_valid_ranges(session, date(2026, 3, 13))
        assert len(ranges) == 1
        assert ranges[0].symbol == "RELIANCE"
        assert ranges[0].is_valid is True

        # Verify SQL contains is_valid = TRUE
        sql_text = str(session.execute.call_args[0][0])
        assert "is_valid" in sql_text.lower()

    @pytest.mark.asyncio
    async def test_empty_result(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()
        mock_result = MagicMock()
        mock_result.fetchall.return_value = []
        session.execute.return_value = mock_result

        ranges = await service.get_valid_ranges(session, date(2026, 3, 13))
        assert ranges == []


# ===========================================================================
# Task 4.8 — get_all_ranges: returns all rows (AC #5)
# ===========================================================================

class TestGetAllRanges:
    """AC #5: get_all_ranges returns all rows for date."""

    @pytest.mark.asyncio
    async def test_returns_all(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()

        valid_rd = _make_range_data("RELIANCE", is_valid=True)
        invalid_rd = _make_range_data("INFY", is_valid=False, range_pct=Decimal("0.3"))
        mock_result = MagicMock()
        mock_result.fetchall.return_value = [
            _make_db_row(valid_rd),
            _make_db_row(invalid_rd),
        ]
        session.execute.return_value = mock_result

        ranges = await service.get_all_ranges(session, date(2026, 3, 13))
        assert len(ranges) == 2
        symbols = {r.symbol for r in ranges}
        assert symbols == {"RELIANCE", "INFY"}


# ===========================================================================
# Task 4.9 — UPSERT: second call updates, not duplicates (AC #6)
# ===========================================================================

class TestUpsertBehavior:
    """AC #6: UPSERT updates existing row."""

    @pytest.mark.asyncio
    async def test_upsert_sql_has_on_conflict(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()
        rd = _make_range_data()

        await service.store_range(session, rd)
        sql_text = str(session.execute.call_args[0][0])
        assert "on conflict" in sql_text.lower()
        assert "do update" in sql_text.lower()


# ===========================================================================
# Task 4.10 — account_id passed through (AC #8)
# ===========================================================================

class TestAccountId:
    """AC #8: account_id handling."""

    @pytest.mark.asyncio
    async def test_account_id_passed_to_sql(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()
        rd = _make_range_data()

        await service.store_range(session, rd, account_id="my-account-uuid")
        call_args = session.execute.call_args
        params = call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("parameters", {})
        assert params["account_id"] == "my-account-uuid"


# ===========================================================================
# Task 4.11 — Empty candle_groups: returns empty list (AC #9)
# ===========================================================================

class TestEmptyCandleGroups:
    """AC #9: empty or None candle_groups."""

    @pytest.mark.asyncio
    async def test_empty_dict(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()

        result = await service.capture_and_store(session, {}, date(2026, 3, 13))
        assert result == []
        session.execute.assert_not_called()

    @pytest.mark.asyncio
    async def test_none_candle_groups(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()

        result = await service.capture_and_store(session, None, date(2026, 3, 13))
        assert result == []
        session.execute.assert_not_called()


# ===========================================================================
# Task 4.12 — DB error on store: logged, continues (AC #10)
# ===========================================================================

class TestDBErrorHandling:
    """AC #10: DB error logged, processing continues."""

    @pytest.mark.asyncio
    async def test_db_error_logged_continues(self, caplog):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()
        session.execute = AsyncMock(side_effect=Exception("DB connection lost"))

        rd = _make_range_data()
        with caplog.at_level(logging.WARNING):
            result = await service.store_range(session, rd)
        assert result is False
        assert "Failed to store ORB range" in caplog.text

    @pytest.mark.asyncio
    async def test_batch_continues_after_error(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        session = _mock_session()

        # First call fails, second succeeds
        session.execute = AsyncMock(
            side_effect=[Exception("DB error"), MagicMock()]
        )

        ranges = [
            _make_range_data("RELIANCE"),
            _make_range_data("INFY"),
        ]

        count = await service.store_ranges(session, ranges)
        assert count == 1  # Only second succeeded


# ===========================================================================
# Task 4.13 — API endpoint: returns JSON with correct fields (AC #11)
# ===========================================================================

class TestORBRangesAPI:
    """AC #11: API endpoint tests."""

    @pytest.mark.asyncio
    async def test_endpoint_returns_ranges(self):
        """Test GET /api/v1/orb-ranges returns JSON array with correct fields."""
        from httpx import ASGITransport, AsyncClient

        from backend.api.dependencies import get_current_user, get_db
        from backend.main import app

        valid_rd = _make_range_data("RELIANCE", is_valid=True)
        mock_rows = [_make_db_row(valid_rd)]

        mock_result = MagicMock()
        mock_result.fetchall.return_value = mock_rows

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_session.close = AsyncMock()

        async def mock_get_db():
            yield mock_session

        app.dependency_overrides[get_db] = mock_get_db
        app.dependency_overrides[get_current_user] = lambda: "test-user"

        try:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.get("/api/v1/orb-ranges?date=2026-03-13")

            assert resp.status_code == 200
            data = resp.json()
            assert len(data) == 1
            assert data[0]["symbol"] == "RELIANCE"
            assert data[0]["is_valid"] is True
            assert "orb_high" in data[0]
            assert "orb_low" in data[0]
            assert "range_pct" in data[0]
            assert "capture_start" in data[0]
            assert "capture_end" in data[0]
        finally:
            app.dependency_overrides.clear()

    @pytest.mark.asyncio
    async def test_endpoint_date_defaults_to_today(self):
        """AC #11: date param defaults to today when not provided."""
        from httpx import ASGITransport, AsyncClient

        from backend.api.dependencies import get_current_user, get_db
        from backend.main import app

        mock_result = MagicMock()
        mock_result.fetchall.return_value = []

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_session.close = AsyncMock()

        async def mock_get_db():
            yield mock_session

        app.dependency_overrides[get_db] = mock_get_db
        app.dependency_overrides[get_current_user] = lambda: "test-user"

        try:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.get("/api/v1/orb-ranges")  # No date param

            assert resp.status_code == 200
            assert resp.json() == []
            # Verify execute was called (meaning date.today() was used)
            mock_session.execute.assert_called_once()
        finally:
            app.dependency_overrides.clear()


# ===========================================================================
# Task 4.14 — Row-to-ORBRangeData conversion
# ===========================================================================

class TestRowConversion:
    """Test _row_to_range_data conversion."""

    def test_convert_row_to_range_data(self):
        from backend.services.orb_range_service import ORBRangeService

        service = ORBRangeService()
        rd = _make_range_data("TCS")
        row = _make_db_row(rd)

        result = service._row_to_range_data(row)
        assert isinstance(result, ORBRangeData)
        assert result.symbol == "TCS"
        assert result.orb_high == Decimal("2550.00")
        assert result.is_valid is True
        assert result.trade_date == date(2026, 3, 13)
