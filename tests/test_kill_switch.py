"""Tests for Emergency Kill Switch (Story 4.8).

Covers:
- KillSwitchResult frozen dataclass
- KillSwitchManager state management
- Singleton accessor
- API endpoints
- Audit logging
- Notification alerts
"""

import threading
from dataclasses import FrozenInstanceError
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from backend.core.kill_switch import (
    KillSwitchManager,
    KillSwitchResult,
    audit_kill_switch_event,
    get_kill_switch_manager,
    notify_kill_switch_event,
)
from backend.main import app


# ---------------------------------------------------------------------------
# Task 1 Tests: KillSwitchResult frozen dataclass
# ---------------------------------------------------------------------------

class TestKillSwitchResult:
    """Test KillSwitchResult frozen dataclass."""

    def test_defaults(self):
        """All fields should have sensible defaults."""
        result = KillSwitchResult()
        assert result.account_id == ""
        assert result.action == ""
        assert result.scope == ""
        assert result.success is True
        assert result.message == ""
        assert result.stopped_accounts == ()

    def test_frozen(self):
        """KillSwitchResult should be immutable."""
        result = KillSwitchResult()
        with pytest.raises(FrozenInstanceError):
            result.account_id = "test"

    def test_custom_values(self):
        """Should accept custom values for all fields."""
        result = KillSwitchResult(
            account_id="acc-1",
            action="stop",
            scope="account",
            success=True,
            message="Account stopped",
            stopped_accounts=("acc-1",),
        )
        assert result.account_id == "acc-1"
        assert result.action == "stop"
        assert result.scope == "account"
        assert result.success is True
        assert result.message == "Account stopped"
        assert result.stopped_accounts == ("acc-1",)


# ---------------------------------------------------------------------------
# Task 1 Tests: KillSwitchManager state management
# ---------------------------------------------------------------------------

class TestKillSwitchManager:
    """Test KillSwitchManager in-memory state manager."""

    def setup_method(self):
        self.mgr = KillSwitchManager()

    def test_initial_state(self):
        """Manager should start with no stopped accounts and no global stop."""
        status = self.mgr.get_status()
        assert status["global_stop"] is False
        assert status["stopped_accounts"] == []

    def test_stop_account(self):
        """stop_account should add account to stopped set."""
        result = self.mgr.stop_account("acc-1")
        assert result.account_id == "acc-1"
        assert result.action == "stop"
        assert result.scope == "account"
        assert result.success is True
        assert "acc-1" in result.stopped_accounts
        assert self.mgr.is_account_stopped("acc-1") is True

    def test_stop_account_idempotent(self):
        """Stopping an already-stopped account should succeed silently."""
        self.mgr.stop_account("acc-1")
        result = self.mgr.stop_account("acc-1")
        assert result.success is True
        assert result.stopped_accounts.count("acc-1") == 1

    def test_stop_all(self):
        """stop_all should set global stop flag."""
        result = self.mgr.stop_all()
        assert result.action == "stop"
        assert result.scope == "global"
        assert result.success is True
        status = self.mgr.get_status()
        assert status["global_stop"] is True

    def test_resume_account(self):
        """resume_account should remove account from stopped set."""
        self.mgr.stop_account("acc-1")
        result = self.mgr.resume_account("acc-1")
        assert result.account_id == "acc-1"
        assert result.action == "resume"
        assert result.scope == "account"
        assert result.success is True
        assert self.mgr.is_account_stopped("acc-1") is False

    def test_resume_account_idempotent(self):
        """Resuming an already-active account should succeed silently."""
        result = self.mgr.resume_account("acc-1")
        assert result.success is True

    def test_resume_all(self):
        """resume_all should clear global stop and all stopped accounts."""
        self.mgr.stop_account("acc-1")
        self.mgr.stop_account("acc-2")
        self.mgr.stop_all()
        result = self.mgr.resume_all()
        assert result.action == "resume"
        assert result.scope == "global"
        assert result.success is True
        status = self.mgr.get_status()
        assert status["global_stop"] is False
        assert status["stopped_accounts"] == []  # get_status returns list (API-facing)

    def test_is_account_stopped_individual(self):
        """is_account_stopped should return True for individually stopped accounts."""
        self.mgr.stop_account("acc-1")
        assert self.mgr.is_account_stopped("acc-1") is True
        assert self.mgr.is_account_stopped("acc-2") is False

    def test_is_account_stopped_global(self):
        """is_account_stopped should return True for any account when global stop is active."""
        self.mgr.stop_all()
        assert self.mgr.is_account_stopped("acc-1") is True
        assert self.mgr.is_account_stopped("any-account") is True

    def test_get_status(self):
        """get_status should return current state."""
        self.mgr.stop_account("acc-1")
        self.mgr.stop_account("acc-2")
        status = self.mgr.get_status()
        assert status["global_stop"] is False
        assert sorted(status["stopped_accounts"]) == ["acc-1", "acc-2"]

    def test_get_status_with_global_stop(self):
        """get_status should reflect global stop flag."""
        self.mgr.stop_all()
        status = self.mgr.get_status()
        assert status["global_stop"] is True

    def test_multiple_accounts(self):
        """Multiple accounts can be stopped and resumed independently."""
        self.mgr.stop_account("acc-1")
        self.mgr.stop_account("acc-2")
        self.mgr.stop_account("acc-3")
        self.mgr.resume_account("acc-2")
        assert self.mgr.is_account_stopped("acc-1") is True
        assert self.mgr.is_account_stopped("acc-2") is False
        assert self.mgr.is_account_stopped("acc-3") is True

    def test_thread_safety(self):
        """Concurrent operations should not corrupt state."""
        errors = []

        def stop_accounts():
            try:
                for i in range(100):
                    self.mgr.stop_account(f"thread-acc-{i}")
            except Exception as e:
                errors.append(e)

        def resume_accounts():
            try:
                for i in range(100):
                    self.mgr.resume_account(f"thread-acc-{i}")
            except Exception as e:
                errors.append(e)

        t1 = threading.Thread(target=stop_accounts)
        t2 = threading.Thread(target=resume_accounts)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        assert errors == []
        # State should be consistent (no crash, status returns valid data)
        status = self.mgr.get_status()
        assert isinstance(status["global_stop"], bool)
        assert isinstance(status["stopped_accounts"], list)


