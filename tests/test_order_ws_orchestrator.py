"""
Order WebSocket Orchestrator Tests.
Tests per-account order WebSocket management: orchestrator lifecycle,
health tracking, queue isolation, error isolation, and system status integration.
"""

import asyncio

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from backend.services.order_ws_orchestrator import (
    OrderWebSocketOrchestrator,
    get_order_ws_orchestrator,
)
from backend.services.order_websocket_manager import OrderWebSocketManager


# === Task 1: Orchestrator Core Tests ===


class TestOrchestratorInit:
    """Tests for OrderWebSocketOrchestrator initialization."""

    def test_init_empty_managers(self):
        """Orchestrator initializes with empty managers dict."""
        orch = OrderWebSocketOrchestrator()
        assert orch._managers == {}

    def test_init_no_active_accounts(self):
        """No active accounts on fresh init."""
        orch = OrderWebSocketOrchestrator()
        assert orch.active_account_ids == []


class TestStartAccount:
    """Tests for start_account() — creates per-account OrderWebSocketManager."""

    @pytest.mark.asyncio
    async def test_start_account_creates_manager(self):
        """start_account creates an OrderWebSocketManager for the account."""
        orch = OrderWebSocketOrchestrator()
        with patch.object(OrderWebSocketManager, "start", new_callable=AsyncMock):
            await orch.start_account("acc-1", "token-1", ["NSE:SBIN-EQ"])

        assert "acc-1" in orch._managers
        assert isinstance(orch._managers["acc-1"], OrderWebSocketManager)

    @pytest.mark.asyncio
    async def test_start_account_calls_start(self):
        """start_account calls start() on the new manager."""
        orch = OrderWebSocketOrchestrator()
        with patch.object(OrderWebSocketManager, "start", new_callable=AsyncMock) as mock_start:
            await orch.start_account("acc-1", "token-1", ["NSE:SBIN-EQ"])
            mock_start.assert_called_once()

    @pytest.mark.asyncio
    async def test_start_account_passes_token_and_symbols(self):
        """start_account passes access_token and symbols to OrderWebSocketManager."""
        orch = OrderWebSocketOrchestrator()
        with patch.object(OrderWebSocketManager, "start", new_callable=AsyncMock):
            await orch.start_account("acc-1", "my-token", ["NSE:SBIN-EQ", "NSE:RELIANCE-EQ"])

        manager = orch._managers["acc-1"]
        assert manager._access_token == "my-token"
        assert manager._symbols == ["NSE:SBIN-EQ", "NSE:RELIANCE-EQ"]

    @pytest.mark.asyncio
    async def test_start_account_stops_existing_before_restart(self):
        """start_account stops existing manager before creating new one."""
        orch = OrderWebSocketOrchestrator()
        mock_manager = MagicMock(spec=OrderWebSocketManager)
        mock_manager.stop = AsyncMock()
        orch._managers["acc-1"] = mock_manager

        with patch.object(OrderWebSocketManager, "start", new_callable=AsyncMock):
            await orch.start_account("acc-1", "new-token", ["NSE:SBIN-EQ"])

        mock_manager.stop.assert_called_once()
        assert orch._managers["acc-1"] is not mock_manager

    @pytest.mark.asyncio
    async def test_start_account_listed_in_active_ids(self):
        """Started account appears in active_account_ids."""
        orch = OrderWebSocketOrchestrator()
        with patch.object(OrderWebSocketManager, "start", new_callable=AsyncMock):
            await orch.start_account("acc-1", "token-1", ["NSE:SBIN-EQ"])

        assert "acc-1" in orch.active_account_ids


class TestStopAccount:
    """Tests for stop_account() — stops and removes per-account manager."""

    @pytest.mark.asyncio
    async def test_stop_account_calls_stop(self):
        """stop_account calls stop() on the manager."""
        orch = OrderWebSocketOrchestrator()
        mock_manager = MagicMock(spec=OrderWebSocketManager)
        mock_manager.stop = AsyncMock()
        orch._managers["acc-1"] = mock_manager

        await orch.stop_account("acc-1")
        mock_manager.stop.assert_called_once()

    @pytest.mark.asyncio
    async def test_stop_account_removes_from_managers(self):
        """stop_account removes manager from dict."""
        orch = OrderWebSocketOrchestrator()
        mock_manager = MagicMock(spec=OrderWebSocketManager)
        mock_manager.stop = AsyncMock()
        orch._managers["acc-1"] = mock_manager

        await orch.stop_account("acc-1")
        assert "acc-1" not in orch._managers

    @pytest.mark.asyncio
    async def test_stop_nonexistent_account_is_noop(self):
        """stop_account for nonexistent account does nothing."""
        orch = OrderWebSocketOrchestrator()
        await orch.stop_account("nonexistent")
        assert orch._managers == {}


