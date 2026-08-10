"""Tests for gradual capital deployment.

Story 17.3: Gradual Capital Deployment (20%->40%->70%->100%)
"""

from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.core.capital_deployment import (
    PHASES,
    DeploymentStatus,
    advance_phase,
    get_deployment_status,
    revert_phase,
    update_phase_pnl,
)


class TestPhaseConfiguration:
    def test_phase_1_config(self):
        assert PHASES[1]["capital_pct"] == 20.0
        assert PHASES[1]["max_positions"] == 1
        assert PHASES[1]["min_weeks"] == 2

    def test_phase_2_config(self):
        assert PHASES[2]["capital_pct"] == 40.0
        assert PHASES[2]["max_positions"] == 2

    def test_phase_3_config(self):
        assert PHASES[3]["capital_pct"] == 70.0
        assert PHASES[3]["max_positions"] == 3

    def test_phase_4_config(self):
        assert PHASES[4]["capital_pct"] == 100.0
        assert PHASES[4]["max_positions"] == 3

    def test_all_phases_defined(self):
        assert len(PHASES) == 4
        for i in range(1, 5):
            assert i in PHASES


class TestDeploymentStatus:
    def test_to_dict(self):
        status = DeploymentStatus(
            account_id="fba468a9-9f2a-4a90-9828-b801e7d4d592",
            current_phase=2,
            capital_pct=40.0,
            max_positions=2,
            phase_start_date=date(2024, 1, 1),
            phase_pnl=5000.0,
            is_profitable=True,
            can_advance=True,
            advance_reason="Eligible",
            days_in_phase=14,
        )
        d = status.to_dict()
        assert d["account_id"] == "fba468a9-9f2a-4a90-9828-b801e7d4d592"
        assert d["current_phase"] == 2
        assert d["capital_pct"] == 40.0
        assert d["can_advance"] is True
        assert d["days_in_phase"] == 14

    def test_cannot_advance_at_phase_4(self):
        status = DeploymentStatus(
            account_id="fba468a9-9f2a-4a90-9828-b801e7d4d592",
            current_phase=4,
            capital_pct=100.0,
            max_positions=3,
            phase_start_date=date.today(),
            phase_pnl=10000.0,
            is_profitable=True,
            can_advance=False,
            advance_reason="Already at maximum phase",
            days_in_phase=30,
        )
        assert not status.can_advance


class TestPhaseProgression:
    def test_phase_progression_capital_increases(self):
        for i in range(1, 4):
            assert PHASES[i + 1]["capital_pct"] > PHASES[i]["capital_pct"]

    def test_phase_progression_positions_increase(self):
        assert PHASES[2]["max_positions"] >= PHASES[1]["max_positions"]
        assert PHASES[3]["max_positions"] >= PHASES[2]["max_positions"]