# ---------------------------------------------------------------------------
# Task 1 Tests: Singleton accessor
# ---------------------------------------------------------------------------

class TestKillSwitchManagerSingleton:
    """Test get_kill_switch_manager returns same instance."""

    def test_singleton_returns_same_instance(self):
        """get_kill_switch_manager should return the same instance."""
        # Reset module-level instance for clean test
        import backend.core.kill_switch as ks_module
        ks_module._kill_switch_instance = None

        mgr1 = get_kill_switch_manager()
        mgr2 = get_kill_switch_manager()
        assert mgr1 is mgr2

    def test_singleton_is_kill_switch_manager(self):
        """Singleton should be a KillSwitchManager instance."""
        import backend.core.kill_switch as ks_module
        ks_module._kill_switch_instance = None

        mgr = get_kill_switch_manager()
        assert isinstance(mgr, KillSwitchManager)


# ---------------------------------------------------------------------------
# Task 3 Tests: Audit logging
# ---------------------------------------------------------------------------

class TestAuditKillSwitchEvent:
    """Test audit_kill_switch_event logging."""

    @pytest.mark.asyncio
    async def test_kill_switch_activated_logged(self):
        """KILL_SWITCH_ACTIVATED event should be logged via audit_trade_decision."""
        result = KillSwitchResult(
            account_id="acc-1",
            action="stop",
            scope="account",
            success=True,
            message="Account stopped",
            stopped_accounts=("acc-1",),
        )
        with patch("backend.utils.audit.audit_trade_decision", new_callable=AsyncMock) as mock_audit:
            await audit_kill_switch_event(result)
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args[1]
            assert call_kwargs["event_type"] == "KILL_SWITCH_ACTIVATED"
            assert call_kwargs["account_id"] == "acc-1"

    @pytest.mark.asyncio
    async def test_kill_switch_resumed_logged(self):
        """KILL_SWITCH_RESUMED event should be logged via audit_trade_decision."""
        result = KillSwitchResult(
            account_id="acc-1",
            action="resume",
            scope="account",
            success=True,
            message="Account resumed",
            stopped_accounts=(),
        )
        with patch("backend.utils.audit.audit_trade_decision", new_callable=AsyncMock) as mock_audit:
            await audit_kill_switch_event(result)
            mock_audit.assert_called_once()
            call_kwargs = mock_audit.call_args[1]
            assert call_kwargs["event_type"] == "KILL_SWITCH_RESUMED"

    @pytest.mark.asyncio
    async def test_global_stop_logged_with_all(self):
        """A global stop is logged with scope ALL and no one account (REVIEW_10:
        "ALL" in the UUID account_id column made the audit write fail)."""
        result = KillSwitchResult(
            account_id="ALL",
            action="stop",
            scope="global",
            success=True,
            message="All accounts stopped",
            stopped_accounts=(),
        )
        with patch("backend.utils.audit.audit_trade_decision", new_callable=AsyncMock) as mock_audit:
            await audit_kill_switch_event(result)
            call_kwargs = mock_audit.call_args[1]
            assert call_kwargs["account_id"] is None and call_kwargs["scope"] == "ALL"

    @pytest.mark.asyncio
    async def test_no_crash_on_audit_failure(self):
        """Audit failure should not crash the system."""
        result = KillSwitchResult(action="stop", scope="account")
        with patch("backend.utils.audit.audit_trade_decision", new_callable=AsyncMock, side_effect=Exception("DB down")):
            # Should not raise
            await audit_kill_switch_event(result)


