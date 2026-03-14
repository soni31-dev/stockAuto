"""Tests for paper trading service.

Story 17.1: Paper Trading Mode with Realistic Fills and Slippage
"""

import pytest

from backend.services.paper_trading import (
    SLIPPAGE_ILLIQUID,
    SLIPPAGE_LIQUID,
    calculate_slippage,
    simulate_fill_latency,
)


class TestCalculateSlippage:
    def test_long_entry_increases_price(self):
        fill_price, slippage = calculate_slippage(100.0, "LONG", is_liquid=True)
        assert fill_price >= 100.0
        assert slippage >= 0

    def test_short_entry_decreases_price(self):
        fill_price, slippage = calculate_slippage(100.0, "SHORT", is_liquid=True)
        assert fill_price <= 100.0
        assert slippage >= 0

    def test_liquid_slippage_bounded(self):
        for _ in range(100):
            fill, _ = calculate_slippage(1000.0, "LONG", is_liquid=True)
            assert fill <= 1000.0 * (1 + SLIPPAGE_LIQUID)

    def test_illiquid_slippage_larger(self):
        # Run many times to check statistical behavior
        liquid_slips = []
        illiquid_slips = []
        for _ in range(1000):
            _, ls = calculate_slippage(1000.0, "LONG", is_liquid=True)
            _, ils = calculate_slippage(1000.0, "LONG", is_liquid=False)
            liquid_slips.append(ls)
            illiquid_slips.append(ils)
        # On average, illiquid should have higher slippage
        assert sum(illiquid_slips) / len(illiquid_slips) > sum(liquid_slips) / len(liquid_slips)


class TestSimulateFillLatency:
    def test_within_range(self):
        for _ in range(100):
            latency = simulate_fill_latency()
            assert 500 <= latency <= 2000

    def test_returns_int(self):
        assert isinstance(simulate_fill_latency(), int)


class TestSlippageEdgeCases:
    def test_zero_price(self):
        fill, slippage = calculate_slippage(0.0, "LONG")
        assert fill == 0.0
        assert slippage == 0.0

    def test_very_high_price(self):
        fill, slippage = calculate_slippage(50000.0, "LONG", is_liquid=True)
        assert fill >= 50000.0
        # Max slippage should be 0.05% = 25.0
        assert slippage <= 25.01