class TestStopAll:
    """Tests for stop_all() — stops all active managers."""

    @pytest.mark.asyncio
    async def test_stop_all_stops_every_manager(self):
        """stop_all calls stop() on every manager."""
        orch = OrderWebSocketOrchestrator()
        m1 = MagicMock(spec=OrderWebSocketManager)
        m1.stop = AsyncMock()
        m2 = MagicMock(spec=OrderWebSocketManager)
        m2.stop = AsyncMock()
        orch._managers = {"acc-1": m1, "acc-2": m2}

        await orch.stop_all()

        m1.stop.assert_called_once()
        m2.stop.assert_called_once()

    @pytest.mark.asyncio
    async def test_stop_all_clears_managers_dict(self):
        """stop_all clears the managers dict."""
        orch = OrderWebSocketOrchestrator()
        m1 = MagicMock(spec=OrderWebSocketManager)
        m1.stop = AsyncMock()
        orch._managers = {"acc-1": m1}

        await orch.stop_all()
        assert orch._managers == {}

    @pytest.mark.asyncio
    async def test_stop_all_empty_is_noop(self):
        """stop_all with no managers does nothing."""
        orch = OrderWebSocketOrchestrator()
        await orch.stop_all()
        assert orch._managers == {}

    @pytest.mark.asyncio
    async def test_stop_all_continues_on_error(self):
        """stop_all continues stopping other accounts if one raises."""
        orch = OrderWebSocketOrchestrator()
        m1 = MagicMock(spec=OrderWebSocketManager)
        m1.stop = AsyncMock(side_effect=RuntimeError("stop failed"))
        m2 = MagicMock(spec=OrderWebSocketManager)
        m2.stop = AsyncMock()
        orch._managers = {"acc-1": m1, "acc-2": m2}

        await orch.stop_all()

        m2.stop.assert_called_once()
        assert orch._managers == {}


# === Task 2: start_all_authenticated Tests ===


class TestStartAllAuthenticated:
    """Tests for start_all_authenticated() — bulk start from AccountAuthManager."""

    def _make_mock_auth(self, account_ids, token_fn=None):
        """Create mock AccountAuthManager with given accounts."""
        mock_auth = MagicMock()
        mock_auth.authenticated_account_ids = list(account_ids)
        if token_fn is None:
            token_fn = lambda aid: f"token-{aid}"
        mock_auth.get_access_token = MagicMock(side_effect=token_fn)
        return mock_auth

    @pytest.mark.asyncio
    async def test_starts_ws_for_each_authenticated_account(self):
        """start_all_authenticated starts WS for each account with a token."""
        orch = OrderWebSocketOrchestrator()
        mock_auth = self._make_mock_auth(["acc-1", "acc-2"])

        with patch.object(OrderWebSocketManager, "start", new_callable=AsyncMock):
            await orch.start_all_authenticated(mock_auth, ["NSE:SBIN-EQ"])

        assert "acc-1" in orch._managers
        assert "acc-2" in orch._managers
        assert len(orch._managers) == 2

    @pytest.mark.asyncio
    async def test_skips_unauthenticated_accounts(self):
        """start_all_authenticated skips accounts without access tokens."""
        orch = OrderWebSocketOrchestrator()
        mock_auth = self._make_mock_auth(
            ["acc-1", "acc-2"],
            token_fn=lambda aid: "token-1" if aid == "acc-1" else None,
        )

        with patch.object(OrderWebSocketManager, "start", new_callable=AsyncMock):
            await orch.start_all_authenticated(mock_auth, ["NSE:SBIN-EQ"])

        assert "acc-1" in orch._managers
        assert "acc-2" not in orch._managers

    @pytest.mark.asyncio
    async def test_partial_start_some_authenticated(self):
        """start_all_authenticated starts only authenticated accounts."""
        orch = OrderWebSocketOrchestrator()
        mock_auth = self._make_mock_auth(
            ["acc-1", "acc-2", "acc-3"],
            token_fn=lambda aid: "token" if aid in ("acc-1", "acc-3") else None,
        )

        with patch.object(OrderWebSocketManager, "start", new_callable=AsyncMock):
            await orch.start_all_authenticated(mock_auth, ["NSE:SBIN-EQ"])

        assert len(orch._managers) == 2
        assert "acc-1" in orch._managers
        assert "acc-3" in orch._managers
        assert "acc-2" not in orch._managers

    @pytest.mark.asyncio
    async def test_returns_started_account_ids(self):
        """start_all_authenticated returns list of started account IDs."""
        orch = OrderWebSocketOrchestrator()
        mock_auth = self._make_mock_auth(["acc-1"], token_fn=lambda aid: "token")

        with patch.object(OrderWebSocketManager, "start", new_callable=AsyncMock):
            started = await orch.start_all_authenticated(mock_auth, ["NSE:SBIN-EQ"])

        assert "acc-1" in started

    @pytest.mark.asyncio
    async def test_empty_when_no_authenticated_accounts(self):
        """start_all_authenticated returns empty list when no accounts authenticated."""
        orch = OrderWebSocketOrchestrator()
        mock_auth = self._make_mock_auth([])

        started = await orch.start_all_authenticated(mock_auth, ["NSE:SBIN-EQ"])
        assert started == []

    @pytest.mark.asyncio
    async def test_error_in_one_account_doesnt_block_others(self):
        """If start_account fails for one account, others still start."""
        orch = OrderWebSocketOrchestrator()
        mock_auth = self._make_mock_auth(["acc-1", "acc-2"])

        call_count = 0

        async def mock_start(self_mgr):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise ConnectionError("WS connection failed")

        with patch.object(OrderWebSocketManager, "start", mock_start):
            started = await orch.start_all_authenticated(mock_auth, ["NSE:SBIN-EQ"])

        # One should have succeeded despite the other failing
        assert len(started) >= 1