# ---------------------------------------------------------------------------
# Task 4 Tests: Notification alerts
# ---------------------------------------------------------------------------

class TestNotifyKillSwitchEvent:
    """Test notify_kill_switch_event notification alerts."""

    @pytest.mark.asyncio
    async def test_alert_sent_on_activation(self):
        """Notification should be sent when kill switch is activated."""
        result = KillSwitchResult(
            account_id="acc-1",
            action="stop",
            scope="account",
            success=True,
            message="Account stopped",
            stopped_accounts=("acc-1",),
        )
        mock_nm = AsyncMock()
        with patch("backend.core.kill_switch._get_notification_manager", return_value=mock_nm):
            await notify_kill_switch_event(result)
            mock_nm.send_alert.assert_called_once()
            call_msg = mock_nm.send_alert.call_args[0][0]
            assert "KILL SWITCH ACTIVATED" in call_msg
            assert "acc-1" in call_msg

    @pytest.mark.asyncio
    async def test_alert_sent_on_resume(self):
        """Notification should be sent when trading is resumed."""
        result = KillSwitchResult(
            account_id="acc-1",
            action="resume",
            scope="account",
            success=True,
            message="Account resumed",
            stopped_accounts=(),
        )
        mock_nm = AsyncMock()
        with patch("backend.core.kill_switch._get_notification_manager", return_value=mock_nm):
            await notify_kill_switch_event(result)
            mock_nm.send_alert.assert_called_once()
            call_msg = mock_nm.send_alert.call_args[0][0]
            assert "RESUMED" in call_msg

    @pytest.mark.asyncio
    async def test_no_crash_on_notification_failure(self):
        """Notification failure should not crash the system."""
        result = KillSwitchResult(action="stop", scope="account")
        with patch("backend.core.kill_switch._get_notification_manager", side_effect=Exception("No config")):
            # Should not raise
            await notify_kill_switch_event(result)

    @pytest.mark.asyncio
    async def test_global_alert_mentions_all(self):
        """Global kill switch alert should mention ALL accounts."""
        result = KillSwitchResult(
            account_id="ALL",
            action="stop",
            scope="global",
            success=True,
            message="All accounts stopped",
            stopped_accounts=(),
        )
        mock_nm = AsyncMock()
        with patch("backend.core.kill_switch._get_notification_manager", return_value=mock_nm):
            await notify_kill_switch_event(result)
            call_msg = mock_nm.send_alert.call_args[0][0]
            assert "ALL" in call_msg


# ---------------------------------------------------------------------------
# Task 2 Tests: Kill switch API endpoints
# ---------------------------------------------------------------------------

@pytest.fixture
def api_client():
    """Async test client with mocked database and auth dependencies."""
    from backend.api.dependencies import get_current_user, get_db

    mock_db = AsyncMock()
    mock_db.execute = AsyncMock(return_value=MagicMock())

    async def override_get_db():
        yield mock_db

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: "admin"

    # Reset kill switch state for each test
    import backend.core.kill_switch as ks_module
    ks_module._kill_switch_instance = None

    yield mock_db
    app.dependency_overrides.clear()


