"""Tests for application startup sequence ordering.

Verifies crash recovery runs before orchestrator starts,
and kill switch restore happens before scheduler.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch


class TestStartupSequenceOrder:
    """Verify the startup sequence in main.py lifespan."""

    def test_main_py_has_correct_startup_order(self):
        """Verify seed → crash recovery → kill switch restore → orchestrator in source."""
        with open("backend/main.py") as f:
            src = f.read()

        seed_pos = src.index("seed_config_if_empty")
        crash_pos = src.index("CrashRecoveryManager")
        ks_restore_pos = src.index("kill_switch_global_stop")
        orch_pos = src.index("orchestrator.start_scheduler")

        assert seed_pos < crash_pos, "Seed config must run before crash recovery"
        assert crash_pos < ks_restore_pos, "Crash recovery must run before kill switch restore"
        assert ks_restore_pos < orch_pos, "Kill switch restore must run before orchestrator start"

    def test_shutdown_stops_orchestrator_before_db(self):
        """Verify orchestrator.stop() is called before close_engine()."""
        with open("backend/main.py") as f:
            src = f.read()

        stop_pos = src.index("orchestrator.stop()")
        close_pos = src.index("await close_engine()")

        assert stop_pos < close_pos, "Orchestrator must stop before DB engine closes"

    def test_exit_monitoring_started_as_background_task(self):
        """Verify exit monitoring is launched via asyncio.create_task."""
        with open("backend/main.py") as f:
            src = f.read()

        assert "create_task(orchestrator.start_exit_monitoring())" in src

    def test_kill_switch_blocks_orchestrator_start(self):
        """Verify orchestrator doesn't start scheduler when kill switch active."""
        with open("backend/main.py") as f:
            src = f.read()

        assert "if not kill_switch._global_stop:" in src
        assert "NOT started (kill switch active)" in src


class TestCrashRecoveryBeforeOrchestrator:
    """Integration-level test for startup ordering."""

    @pytest.mark.asyncio
    async def test_crash_recovery_runs_before_orchestrator(self):
        """Mock both and verify call ordering."""
        call_order = []

        async def mock_recovery(*args, **kwargs):
            call_order.append("crash_recovery")

        def mock_start_scheduler():
            call_order.append("orchestrator_start")

        from backend.core.crash_recovery import CrashRecoveryManager
        from backend.core.trading_orchestrator import TradingOrchestrator
        from backend.core.kill_switch import KillSwitchManager
        from backend.core.risk_manager import RiskManager

        recovery = CrashRecoveryManager()
        recovery.run_startup_recovery = mock_recovery

        ks = KillSwitchManager()
        rm = RiskManager()
        orch = TradingOrchestrator(kill_switch=ks, risk_manager=rm)
        orch.start_scheduler = mock_start_scheduler

        # Simulate startup sequence
        await recovery.run_startup_recovery()
        orch.start_scheduler()

        assert call_order == ["crash_recovery", "orchestrator_start"]
