"""Tests for FII/DII data scraper (Story 8.1)."""

import asyncio
import logging
from dataclasses import FrozenInstanceError
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _make_async_cm(mock_resp):
    """Make a mock response usable as an async context manager."""
    mock_resp.__aenter__ = AsyncMock(return_value=mock_resp)
    mock_resp.__aexit__ = AsyncMock(return_value=False)
    return mock_resp


# ═══════════════════════════════════════════════════════════════════════
# Task 1: FIIDIIScraperConfig + FIIDIIResult
# ═══════════════════════════════════════════════════════════════════════


class TestFIIDIIScraperConfigDefaults:
    """Test FIIDIIScraperConfig default values."""

    def test_defaults_enabled(self):
        from backend.services.fii_dii_scraper import FIIDIIScraperConfig
        config = FIIDIIScraperConfig.defaults()
        assert config.enabled is True

    def test_defaults_fetch_time(self):
        from backend.services.fii_dii_scraper import FIIDIIScraperConfig
        config = FIIDIIScraperConfig.defaults()
        assert config.fetch_time == "19:00"

    def test_defaults_timeout_seconds(self):
        from backend.services.fii_dii_scraper import FIIDIIScraperConfig
        config = FIIDIIScraperConfig.defaults()
        assert config.timeout_seconds == 30

    def test_defaults_retry_attempts(self):
        from backend.services.fii_dii_scraper import FIIDIIScraperConfig
        config = FIIDIIScraperConfig.defaults()
        assert config.retry_attempts == 3

    def test_defaults_data_source_url(self):
        from backend.services.fii_dii_scraper import FIIDIIScraperConfig
        config = FIIDIIScraperConfig.defaults()
        assert config.data_source_url == "https://www.nseindia.com/api/fiidiiTradeReact"

    def test_frozen(self):
        from backend.services.fii_dii_scraper import FIIDIIScraperConfig
        config = FIIDIIScraperConfig.defaults()
        with pytest.raises((AttributeError, FrozenInstanceError)):
            config.enabled = False

    def test_custom_values(self):
        from backend.services.fii_dii_scraper import FIIDIIScraperConfig
        config = FIIDIIScraperConfig(
            enabled=False,
            fetch_time="18:30",
            timeout_seconds=60,
            retry_attempts=5,
            data_source_url="https://example.com/api",
        )
        assert config.enabled is False
        assert config.fetch_time == "18:30"
        assert config.timeout_seconds == 60
        assert config.retry_attempts == 5


class TestFIIDIIScraperConfigFromDatabase:
    """Test FIIDIIScraperConfig.from_database() loading."""

    def test_from_database_full_params(self):
        from backend.services.fii_dii_scraper import FIIDIIScraperConfig
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="fii_scraper_enabled", parameter_value="false", data_type="bool"),
            MagicMock(parameter_name="fii_scraper_time", parameter_value="18:00", data_type="string"),
            MagicMock(parameter_name="fii_scraper_timeout_seconds", parameter_value="45", data_type="int"),
            MagicMock(parameter_name="fii_scraper_retry_attempts", parameter_value="5", data_type="int"),
            MagicMock(parameter_name="fii_scraper_data_source_url", parameter_value="https://custom.url/api", data_type="string"),
        ]
        config = FIIDIIScraperConfig.from_database(session)
        assert config.enabled is False
        assert config.fetch_time == "18:00"
        assert config.timeout_seconds == 45
        assert config.retry_attempts == 5
        assert config.data_source_url == "https://custom.url/api"

    def test_from_database_partial_params(self):
        from backend.services.fii_dii_scraper import FIIDIIScraperConfig
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="fii_scraper_timeout_seconds", parameter_value="60", data_type="int"),
        ]
        config = FIIDIIScraperConfig.from_database(session)
        assert config.enabled is True  # default
        assert config.fetch_time == "19:00"  # default
        assert config.timeout_seconds == 60  # from DB
        assert config.retry_attempts == 3  # default

    def test_from_database_empty_result(self):
        from backend.services.fii_dii_scraper import FIIDIIScraperConfig
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = []
        config = FIIDIIScraperConfig.from_database(session)
        assert config.enabled is True
        assert config.timeout_seconds == 30

    def test_from_database_query_failure(self):
        from backend.services.fii_dii_scraper import FIIDIIScraperConfig
        session = MagicMock()
        session.execute.side_effect = Exception("DB error")
        config = FIIDIIScraperConfig.from_database(session)
        assert config.enabled is True
        assert config.timeout_seconds == 30

    def test_from_database_invalid_value_uses_default(self):
        from backend.services.fii_dii_scraper import FIIDIIScraperConfig
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="fii_scraper_timeout_seconds", parameter_value="not_a_number", data_type="int"),
        ]
        config = FIIDIIScraperConfig.from_database(session)
        assert config.timeout_seconds == 30  # falls back to default

    def test_from_database_unknown_param_ignored(self):
        from backend.services.fii_dii_scraper import FIIDIIScraperConfig
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="fii_unknown_param", parameter_value="xyz", data_type="string"),
        ]
        config = FIIDIIScraperConfig.from_database(session)
        assert config == FIIDIIScraperConfig.defaults()


