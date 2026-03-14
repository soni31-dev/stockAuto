"""Tests for historical data loader service.

Story 15.1: Historical Data Loader with Candle Reconstruction
"""

from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.services.historical_data_loader import (
    _fetch_from_fyers,
    load_historical_data,
)

IST = timezone(timedelta(hours=5, minutes=30))


def _mock_fyers_response(num_candles: int = 5) -> dict:
    """Create a mock FYERS history response."""
    base_ts = datetime(2024, 1, 15, 9, 15, tzinfo=IST).timestamp()
    candles = []
    for i in range(num_candles):
        candles.append([
            int(base_ts + i * 300),  # timestamp (5-min intervals)
            100.0 + i,               # open
            102.0 + i,               # high
            98.0 + i,                # low
            101.0 + i,               # close
            1000 + i * 100,          # volume
        ])
    return {"s": "ok", "candles": candles}


class TestFetchFromFyers:
    """Test FYERS API fetching with retry logic."""

    @pytest.mark.asyncio
    async def test_successful_fetch(self):
        client = MagicMock()
        client.history.return_value = _mock_fyers_response(5)

        result = await _fetch_from_fyers(
            client, "NSE:RELIANCE-EQ", "2024-01-15", "2024-01-15"
        )
        assert len(result) == 5
        assert result[0]["open"] == 100.0
        assert result[0]["volume"] == 1000

    @pytest.mark.asyncio
    async def test_api_error_with_retry(self):
        client = MagicMock()
        client.history.side_effect = [
            {"s": "error", "message": "Rate limit"},
            _mock_fyers_response(3),
        ]

        with patch("backend.services.historical_data_loader.asyncio.sleep", new_callable=AsyncMock):
            result = await _fetch_from_fyers(
                client, "NSE:RELIANCE-EQ", "2024-01-15", "2024-01-15"
            )
        assert len(result) == 3

    @pytest.mark.asyncio
    async def test_all_retries_exhausted(self):
        client = MagicMock()
        client.history.return_value = {"s": "error", "message": "Server error"}

        with patch("backend.services.historical_data_loader.asyncio.sleep", new_callable=AsyncMock):
            result = await _fetch_from_fyers(
                client, "NSE:RELIANCE-EQ", "2024-01-15", "2024-01-15"
            )
        assert result == []

    @pytest.mark.asyncio
    async def test_exception_with_retry(self):
        client = MagicMock()
        client.history.side_effect = [
            ConnectionError("Network error"),
            _mock_fyers_response(2),
        ]

        with patch("backend.services.historical_data_loader.asyncio.sleep", new_callable=AsyncMock):
            result = await _fetch_from_fyers(
                client, "NSE:RELIANCE-EQ", "2024-01-15", "2024-01-15"
            )
        assert len(result) == 2


class TestLoadHistoricalData:
    """Test the main data loading orchestrator."""

    @pytest.mark.asyncio
    async def test_load_without_client_or_cache(self):
        db = AsyncMock()
        # Mock empty cache
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        db.execute.return_value = mock_result

        result = await load_historical_data(
            db=db,
            symbols=["NSE:RELIANCE-EQ"],
            start_date=date(2024, 1, 15),
            end_date=date(2024, 1, 15),
            fyers_client=None,
        )
        assert "NSE:RELIANCE-EQ" in result
        assert result["NSE:RELIANCE-EQ"]["5M"] == []

    @pytest.mark.asyncio
    async def test_load_returns_all_timeframes(self):
        db = AsyncMock()
        # Mock empty cache
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        db.execute.return_value = mock_result

        client = MagicMock()
        client.history.return_value = _mock_fyers_response(15)

        result = await load_historical_data(
            db=db,
            symbols=["NSE:RELIANCE-EQ"],
            start_date=date(2024, 1, 15),
            end_date=date(2024, 1, 15),
            fyers_client=client,
        )
        data = result["NSE:RELIANCE-EQ"]
        assert "5M" in data
        assert "15M" in data
        assert "1H" in data
        assert len(data["5M"]) == 15
