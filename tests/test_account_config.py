"""
Tests for Story 3A.5: Per-Account Configuration System.

Covers:
- AccountConfig ORM model (Task 1)
- ConfigResolver service (Task 2)
- Per-account config API endpoints (Task 3)
- Per-account parameter seed definitions (Task 4)
- Backward compatibility (Task 5)
"""

import os
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.models.account_config import AccountConfig
from backend.models.base import Base


# ============================================================================
# Task 1: AccountConfig ORM Model Tests
# ============================================================================


class TestAccountConfigModel:
    """Tests for AccountConfig SQLAlchemy ORM model."""

    def test_account_config_has_correct_columns(self):
        """1.1: AccountConfig model has id, account_id, parameter_name, parameter_value, data_type columns."""
        table = AccountConfig.__table__
        column_names = {col.name for col in table.columns}
        required = {"id", "account_id", "parameter_name", "parameter_value", "data_type"}
        assert required.issubset(column_names), (
            f"Missing columns: {required - column_names}"
        )

    def test_account_config_has_timestamps(self):
        """AccountConfig model has created_at and updated_at columns."""
        table = AccountConfig.__table__
        column_names = {col.name for col in table.columns}
        assert "created_at" in column_names
        assert "updated_at" in column_names

    def test_account_config_tablename(self):
        """AccountConfig uses 'account_config' as table name."""
        assert AccountConfig.__tablename__ == "account_config"

    def test_account_config_extends_base(self):
        """AccountConfig extends SQLAlchemy Base."""
        assert issubclass(AccountConfig, Base)

    def test_account_config_creation_with_all_fields(self):
        """AccountConfig instance can be created with all fields."""
        config = AccountConfig(
            account_id="test-uuid-1234",
            parameter_name="risk_per_trade_pct",
            parameter_value="1.5",
            data_type="float",
        )
        assert config.account_id == "test-uuid-1234"
        assert config.parameter_name == "risk_per_trade_pct"
        assert config.parameter_value == "1.5"
        assert config.data_type == "float"

    def test_account_config_id_is_primary_key(self):
        """AccountConfig id column is the primary key."""
        table = AccountConfig.__table__
        pk_columns = [col.name for col in table.primary_key.columns]
        assert "id" in pk_columns


class TestAccountConfigForeignKey:
    """1.2: Tests for AccountConfig FK to accounts.id with ON DELETE CASCADE."""

    def test_account_config_has_fk_to_accounts(self):
        """account_id column has a ForeignKey referencing accounts.id."""
        table = AccountConfig.__table__
        account_id_col = table.columns["account_id"]
        fk_targets = [fk.target_fullname for fk in account_id_col.foreign_keys]
        assert "accounts.id" in fk_targets

    def test_account_config_fk_has_cascade_delete(self):
        """FK on account_id uses ON DELETE CASCADE."""
        table = AccountConfig.__table__
        account_id_col = table.columns["account_id"]
        for fk in account_id_col.foreign_keys:
            if fk.target_fullname == "accounts.id":
                assert fk.ondelete == "CASCADE", (
                    f"Expected ON DELETE CASCADE, got {fk.ondelete}"
                )

    def test_account_config_account_id_not_nullable(self):
        """account_id column is NOT NULL."""
        table = AccountConfig.__table__
        account_id_col = table.columns["account_id"]
        assert not account_id_col.nullable


class TestAccountConfigUniqueConstraint:
    """1.3: Tests for UNIQUE constraint on (account_id, parameter_name)."""

    def test_account_config_has_unique_constraint(self):
        """AccountConfig has UNIQUE constraint on (account_id, parameter_name)."""
        table = AccountConfig.__table__
        unique_constraints = [
            c for c in table.constraints
            if hasattr(c, "columns") and len(c.columns) > 1
        ]
        found = False
        for constraint in unique_constraints:
            col_names = {col.name for col in constraint.columns}
            if col_names == {"account_id", "parameter_name"}:
                found = True
                break
        assert found, "UNIQUE(account_id, parameter_name) constraint not found"