class TestFIIDIIResult:
    """Test FIIDIIResult frozen dataclass."""

    def test_success_result(self):
        from backend.services.fii_dii_scraper import FIIDIIResult
        result = FIIDIIResult(
            data_date=date(2026, 3, 11),
            fii_buy_cr=Decimal("12345.67"),
            fii_sell_cr=Decimal("11234.56"),
            fii_net_cr=Decimal("1111.11"),
            dii_buy_cr=Decimal("9876.54"),
            dii_sell_cr=Decimal("10234.56"),
            dii_net_cr=Decimal("-358.02"),
            success=True,
            error_reason=None,
            data_source="nse_api",
        )
        assert result.success is True
        assert result.fii_net_cr == Decimal("1111.11")
        assert result.dii_net_cr == Decimal("-358.02")
        assert result.data_source == "nse_api"

    def test_failure_result(self):
        from backend.services.fii_dii_scraper import FIIDIIResult
        result = FIIDIIResult(
            data_date=date(2026, 3, 11),
            fii_buy_cr=None,
            fii_sell_cr=None,
            fii_net_cr=None,
            dii_buy_cr=None,
            dii_sell_cr=None,
            dii_net_cr=None,
            success=False,
            error_reason="NSE API returned 403",
            data_source="nse_api",
        )
        assert result.success is False
        assert result.error_reason == "NSE API returned 403"
        assert result.fii_net_cr is None

    def test_frozen(self):
        from backend.services.fii_dii_scraper import FIIDIIResult
        result = FIIDIIResult(
            data_date=date(2026, 3, 11),
            fii_buy_cr=Decimal("100.0"),
            fii_sell_cr=Decimal("50.0"),
            fii_net_cr=Decimal("50.0"),
            dii_buy_cr=Decimal("80.0"),
            dii_sell_cr=Decimal("70.0"),
            dii_net_cr=Decimal("10.0"),
            success=True,
            error_reason=None,
            data_source="nse_api",
        )
        with pytest.raises((AttributeError, FrozenInstanceError)):
            result.success = False


# ═══════════════════════════════════════════════════════════════════════
# Task 2: FIIDIIScraper engine
# ═══════════════════════════════════════════════════════════════════════


