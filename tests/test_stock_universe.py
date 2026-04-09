"""Tests for StockUniverseProvider."""

import pytest

from backend.services.stock_universe import NIFTY_50_FALLBACK, StockUniverseProvider


@pytest.mark.asyncio
async def test_returns_fallback_when_no_client():
    """With no FYERS client, get_universe returns the Nifty 50 fallback."""
    provider = StockUniverseProvider()
    symbols = await provider.get_universe()
    assert symbols == list(NIFTY_50_FALLBACK)
    assert len(symbols) == len(NIFTY_50_FALLBACK)


@pytest.mark.asyncio
async def test_returns_custom_universe():
    """When a custom universe is provided, it takes priority over everything."""
    custom = ["NSE:RELIANCE-EQ", "NSE:TCS-EQ"]
    provider = StockUniverseProvider(custom_universe=custom)
    symbols = await provider.get_universe()
    assert symbols == custom


def test_fallback_has_50_symbols():
    """The hardcoded fallback list should contain 50 entries."""
    assert len(NIFTY_50_FALLBACK) == 50


@pytest.mark.asyncio
async def test_set_custom_universe():
    """set_custom_universe overrides future get_universe calls."""
    provider = StockUniverseProvider()
    # First call returns fallback
    symbols = await provider.get_universe()
    assert symbols == list(NIFTY_50_FALLBACK)

    # Set custom universe
    custom = ["NSE:INFY-EQ", "NSE:SBIN-EQ", "NSE:ITC-EQ"]
    provider.set_custom_universe(custom)

    # Now returns custom
    symbols = await provider.get_universe()
    assert symbols == custom