class TestAccountConfigIndex:
    """1.4: Tests for index on account_id."""

    def test_account_config_has_account_id_index(self):
        """AccountConfig has an index on account_id column."""
        table = AccountConfig.__table__
        indexed_columns = set()
        for index in table.indexes:
            for col in index.columns:
                indexed_columns.add(col.name)
        assert "account_id" in indexed_columns, "account_id should be indexed"


# ============================================================================
# Task 2: ConfigResolver Service Tests
# ============================================================================


class TestConfigResolverPerAccountParameters:
    """Tests for ConfigResolver.get_per_account_parameters()."""

    def test_get_per_account_parameters_returns_expected_list(self):
        """2.4: get_per_account_parameters() returns the per-account parameter names."""
        from backend.services.config_resolver import ConfigResolver

        resolver = ConfigResolver()
        params = resolver.get_per_account_parameters()
        expected = [
            "capital_amount",
            "risk_per_trade_pct",
            "daily_loss_limit_pct",
            "max_symbol_allocation_pct",
            "max_open_positions",
            "sl_atr_multiplier_5m",
            "sl_atr_multiplier_15m",
            "sl_atr_multiplier_1h",
            "trailing_sl_activation_r",
            "trailing_sl_lock_pct",
            "trailing_sl_modification_threshold_pct",
            "new_trade_cutoff_time",
            "auto_squareoff_time",
            "auto_squareoff_warning_minutes",
        ]
        assert set(params) == set(expected)

    def test_shared_parameters_not_in_per_account(self):
        """2.5: Shared parameters (pattern detection, indicators) are never returned as per-account."""
        from backend.services.config_resolver import ConfigResolver

        resolver = ConfigResolver()
        params = resolver.get_per_account_parameters()
        shared_params = [
            "ema_fast_period", "ema_slow_period", "rsi_period",
            "macd_fast", "macd_slow", "macd_signal",
            "confidence_threshold", "environment",
        ]
        for shared in shared_params:
            assert shared not in params, f"Shared param '{shared}' should not be per-account"


@pytest.mark.asyncio
class TestConfigResolverEffectiveConfig:
    """Tests for ConfigResolver.get_effective_config()."""

    async def test_effective_config_returns_override_when_exists(self):
        """2.1: get_effective_config returns account_config value when override exists."""
        from backend.services.config_resolver import ConfigResolver

        resolver = ConfigResolver()
        db = AsyncMock()

        # Mock: account_config has an override for risk_per_trade_pct
        override_row = MagicMock()
        override_row.parameter_value = "1.5"
        override_row.data_type = "float"

        # First query: account_config override
        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = override_row
        db.execute.return_value = result_mock

        value = await resolver.get_effective_config("acct-uuid", "risk_per_trade_pct", db)
        assert value == "1.5"

    async def test_effective_config_falls_back_to_system_config(self):
        """2.2: get_effective_config falls back to system_config when no override."""
        from backend.services.config_resolver import ConfigResolver

        resolver = ConfigResolver()
        db = AsyncMock()

        # First query: no account_config override
        no_override = MagicMock()
        no_override.scalar_one_or_none.return_value = None

        # Second query: system_config default (text query returns scalar directly)
        system_result = MagicMock()
        system_result.scalar_one_or_none.return_value = "1.0"

        db.execute.side_effect = [no_override, system_result]

        value = await resolver.get_effective_config("acct-uuid", "risk_per_trade_pct", db)
        assert value == "1.0"

    async def test_get_all_effective_config_returns_merged_dict(self):
        """2.3: get_all_effective_config returns merged dict with overrides + defaults."""
        from backend.services.config_resolver import ConfigResolver

        resolver = ConfigResolver()
        db = AsyncMock()

        # Mock account_config overrides (only risk_per_trade_pct overridden)
        override_row = MagicMock()
        override_row.parameter_name = "risk_per_trade_pct"
        override_row.parameter_value = "1.5"
        override_row.data_type = "float"

        overrides_result = MagicMock()
        overrides_result.all.return_value = [override_row]

        # Mock system_config defaults for all per-account params
        sys_rows = []
        for name, val, dtype in [
            ("capital_amount", "0", "float"),
            ("risk_per_trade_pct", "1.0", "float"),
            ("daily_loss_limit_pct", "3.0", "float"),
            ("max_symbol_allocation_pct", "20.0", "float"),
            ("max_open_positions", "3", "int"),
        ]:
            row = MagicMock()
            row.parameter_name = name
            row.parameter_value = val
            row.data_type = dtype
            row.default_value = val
            row.min_value = None
            row.max_value = None
            sys_rows.append(row)

        system_result = MagicMock()
        system_result.all.return_value = sys_rows

        db.execute.side_effect = [overrides_result, system_result]

        result = await resolver.get_all_effective_config("acct-uuid", db)

        # risk_per_trade_pct should be overridden to "1.5"
        rpt = next(p for p in result if p["parameter_name"] == "risk_per_trade_pct")
        assert rpt["effective_value"] == "1.5"
        assert rpt["source"] == "account_override"

        # capital_amount should use system default
        cap = next(p for p in result if p["parameter_name"] == "capital_amount")
        assert cap["effective_value"] == "0"
        assert cap["source"] == "system_default"

        # All 5 parameters should be present
        assert len(result) == 5