# === Task 3: Per-Account Health Tracking Tests ===


class TestOrchestratorHealth:
    """Tests for per-account health tracking."""

    def test_get_health_delegates_to_manager(self):
        """get_health returns the manager's get_health() result."""
        orch = OrderWebSocketOrchestrator()
        mock_manager = MagicMock(spec=OrderWebSocketManager)
        mock_manager.get_health.return_value = {
            "status": "connected",
            "fallback_active": False,
            "reconnect_attempts": 0,
            "last_message_timestamp": None,
        }
        orch._managers["acc-1"] = mock_manager

        health = orch.get_health("acc-1")
        assert health["status"] == "connected"
        mock_manager.get_health.assert_called_once()

    def test_get_all_health_returns_dict(self):
        """get_all_health returns dict keyed by account_id."""
        orch = OrderWebSocketOrchestrator()
        m1 = MagicMock(spec=OrderWebSocketManager)
        m1.get_health.return_value = {"status": "connected"}
        m2 = MagicMock(spec=OrderWebSocketManager)
        m2.get_health.return_value = {"status": "disconnected"}
        orch._managers = {"acc-1": m1, "acc-2": m2}

        all_health = orch.get_all_health()
        assert all_health["acc-1"]["status"] == "connected"
        assert all_health["acc-2"]["status"] == "disconnected"

    def test_get_health_nonexistent_returns_none(self):
        """get_health for nonexistent account returns None."""
        orch = OrderWebSocketOrchestrator()
        assert orch.get_health("nonexistent") is None

    def test_get_all_health_empty_returns_empty_dict(self):
        """get_all_health with no managers returns empty dict."""
        orch = OrderWebSocketOrchestrator()
        assert orch.get_all_health() == {}


# === Task 4: Per-Account Order Queue Access Tests ===


class TestOrchestratorQueue:
    """Tests for per-account order queue access."""

    def test_get_order_queue_returns_manager_queue(self):
        """get_order_queue returns the manager's order_queue."""
        orch = OrderWebSocketOrchestrator()
        mock_manager = MagicMock(spec=OrderWebSocketManager)
        mock_queue = asyncio.Queue(maxsize=1000)
        mock_manager.order_queue = mock_queue
        orch._managers["acc-1"] = mock_manager

        assert orch.get_order_queue("acc-1") is mock_queue

    def test_get_order_queue_nonexistent_returns_none(self):
        """get_order_queue for nonexistent account returns None."""
        orch = OrderWebSocketOrchestrator()
        assert orch.get_order_queue("nonexistent") is None

    def test_queue_isolation_between_accounts(self):
        """Each account has its own independent queue."""
        orch = OrderWebSocketOrchestrator()
        m1 = MagicMock(spec=OrderWebSocketManager)
        m1.order_queue = asyncio.Queue(maxsize=10)
        m2 = MagicMock(spec=OrderWebSocketManager)
        m2.order_queue = asyncio.Queue(maxsize=10)
        orch._managers = {"acc-1": m1, "acc-2": m2}

        q1 = orch.get_order_queue("acc-1")
        q2 = orch.get_order_queue("acc-2")
        assert q1 is not q2

        # Put item on acc-1 queue — acc-2 queue should remain empty
        q1.put_nowait("order-for-acc1")
        assert not q1.empty()
        assert q2.empty()


# === Task 5: Error Isolation Tests ===