class TestFIIDIIScraperFetch:
    """Test FIIDIIScraper.fetch_fii_dii() with mocked HTTP."""

    SAMPLE_RESPONSE = [
        {
            "category": "FII/FPI *",
            "date": "11-Mar-2026",
            "buyValue": "12345.67",
            "sellValue": "11234.56",
            "netValue": "1111.11",
        },
        {
            "category": "DII *",
            "date": "11-Mar-2026",
            "buyValue": "9876.54",
            "sellValue": "10234.56",
            "netValue": "-358.02",
        },
    ]

    @pytest.mark.asyncio
    async def test_successful_fetch(self):
        from backend.services.fii_dii_scraper import FIIDIIScraper, FIIDIIScraperConfig

        config = FIIDIIScraperConfig(
            enabled=True,
            fetch_time="19:00",
            timeout_seconds=30,
            retry_attempts=1,
            data_source_url="https://www.nseindia.com/api/fiidiiTradeReact",
        )
        scraper = FIIDIIScraper(config)

        mock_session = AsyncMock()
        mock_homepage_resp = _make_async_cm(AsyncMock(status=200))
        mock_api_resp = _make_async_cm(AsyncMock(status=200))
        mock_api_resp.json = AsyncMock(return_value=self.SAMPLE_RESPONSE)

        mock_session.get = MagicMock(side_effect=[mock_homepage_resp, mock_api_resp])
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        with patch("aiohttp.ClientSession", return_value=mock_session):
            result = await scraper.fetch_fii_dii(date(2026, 3, 11))

        assert result.success is True
        assert result.data_date == date(2026, 3, 11)
        assert result.fii_buy_cr == Decimal("12345.67")
        assert result.fii_sell_cr == Decimal("11234.56")
        assert result.fii_net_cr == Decimal("1111.11")
        assert result.dii_buy_cr == Decimal("9876.54")
        assert result.dii_sell_cr == Decimal("10234.56")
        assert result.dii_net_cr == Decimal("-358.02")

    @pytest.mark.asyncio
    async def test_homepage_403_still_fetches_api(self):
        """A 403 on the NSE homepage must not abort the fetch.

        Regression: NSE bot-blocks the homepage from datacenter IPs but still
        returns the Set-Cookie headers the API needs. Treating that 403 as
        fatal meant the API was never called and no FII/DII data was ever
        collected in production.
        """
        from backend.services.fii_dii_scraper import FIIDIIScraper, FIIDIIScraperConfig

        config = FIIDIIScraperConfig(
            enabled=True, fetch_time="19:00", timeout_seconds=30,
            retry_attempts=1, data_source_url="https://www.nseindia.com/api/fiidiiTradeReact",
        )
        scraper = FIIDIIScraper(config)

        mock_session = AsyncMock()
        mock_homepage_resp = _make_async_cm(AsyncMock(status=403))  # bot-blocked
        mock_api_resp = _make_async_cm(AsyncMock(status=200))
        mock_api_resp.json = AsyncMock(return_value=self.SAMPLE_RESPONSE)

        mock_session.get = MagicMock(side_effect=[mock_homepage_resp, mock_api_resp])
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        with patch("aiohttp.ClientSession", return_value=mock_session):
            result = await scraper.fetch_fii_dii(date(2026, 3, 11))

        assert result.success is True
        assert result.fii_net_cr == Decimal("1111.11")
        assert mock_session.get.call_count == 2  # homepage AND api were called

    @pytest.mark.asyncio
    async def test_negative_net_values(self):
        from backend.services.fii_dii_scraper import FIIDIIScraper, FIIDIIScraperConfig

        config = FIIDIIScraperConfig(
            enabled=True, fetch_time="19:00", timeout_seconds=30,
            retry_attempts=1, data_source_url="https://www.nseindia.com/api/fiidiiTradeReact",
        )
        scraper = FIIDIIScraper(config)

        response_data = [
            {"category": "FII/FPI *", "date": "11-Mar-2026",
             "buyValue": "5000.00", "sellValue": "8000.00", "netValue": "-3000.00"},
            {"category": "DII *", "date": "11-Mar-2026",
             "buyValue": "7000.00", "sellValue": "6000.00", "netValue": "1000.00"},
        ]

        mock_session = AsyncMock()
        mock_homepage_resp = _make_async_cm(AsyncMock(status=200))
        mock_api_resp = _make_async_cm(AsyncMock(status=200))
        mock_api_resp.json = AsyncMock(return_value=response_data)
        mock_session.get = MagicMock(side_effect=[mock_homepage_resp, mock_api_resp])
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        with patch("aiohttp.ClientSession", return_value=mock_session):
            result = await scraper.fetch_fii_dii(date(2026, 3, 11))

        assert result.success is True
        assert result.fii_net_cr == Decimal("-3000.00")
        assert result.dii_net_cr == Decimal("1000.00")

    @pytest.mark.asyncio
    async def test_http_error_returns_failure(self):
        import aiohttp
        from backend.services.fii_dii_scraper import FIIDIIScraper, FIIDIIScraperConfig

        config = FIIDIIScraperConfig(
            enabled=True, fetch_time="19:00", timeout_seconds=30,
            retry_attempts=1, data_source_url="https://www.nseindia.com/api/fiidiiTradeReact",
        )
        scraper = FIIDIIScraper(config)

        mock_session = AsyncMock()
        mock_session.get = MagicMock(side_effect=aiohttp.ClientError("Connection failed"))
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        with patch("aiohttp.ClientSession", return_value=mock_session):
            result = await scraper.fetch_fii_dii(date(2026, 3, 11))

        assert result.success is False
        assert result.error_reason is not None
        assert result.fii_net_cr is None

    @pytest.mark.asyncio
    async def test_api_403_returns_failure(self):
        from backend.services.fii_dii_scraper import FIIDIIScraper, FIIDIIScraperConfig

        config = FIIDIIScraperConfig(
            enabled=True, fetch_time="19:00", timeout_seconds=30,
            retry_attempts=1, data_source_url="https://www.nseindia.com/api/fiidiiTradeReact",
        )
        scraper = FIIDIIScraper(config)

        mock_session = AsyncMock()
        mock_homepage_resp = _make_async_cm(AsyncMock(status=200))
        mock_api_resp = _make_async_cm(AsyncMock(status=403))
        mock_api_resp.text = AsyncMock(return_value="Forbidden")
        mock_session.get = MagicMock(side_effect=[mock_homepage_resp, mock_api_resp])
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        with patch("aiohttp.ClientSession", return_value=mock_session):
            result = await scraper.fetch_fii_dii(date(2026, 3, 11))

        assert result.success is False
        assert "403" in result.error_reason

    @pytest.mark.asyncio
    async def test_missing_fii_data_returns_failure(self):
        from backend.services.fii_dii_scraper import FIIDIIScraper, FIIDIIScraperConfig

        config = FIIDIIScraperConfig(
            enabled=True, fetch_time="19:00", timeout_seconds=30,
            retry_attempts=1, data_source_url="https://www.nseindia.com/api/fiidiiTradeReact",
        )
        scraper = FIIDIIScraper(config)

        # Only DII data, no FII
        response_data = [
            {"category": "DII *", "date": "11-Mar-2026",
             "buyValue": "7000.00", "sellValue": "6000.00", "netValue": "1000.00"},
        ]

        mock_session = AsyncMock()
        mock_homepage_resp = _make_async_cm(AsyncMock(status=200))
        mock_api_resp = _make_async_cm(AsyncMock(status=200))
        mock_api_resp.json = AsyncMock(return_value=response_data)
        mock_session.get = MagicMock(side_effect=[mock_homepage_resp, mock_api_resp])
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        with patch("aiohttp.ClientSession", return_value=mock_session):
            result = await scraper.fetch_fii_dii(date(2026, 3, 11))

        assert result.success is False
        assert "FII" in result.error_reason

    @pytest.mark.asyncio
    async def test_timeout_returns_failure(self):
        from backend.services.fii_dii_scraper import FIIDIIScraper, FIIDIIScraperConfig

        config = FIIDIIScraperConfig(
            enabled=True, fetch_time="19:00", timeout_seconds=30,
            retry_attempts=1, data_source_url="https://www.nseindia.com/api/fiidiiTradeReact",
        )
        scraper = FIIDIIScraper(config)

        mock_session = AsyncMock()
        mock_session.get = MagicMock(side_effect=asyncio.TimeoutError("Request timed out"))
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        with patch("aiohttp.ClientSession", return_value=mock_session):
            result = await scraper.fetch_fii_dii(date(2026, 3, 11))

        assert result.success is False
        assert result.error_reason is not None
        assert result.fii_net_cr is None

    @pytest.mark.asyncio
    async def test_non_list_response_returns_failure(self):
        from backend.services.fii_dii_scraper import FIIDIIScraper, FIIDIIScraperConfig

        config = FIIDIIScraperConfig(
            enabled=True, fetch_time="19:00", timeout_seconds=30,
            retry_attempts=1, data_source_url="https://www.nseindia.com/api/fiidiiTradeReact",
        )
        scraper = FIIDIIScraper(config)

        # API returns a dict instead of a list
        response_data = {"error": "rate limited"}

        mock_session = AsyncMock()
        mock_homepage_resp = _make_async_cm(AsyncMock(status=200))
        mock_api_resp = _make_async_cm(AsyncMock(status=200))
        mock_api_resp.json = AsyncMock(return_value=response_data)
        mock_session.get = MagicMock(side_effect=[mock_homepage_resp, mock_api_resp])
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        with patch("aiohttp.ClientSession", return_value=mock_session):
            result = await scraper.fetch_fii_dii(date(2026, 3, 11))

        assert result.success is False
        assert "expected list" in result.error_reason

    @pytest.mark.asyncio
    async def test_json_parse_error_returns_failure(self):
        from backend.services.fii_dii_scraper import FIIDIIScraper, FIIDIIScraperConfig

        config = FIIDIIScraperConfig(
            enabled=True, fetch_time="19:00", timeout_seconds=30,
            retry_attempts=1, data_source_url="https://www.nseindia.com/api/fiidiiTradeReact",
        )
        scraper = FIIDIIScraper(config)

        mock_session = AsyncMock()
        mock_homepage_resp = _make_async_cm(AsyncMock(status=200))
        mock_api_resp = _make_async_cm(AsyncMock(status=200))
        mock_api_resp.json = AsyncMock(side_effect=Exception("Invalid JSON"))
        mock_session.get = MagicMock(side_effect=[mock_homepage_resp, mock_api_resp])
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        with patch("aiohttp.ClientSession", return_value=mock_session):
            result = await scraper.fetch_fii_dii(date(2026, 3, 11))

        assert result.success is False
        assert result.error_reason is not None