# ============================================================================
# Task 3: Per-Account Config API Endpoint Tests
# ============================================================================


class TestAccountConfigAPIAuth:
    """Tests for account config API authentication requirements."""

    def test_get_account_config_requires_auth(self):
        """GET /api/v1/accounts/{id}/config without token returns 403."""
        from fastapi.testclient import TestClient
        from backend.main import app

        client = TestClient(app)
        response = client.get("/api/v1/accounts/some-uuid/config")
        assert response.status_code in (401, 403)

    def test_patch_account_config_requires_auth(self):
        """PATCH /api/v1/accounts/{id}/config without token returns 403."""
        from fastapi.testclient import TestClient
        from backend.main import app

        client = TestClient(app)
        response = client.patch(
            "/api/v1/accounts/some-uuid/config",
            json={"parameter_name": "risk_per_trade_pct", "parameter_value": "1.5"},
        )
        assert response.status_code in (401, 403)


class TestAccountConfigGetEndpoint:
    """3.1, 3.2: Tests for GET /api/v1/accounts/{id}/config endpoint."""

    def _get_auth_header(self):
        from backend.api.auth import create_access_token
        token = create_access_token({"sub": "admin"})
        return {"Authorization": f"Bearer {token}"}

    def test_get_config_returns_effective_config(self):
        """3.1: GET /api/v1/accounts/{id}/config returns effective config."""
        from fastapi.testclient import TestClient
        from backend.main import app

        mock_db = AsyncMock()

        # Mock account existence check
        account_mock = MagicMock()
        account_mock.id = "test-acct-uuid"
        account_result = MagicMock()
        account_result.scalar_one_or_none.return_value = account_mock

        # Mock account_config overrides (risk_per_trade_pct overridden)
        override_row = MagicMock()
        override_row.parameter_name = "risk_per_trade_pct"
        override_row.parameter_value = "1.5"
        override_row.data_type = "float"
        overrides_result = MagicMock()
        overrides_result.all.return_value = [override_row]

        # Mock system_config defaults
        sys_rows = []
        for name, val, dtype, default, mn, mx in [
            ("capital_amount", "0", "float", "0", 0, 10000000),
            ("risk_per_trade_pct", "1.0", "float", "1.0", 0.5, 2.0),
            ("daily_loss_limit_pct", "3.0", "float", "3.0", 1.0, 10.0),
            ("max_symbol_allocation_pct", "20.0", "float", "20.0", 5.0, 50.0),
            ("max_open_positions", "3", "int", "3", 1, 10),
        ]:
            row = MagicMock()
            row.parameter_name = name
            row.parameter_value = val
            row.data_type = dtype
            row.default_value = default
            row.min_value = mn
            row.max_value = mx
            sys_rows.append(row)
        system_result = MagicMock()
        system_result.all.return_value = sys_rows

        mock_db.execute.side_effect = [account_result, overrides_result, system_result]
        mock_db.close = AsyncMock()

        async def override_get_db():
            yield mock_db

        from backend.api.dependencies import get_db as actual_get_db
        app.dependency_overrides[actual_get_db] = override_get_db

        try:
            client = TestClient(app)
            response = client.get(
                "/api/v1/accounts/test-acct-uuid/config",
                headers=self._get_auth_header(),
            )
            assert response.status_code == 200
            data = response.json()
            assert data["account_id"] == "test-acct-uuid"
            assert "parameters" in data
            assert len(data["parameters"]) == 5

            # Check override is reflected
            rpt = next(p for p in data["parameters"] if p["parameter_name"] == "risk_per_trade_pct")
            assert rpt["effective_value"] == "1.5"
            assert rpt["source"] == "account_override"
        finally:
            app.dependency_overrides.clear()

    def test_get_config_returns_404_for_nonexistent_account(self):
        """3.2: GET /api/v1/accounts/{id}/config returns 404 for non-existent account."""
        from fastapi.testclient import TestClient
        from backend.main import app
        from backend.api.dependencies import get_db as actual_get_db

        mock_db = AsyncMock()
        account_result = MagicMock()
        account_result.scalar_one_or_none.return_value = None
        mock_db.execute.return_value = account_result
        mock_db.close = AsyncMock()

        async def override_get_db():
            yield mock_db

        app.dependency_overrides[actual_get_db] = override_get_db

        try:
            client = TestClient(app)
            response = client.get(
                "/api/v1/accounts/nonexistent-uuid/config",
                headers=self._get_auth_header(),
            )
            assert response.status_code == 404
        finally:
            app.dependency_overrides.clear()