class TestKillSwitchEndpoints:
    """Test kill switch API endpoints."""

    @pytest.mark.asyncio
    async def test_per_account_kill(self, api_client):
        """POST /api/v1/accounts/{id}/trading/kill should stop the account."""
        # Mock account lookup to return a valid account
        mock_account = MagicMock()
        mock_account.id = "test-acc-id"
        mock_account.account_name = "Test Account"
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_account
        api_client.execute = AsyncMock(return_value=mock_result)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post("/api/v1/accounts/test-acc-id/trading/kill")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["action"] == "stop"
        assert data["scope"] == "account"

    @pytest.mark.asyncio
    async def test_per_account_kill_not_found(self, api_client):
        """Per-account kill should return 404 for non-existent account."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        api_client.execute = AsyncMock(return_value=mock_result)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post("/api/v1/accounts/nonexistent/trading/kill")

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_per_account_resume(self, api_client):
        """POST /api/v1/accounts/{id}/trading/resume should resume the account."""
        mock_account = MagicMock()
        mock_account.id = "test-acc-id"
        mock_account.account_name = "Test Account"
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_account
        api_client.execute = AsyncMock(return_value=mock_result)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post("/api/v1/accounts/test-acc-id/trading/resume")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["action"] == "resume"

    @pytest.mark.asyncio
    async def test_global_killall(self, api_client):
        """POST /api/v1/trading/killall should activate global kill switch."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post("/api/v1/trading/killall")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["action"] == "stop"
        assert data["scope"] == "global"

    @pytest.mark.asyncio
    async def test_global_resumeall(self, api_client):
        """POST /api/v1/trading/resumeall should clear all kill switches."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post("/api/v1/trading/resumeall")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["action"] == "resume"
        assert data["scope"] == "global"

    @pytest.mark.asyncio
    async def test_status_includes_kill_switch(self, api_client):
        """GET /api/v1/system/status should include kill_switch_status."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.get("/api/v1/system/status")

        assert response.status_code == 200
        data = response.json()
        assert "kill_switch_status" in data
        assert "global_stop" in data["kill_switch_status"]
        assert "stopped_accounts" in data["kill_switch_status"]

    @pytest.mark.asyncio
    async def test_old_kill_switch_stub_replaced(self, api_client):
        """POST /api/v1/system/kill-switch should now return 200 (not 501)."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post("/api/v1/system/kill-switch")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["scope"] == "global"

    @pytest.mark.asyncio
    async def test_killall_calls_audit_and_notify(self, api_client):
        """POST /api/v1/trading/killall should call audit and notify."""
        with patch("backend.api.routes.system.audit_kill_switch_event", new_callable=AsyncMock) as mock_audit, \
             patch("backend.api.routes.system.notify_kill_switch_event", new_callable=AsyncMock) as mock_notify:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as ac:
                await ac.post("/api/v1/trading/killall")
            mock_audit.assert_called_once()
            mock_notify.assert_called_once()

    @pytest.mark.asyncio
    async def test_per_account_kill_calls_audit_and_notify(self, api_client):
        """POST /accounts/{id}/trading/kill should call audit and notify."""
        mock_account = MagicMock()
        mock_account.id = "test-acc-id"
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_account
        api_client.execute = AsyncMock(return_value=mock_result)

        with patch("backend.api.routes.accounts.audit_kill_switch_event", new_callable=AsyncMock) as mock_audit, \
             patch("backend.api.routes.accounts.notify_kill_switch_event", new_callable=AsyncMock) as mock_notify:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as ac:
                await ac.post("/api/v1/accounts/test-acc-id/trading/kill")
            mock_audit.assert_called_once()
            mock_notify.assert_called_once()

    @pytest.mark.asyncio
    async def test_endpoints_require_auth(self):
        """Endpoints without auth should return 401/403."""
        # Clear dependency overrides to test without auth
        app.dependency_overrides.clear()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            response = await ac.post("/api/v1/trading/killall")

        # Should not be 200 (could be 401 or 403 depending on auth implementation)
        assert response.status_code != 200