# ═══════════════════════════════════════════════════════════════════════
# Task 3: FIIDIIData ORM model + save_fii_dii_result()
# ═══════════════════════════════════════════════════════════════════════


class TestFIIDIIDataModel:
    """Test FIIDIIData ORM model structure."""

    def test_table_name(self):
        from backend.models.fii_dii_data import FIIDIIData
        assert FIIDIIData.__tablename__ == "fii_dii_data"

    def test_columns_exist(self):
        from backend.models.fii_dii_data import FIIDIIData
        columns = {c.name for c in FIIDIIData.__table__.columns}
        expected = {
            "id", "data_date", "fii_buy_cr", "fii_sell_cr", "fii_net_cr",
            "dii_buy_cr", "dii_sell_cr", "dii_net_cr", "data_source", "fetched_at",
        }
        assert expected.issubset(columns)

    def test_data_date_unique(self):
        from backend.models.fii_dii_data import FIIDIIData
        col = FIIDIIData.__table__.columns["data_date"]
        assert col.unique is True

    def test_data_date_not_nullable(self):
        from backend.models.fii_dii_data import FIIDIIData
        col = FIIDIIData.__table__.columns["data_date"]
        assert col.nullable is False


class TestSaveFIIDIIResult:
    """Test save_fii_dii_result() upsert logic."""

    def test_save_executes_upsert_statement(self):
        from decimal import Decimal
        from backend.services.fii_dii_scraper import FIIDIIResult
        from backend.models.fii_dii_data import save_fii_dii_result

        session = MagicMock()
        result = FIIDIIResult(
            data_date=date(2026, 3, 11),
            fii_buy_cr=Decimal("12345.67"),
            fii_sell_cr=Decimal("11234.56"),
            fii_net_cr=Decimal("1111.11"),
            dii_buy_cr=Decimal("9876.54"),
            dii_sell_cr=Decimal("10234.56"),
            dii_net_cr=Decimal("-358.02"),
            success=True,
            error_reason=None,
            data_source="nse_api",
        )

        save_fii_dii_result(session, result)
        session.execute.assert_called_once()

        # Verify it compiles to an INSERT ... ON CONFLICT statement
        stmt = session.execute.call_args[0][0]
        compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        assert "INSERT INTO fii_dii_data" in compiled
        assert "ON CONFLICT" in compiled

    def test_save_does_not_store_failed_result(self):
        from backend.services.fii_dii_scraper import FIIDIIResult
        from backend.models.fii_dii_data import save_fii_dii_result

        session = MagicMock()
        result = FIIDIIResult(
            data_date=date(2026, 3, 11),
            fii_buy_cr=None, fii_sell_cr=None, fii_net_cr=None,
            dii_buy_cr=None, dii_sell_cr=None, dii_net_cr=None,
            success=False,
            error_reason="NSE API timeout",
            data_source="nse_api",
        )

        save_fii_dii_result(session, result)
        session.execute.assert_not_called()