class TestAccountConfigPatchEndpoint:
    """3.3-3.5: Tests for PATCH /api/v1/accounts/{id}/config endpoint."""

    def _get_auth_header(self):
        from backend.api.auth import create_access_token
        token = create_access_token({"sub": "admin"})
        return {"Authorization": f"Bearer {token}"}

    def test_patch_config_creates_override(self):
        """3.3: PATCH /api/v1/accounts/{id}/config creates/updates override."""
        from fastapi.testclient import TestClient
        from backend.main import app
        from backend.api.dependencies import get_db as actual_get_db

        mock_db = AsyncMock()

        # Mock account existence
        account_mock = MagicMock()
        account_mock.id = "test-acct-uuid"
        account_result = MagicMock()
        account_result.scalar_one_or_none.return_value = account_mock

        # Mock system_config lookup for validation (text query uses one_or_none)
        sys_row = MagicMock()
        sys_row.data_type = "float"
        sys_row.min_value = 0.5
        sys_row.max_value = 2.0
        sys_result = MagicMock()
        sys_result.one_or_none.return_value = sys_row

        # Mock existing override check (none exists)
        existing_result = MagicMock()
        existing_result.scalar_one_or_none.return_value = None

        mock_db.execute.side_effect = [account_result, sys_result, existing_result]
        mock_db.add = MagicMock()
        mock_db.commit = AsyncMock()
        mock_db.close = AsyncMock()

        async def override_get_db():
            yield mock_db

        app.dependency_overrides[actual_get_db] = override_get_db

        try:
            client = TestClient(app)
            response = client.patch(
                "/api/v1/accounts/test-acct-uuid/config",
                json={"parameter_name": "risk_per_trade_pct", "parameter_value": "1.5"},
                headers=self._get_auth_header(),
            )
            assert response.status_code == 200
            data = response.json()
            assert data["parameter_name"] == "risk_per_trade_pct"
            assert data["parameter_value"] == "1.5"
        finally:
            app.dependency_overrides.clear()

    def test_patch_config_returns_404_for_nonexistent_account(self):
        """PATCH /api/v1/accounts/{id}/config returns 404 for non-existent account."""
        from fastapi.testclient import TestClient
        from backend.main import app
        from backend.api.dependencies import get_db as actual_get_db

        mock_db = AsyncMock()
        account_result = MagicMock()
        account_result.scalar_one_or_none.return_value = None
        mock_db.execute.return_value = account_result
        mock_db.close = AsyncMock()

        async def override_get_db():
            yield mock_db

        app.dependency_overrides[actual_get_db] = override_get_db

        try:
            client = TestClient(app)
            response = client.patch(
                "/api/v1/accounts/nonexistent-uuid/config",
                json={"parameter_name": "risk_per_trade_pct", "parameter_value": "1.5"},
                headers=self._get_auth_header(),
            )
            assert response.status_code == 404
        finally:
            app.dependency_overrides.clear()

    def test_patch_config_rejects_non_per_account_param(self):
        """3.5: PATCH rejects shared parameters that can't be overridden per-account."""
        from fastapi.testclient import TestClient
        from backend.main import app
        from backend.api.dependencies import get_db as actual_get_db

        mock_db = AsyncMock()

        # Mock account existence
        account_mock = MagicMock()
        account_mock.id = "test-acct-uuid"
        account_result = MagicMock()
        account_result.scalar_one_or_none.return_value = account_mock
        mock_db.execute.return_value = account_result
        mock_db.close = AsyncMock()

        async def override_get_db():
            yield mock_db

        app.dependency_overrides[actual_get_db] = override_get_db

        try:
            client = TestClient(app)
            response = client.patch(
                "/api/v1/accounts/test-acct-uuid/config",
                json={"parameter_name": "ema_fast_period", "parameter_value": "10"},
                headers=self._get_auth_header(),
            )
            assert response.status_code == 400
            assert "not a per-account parameter" in response.json()["detail"]
        finally:
            app.dependency_overrides.clear()

    def test_patch_config_validates_value_range(self):
        """3.4: PATCH validates data_type and min/max from system_config."""
        from fastapi.testclient import TestClient
        from backend.main import app
        from backend.api.dependencies import get_db as actual_get_db

        mock_db = AsyncMock()

        # Mock account existence
        account_mock = MagicMock()
        account_mock.id = "test-acct-uuid"
        account_result = MagicMock()
        account_result.scalar_one_or_none.return_value = account_mock

        # Mock system_config lookup — risk_per_trade_pct has max 2.0 (text query uses one_or_none)
        sys_row = MagicMock()
        sys_row.data_type = "float"
        sys_row.min_value = 0.5
        sys_row.max_value = 2.0
        sys_result = MagicMock()
        sys_result.one_or_none.return_value = sys_row

        mock_db.execute.side_effect = [account_result, sys_result]
        mock_db.close = AsyncMock()

        async def override_get_db():
            yield mock_db

        app.dependency_overrides[actual_get_db] = override_get_db

        try:
            client = TestClient(app)
            # Try setting risk_per_trade_pct to 5.0 (above max 2.0)
            response = client.patch(
                "/api/v1/accounts/test-acct-uuid/config",
                json={"parameter_name": "risk_per_trade_pct", "parameter_value": "5.0"},
                headers=self._get_auth_header(),
            )
            assert response.status_code == 400
            assert "range" in response.json()["detail"].lower() or "max" in response.json()["detail"].lower()
        finally:
            app.dependency_overrides.clear()