class TestOrchestratorErrorIsolation:
    """Tests for per-account error isolation."""

    @pytest.mark.asyncio
    async def test_stopping_one_doesnt_affect_others(self):
        """Stopping one account's WS does not affect other running accounts."""
        orch = OrderWebSocketOrchestrator()
        m1 = MagicMock(spec=OrderWebSocketManager)
        m1.stop = AsyncMock()
        m2 = MagicMock(spec=OrderWebSocketManager)
        m2.stop = AsyncMock()
        orch._managers = {"acc-1": m1, "acc-2": m2}

        await orch.stop_account("acc-1")

        assert "acc-1" not in orch._managers
        assert "acc-2" in orch._managers
        m2.stop.assert_not_called()

    @pytest.mark.asyncio
    async def test_independent_reconnection_cycles(self):
        """Each account's reconnection is independent of others."""
        orch = OrderWebSocketOrchestrator()
        m1 = MagicMock(spec=OrderWebSocketManager)
        m1.reconnect_attempts = 5
        m1.get_health.return_value = {"status": "reconnecting", "reconnect_attempts": 5}
        m2 = MagicMock(spec=OrderWebSocketManager)
        m2.reconnect_attempts = 0
        m2.get_health.return_value = {"status": "connected", "reconnect_attempts": 0}
        orch._managers = {"acc-1": m1, "acc-2": m2}

        h1 = orch.get_health("acc-1")
        h2 = orch.get_health("acc-2")
        assert h1["status"] == "reconnecting"
        assert h2["status"] == "connected"

    @pytest.mark.asyncio
    async def test_start_new_while_others_running(self):
        """Starting a new account while others are running works correctly."""
        orch = OrderWebSocketOrchestrator()
        m1 = MagicMock(spec=OrderWebSocketManager)
        orch._managers = {"acc-1": m1}

        with patch.object(OrderWebSocketManager, "start", new_callable=AsyncMock):
            await orch.start_account("acc-2", "token-2", ["NSE:SBIN-EQ"])

        assert "acc-1" in orch._managers
        assert "acc-2" in orch._managers
        assert len(orch._managers) == 2


# === Task 6: System Status API Integration Tests ===


class TestSystemStatusIntegration:
    """Tests for system status API including per-account order WS status."""

    def setup_method(self):
        from backend.main import app
        from starlette.testclient import TestClient
        from backend.api.auth import create_access_token

        self.client = TestClient(app)
        self.token = create_access_token({"sub": "admin"})
        self.auth_headers = {"Authorization": f"Bearer {self.token}"}

    def _get_status(self, health_data):
        """Helper: GET /system/status with mocked orchestrator health."""
        with patch(
            "backend.api.routes.system.get_order_ws_orchestrator"
        ) as mock_get_orch:
            mock_orch = MagicMock()
            mock_orch.get_all_health.return_value = health_data
            mock_get_orch.return_value = mock_orch
            return self.client.get(
                "/api/v1/system/status", headers=self.auth_headers
            )

    def test_system_status_includes_order_websockets(self):
        """GET /api/v1/system/status includes order_websockets section."""
        response = self._get_status({
            "acc-1": {"status": "connected", "fallback_active": False},
        })
        assert response.status_code == 200
        data = response.json()
        assert "order_websockets" in data
        assert "acc-1" in data["order_websockets"]

    def test_system_status_mixed_account_states(self):
        """Status shows correct state for mix of connected/disconnected accounts."""
        response = self._get_status({
            "acc-1": {"status": "connected", "fallback_active": False},
            "acc-2": {"status": "disconnected", "fallback_active": True},
            "acc-3": {"status": "reconnecting", "fallback_active": False},
        })
        data = response.json()
        assert data["order_websockets"]["acc-1"]["status"] == "connected"
        assert data["order_websockets"]["acc-2"]["status"] == "disconnected"
        assert data["order_websockets"]["acc-3"]["status"] == "reconnecting"

    def test_system_status_no_order_websockets_shows_empty(self):
        """Status shows empty order_websockets when no accounts connected."""
        response = self._get_status({})
        data = response.json()
        assert data["order_websockets"] == {}


# === Task 7: Singleton Tests ===


class TestSingleton:
    """Tests for singleton pattern."""

    def test_singleton_returns_same_instance(self):
        """get_order_ws_orchestrator returns same instance."""
        import backend.services.order_ws_orchestrator as mod
        mod._order_ws_orchestrator = None  # Reset

        inst1 = get_order_ws_orchestrator()
        inst2 = get_order_ws_orchestrator()
        assert inst1 is inst2

        mod._order_ws_orchestrator = None  # Cleanup

    def test_singleton_creates_orchestrator(self):
        """get_order_ws_orchestrator creates OrderWebSocketOrchestrator."""
        import backend.services.order_ws_orchestrator as mod
        mod._order_ws_orchestrator = None  # Reset

        inst = get_order_ws_orchestrator()
        assert isinstance(inst, OrderWebSocketOrchestrator)

        mod._order_ws_orchestrator = None  # Cleanup