# ═══════════════════════════════════════════════════════════════════════
# Task 5: Alert formatting
# ═══════════════════════════════════════════════════════════════════════


class TestFormatFIIDIIAlert:
    """Test format_fii_dii_alert() function."""

    def test_positive_fii_positive_dii(self):
        from backend.services.fii_dii_scraper import format_fii_dii_alert, FIIDIIResult

        result = FIIDIIResult(
            data_date=date(2026, 3, 11),
            fii_buy_cr=Decimal("12345.67"), fii_sell_cr=Decimal("11234.56"),
            fii_net_cr=Decimal("1111.11"),
            dii_buy_cr=Decimal("9876.54"), dii_sell_cr=Decimal("8234.56"),
            dii_net_cr=Decimal("1642.00"),
            success=True, error_reason=None, data_source="nse_api",
        )
        alert = format_fii_dii_alert(result)
        assert "Institutional Flow" in alert
        assert "+1111.11" in alert
        assert "+1642.00" in alert
        assert "2026-03-11" in alert or "11-Mar-2026" in alert or "2026" in alert

    def test_negative_fii_positive_dii(self):
        from backend.services.fii_dii_scraper import format_fii_dii_alert, FIIDIIResult

        result = FIIDIIResult(
            data_date=date(2026, 3, 11),
            fii_buy_cr=Decimal("5000.00"), fii_sell_cr=Decimal("8000.00"),
            fii_net_cr=Decimal("-3000.00"),
            dii_buy_cr=Decimal("9000.00"), dii_sell_cr=Decimal("7000.00"),
            dii_net_cr=Decimal("2000.00"),
            success=True, error_reason=None, data_source="nse_api",
        )
        alert = format_fii_dii_alert(result)
        assert "-3000.00" in alert
        assert "+2000.00" in alert

    def test_net_calculation_in_alert(self):
        from backend.services.fii_dii_scraper import format_fii_dii_alert, FIIDIIResult

        result = FIIDIIResult(
            data_date=date(2026, 3, 11),
            fii_buy_cr=Decimal("5000.00"), fii_sell_cr=Decimal("8000.00"),
            fii_net_cr=Decimal("-3000.00"),
            dii_buy_cr=Decimal("9000.00"), dii_sell_cr=Decimal("7000.00"),
            dii_net_cr=Decimal("2000.00"),
            success=True, error_reason=None, data_source="nse_api",
        )
        alert = format_fii_dii_alert(result)
        # Net of FII + DII = -3000 + 2000 = -1000
        assert "Net" in alert
        assert "-1000.00" in alert


    def test_alert_raises_on_none_values(self):
        from backend.services.fii_dii_scraper import format_fii_dii_alert, FIIDIIResult

        result = FIIDIIResult(
            data_date=date(2026, 3, 11),
            fii_buy_cr=None, fii_sell_cr=None, fii_net_cr=None,
            dii_buy_cr=None, dii_sell_cr=None, dii_net_cr=None,
            success=False, error_reason="Failed", data_source="nse_api",
        )
        with pytest.raises(ValueError, match="None net values"):
            format_fii_dii_alert(result)


class TestFormatConsecutiveFailureAlert:
    """Test format_consecutive_failure_alert() function."""

    def test_3_days_failure(self):
        from backend.services.fii_dii_scraper import format_consecutive_failure_alert
        alert = format_consecutive_failure_alert(3)
        assert "3" in alert
        assert "consecutive" in alert.lower() or "days" in alert.lower()

    def test_5_days_failure(self):
        from backend.services.fii_dii_scraper import format_consecutive_failure_alert
        alert = format_consecutive_failure_alert(5)
        assert "5" in alert

    def test_singular_not_triggered(self):
        """Alert should only be called for 3+ days, but handle any N."""
        from backend.services.fii_dii_scraper import format_consecutive_failure_alert
        alert = format_consecutive_failure_alert(1)
        assert "1" in alert