class TestSharedConfigEndpoint:
    """3.6: Test that existing shared config endpoint still works unchanged."""

    @pytest.mark.database
    def test_shared_config_endpoint_returns_categories(self):
        """GET /api/v1/config returns categories grouped response."""
        from fastapi.testclient import TestClient
        from backend.main import app
        from backend.api.auth import create_access_token

        client = TestClient(app)
        token = create_access_token({"sub": "admin"})
        response = client.get(
            "/api/v1/config",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert "categories" in data
        assert isinstance(data["categories"], dict)


class TestAccountConfigSchemas:
    """3.7: Tests for Pydantic schemas."""

    def test_account_config_update_schema_valid(self):
        """AccountConfigUpdate accepts valid parameter_name and parameter_value."""
        from backend.schemas.account_config import AccountConfigUpdate

        update = AccountConfigUpdate(
            parameter_name="risk_per_trade_pct",
            parameter_value="1.5",
        )
        assert update.parameter_name == "risk_per_trade_pct"
        assert update.parameter_value == "1.5"

    def test_account_config_update_schema_requires_fields(self):
        """AccountConfigUpdate requires both parameter_name and parameter_value."""
        from backend.schemas.account_config import AccountConfigUpdate
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            AccountConfigUpdate()

    def test_account_config_response_schema(self):
        """AccountConfigResponse can hold effective config data."""
        from backend.schemas.account_config import AccountConfigResponse

        response = AccountConfigResponse(
            account_id="uuid-123",
            parameters=[
                {
                    "parameter_name": "risk_per_trade_pct",
                    "effective_value": "1.5",
                    "source": "account_override",
                    "data_type": "float",
                    "default_value": "1.0",
                    "min_value": 0.5,
                    "max_value": 2.0,
                }
            ],
        )
        assert response.account_id == "uuid-123"
        assert len(response.parameters) == 1


# ============================================================================
# Task 4: Seed Per-Account Parameter Definitions Tests
# ============================================================================


class TestAccountConfigSeed:
    """Tests for per-account parameter seed SQL file."""

    SEED_PATH = os.path.join(
        os.path.dirname(__file__), "..", "database", "seeds", "account_config_defaults.sql"
    )

    def test_seed_file_exists(self):
        """4.1: Seed SQL file for per-account parameters exists."""
        assert os.path.isfile(self.SEED_PATH), f"Seed file not found: {self.SEED_PATH}"

    def test_seed_contains_all_per_account_parameters(self):
        """4.2: Seed SQL contains all 5 per-account parameters."""
        content = Path(self.SEED_PATH).read_text()
        required_params = [
            "capital_amount",
            "risk_per_trade_pct",
            "daily_loss_limit_pct",
            "max_symbol_allocation_pct",
            "max_open_positions",
        ]
        for param in required_params:
            assert param in content, f"Missing per-account parameter '{param}' in seed"

    def test_seed_uses_per_account_category(self):
        """4.1: Seed SQL uses 'per_account' category."""
        content = Path(self.SEED_PATH).read_text()
        assert "'per_account'" in content, "Seed should use 'per_account' category"

    def test_seed_has_conflict_handling(self):
        """Seed SQL has ON CONFLICT handling for idempotent execution."""
        content = Path(self.SEED_PATH).read_text()
        assert "ON CONFLICT" in content, "Seed should handle conflicts for idempotent execution"

    def test_shared_parameters_not_in_per_account_seed(self):
        """4.3: Shared parameters (EMA, RSI, MACD, etc.) are NOT in the per-account seed."""
        content = Path(self.SEED_PATH).read_text()
        shared_params = [
            "ema_fast_period", "ema_slow_period", "rsi_period",
            "macd_fast", "macd_slow", "confidence_threshold",
        ]
        for param in shared_params:
            assert param not in content, f"Shared param '{param}' should NOT be in per-account seed"


class TestAccountConfigSchema:
    """Tests for account_config SQL schema file."""

    SCHEMA_PATH = os.path.join(
        os.path.dirname(__file__), "..", "database", "schemas", "account_config.sql"
    )

    def test_schema_file_exists(self):
        """SQL schema file for account_config table exists."""
        assert os.path.isfile(self.SCHEMA_PATH), f"Schema file not found: {self.SCHEMA_PATH}"

    def test_schema_creates_account_config_table(self):
        """Schema contains CREATE TABLE for account_config."""
        content = Path(self.SCHEMA_PATH).read_text()
        assert "CREATE TABLE" in content
        assert "account_config" in content

    def test_schema_has_cascade_delete(self):
        """Schema has ON DELETE CASCADE for account_id FK."""
        content = Path(self.SCHEMA_PATH).read_text()
        assert "ON DELETE CASCADE" in content

    def test_schema_has_unique_constraint(self):
        """Schema has UNIQUE constraint on (account_id, parameter_name)."""
        content = Path(self.SCHEMA_PATH).read_text()
        assert "UNIQUE" in content
        assert "account_id" in content
        assert "parameter_name" in content

    def test_schema_has_data_type_check(self):
        """Schema has CHECK constraint for valid data_type values."""
        content = Path(self.SCHEMA_PATH).read_text()
        assert "CHECK" in content
        for dtype in ["int", "float", "bool", "string", "json"]:
            assert f"'{dtype}'" in content
