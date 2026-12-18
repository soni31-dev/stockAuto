"""
Tests for Story 3A.1: Accounts Table and Account Management API.

Covers:
- SQLAlchemy Account ORM model
- Pydantic request/response schemas
- API CRUD endpoints (create, list, get, update, delete)
- Credential encryption and masking
- Max 5 accounts limit
- JWT auth requirement
- Soft-delete behavior
- Default "primary" account seed
"""

import pytest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from cryptography.fernet import Fernet
from pydantic import ValidationError

from backend.models.account import Account
from backend.schemas.account import (
    AccountCreate,
    AccountListResponse,
    AccountResponse,
    AccountUpdate,
)
from backend.utils.encryption import CredentialManager


# ============================================================================
# ORM Model Tests
# ============================================================================


class TestAccountModel:
    """Test SQLAlchemy Account ORM model."""

    def test_account_creation_with_defaults(self):
        """Account instance has correct default values."""
        account = Account(account_name="test_account")
        assert account.account_name == "test_account"
        assert account.broker == "fyers"
        assert account.fyers_app_id == ""
        assert account.api_key_encrypted == ""
        assert account.api_secret_encrypted == ""
        assert account.refresh_token_encrypted == ""
        assert account.capital_amount == Decimal("0")
        assert account.is_active is False
        assert account.auth_status == "disconnected"

    def test_account_creation_with_all_fields(self):
        """Account instance with all fields explicitly set."""
        account = Account(
            account_name="trading_main",
            broker="fyers",
            fyers_app_id="XYZ123",
            api_key_encrypted="enc_key",
            api_secret_encrypted="enc_secret",
            refresh_token_encrypted="enc_refresh",
            capital_amount=Decimal("500000.00"),
            is_active=True,
            auth_status="connected",
        )
        assert account.account_name == "trading_main"
        assert account.broker == "fyers"
        assert account.fyers_app_id == "XYZ123"
        assert account.api_key_encrypted == "enc_key"
        assert account.api_secret_encrypted == "enc_secret"
        assert account.refresh_token_encrypted == "enc_refresh"
        assert account.capital_amount == Decimal("500000.00")
        assert account.is_active is True
        assert account.auth_status == "connected"

    def test_refresh_token_encrypted_default_empty(self):
        """refresh_token_encrypted defaults to empty string."""
        account = Account(account_name="no_refresh")
        assert account.refresh_token_encrypted == ""

    def test_refresh_token_encrypted_set_explicitly(self):
        """refresh_token_encrypted can be set to a non-empty value."""
        account = Account(
            account_name="has_refresh",
            refresh_token_encrypted="encrypted_token_data",
        )
        assert account.refresh_token_encrypted == "encrypted_token_data"

    def test_account_tablename(self):
        """ORM maps to 'accounts' table."""
        assert Account.__tablename__ == "accounts"

    def test_account_capital_decimal_precision(self):
        """Capital amount preserves 2 decimal places."""
        account = Account(
            account_name="precise",
            capital_amount=Decimal("123456.78"),
        )
        assert account.capital_amount == Decimal("123456.78")

    def test_account_auth_status_values(self):
        """auth_status accepts valid string values."""
        for status in ("disconnected", "connected", "error"):
            account = Account(account_name=f"test_{status}", auth_status=status)
            assert account.auth_status == status


# ============================================================================
# Pydantic Schema Tests
# ============================================================================


class TestAccountCreateSchema:
    """Test AccountCreate Pydantic schema validation."""

    def test_valid_account_create(self):
        """Valid payload passes validation."""
        data = AccountCreate(
            account_name="main_trading",
            fyers_app_id="APP123",
            api_key="my_api_key_12345",
            api_secret="my_api_secret_67890",
            capital_amount=Decimal("500000"),
        )
        assert data.account_name == "main_trading"
        assert data.broker == "fyers"
        assert data.capital_amount == Decimal("500000")

    def test_broker_defaults_to_fyers(self):
        """Broker field defaults to 'fyers'."""
        data = AccountCreate(
            account_name="test",
            fyers_app_id="APP",
            api_key="key",
            api_secret="secret",
            capital_amount=Decimal("100"),
        )
        assert data.broker == "fyers"

    def test_broker_must_be_fyers(self):
        """Non-fyers broker raises validation error."""
        with pytest.raises(ValidationError):
            AccountCreate(
                account_name="test",
                broker="zerodha",
                fyers_app_id="APP",
                api_key="key",
                api_secret="secret",
                capital_amount=Decimal("100"),
            )

    def test_broker_case_insensitive(self):
        """Broker field is case-insensitive."""
        data = AccountCreate(
            account_name="test",
            broker="FYERS",
            fyers_app_id="APP",
            api_key="key",
            api_secret="secret",
            capital_amount=Decimal("100"),
        )
        assert data.broker == "fyers"

    def test_account_name_required(self):
        """Missing account_name raises validation error."""
        with pytest.raises(ValidationError):
            AccountCreate(
                fyers_app_id="APP",
                api_key="key",
                api_secret="secret",
                capital_amount=Decimal("100"),
            )

    def test_account_name_max_length(self):
        """Account name over 100 chars raises validation error."""
        with pytest.raises(ValidationError):
            AccountCreate(
                account_name="x" * 101,
                fyers_app_id="APP",
                api_key="key",
                api_secret="secret",
                capital_amount=Decimal("100"),
            )

    def test_account_name_min_length(self):
        """Empty account name raises validation error."""
        with pytest.raises(ValidationError):
            AccountCreate(
                account_name="",
                fyers_app_id="APP",
                api_key="key",
                api_secret="secret",
                capital_amount=Decimal("100"),
            )

    def test_capital_must_be_positive(self):
        """Zero or negative capital raises validation error."""
        with pytest.raises(ValidationError):
            AccountCreate(
                account_name="test",
                fyers_app_id="APP",
                api_key="key",
                api_secret="secret",
                capital_amount=Decimal("0"),
            )

    def test_capital_negative_rejected(self):
        """Negative capital raises validation error."""
        with pytest.raises(ValidationError):
            AccountCreate(
                account_name="test",
                fyers_app_id="APP",
                api_key="key",
                api_secret="secret",
                capital_amount=Decimal("-100"),
            )

    def test_api_key_required(self):
        """Missing api_key raises validation error."""
        with pytest.raises(ValidationError):
            AccountCreate(
                account_name="test",
                fyers_app_id="APP",
                api_secret="secret",
                capital_amount=Decimal("100"),
            )

    def test_api_secret_required(self):
        """Missing api_secret raises validation error."""
        with pytest.raises(ValidationError):
            AccountCreate(
                account_name="test",
                fyers_app_id="APP",
                api_key="key",
                capital_amount=Decimal("100"),
            )

    def test_fyers_app_id_required(self):
        """Missing fyers_app_id raises validation error."""
        with pytest.raises(ValidationError):
            AccountCreate(
                account_name="test",
                api_key="key",
                api_secret="secret",
                capital_amount=Decimal("100"),
            )


class TestAccountUpdateSchema:
    """Test AccountUpdate Pydantic schema validation."""

    def test_all_fields_optional(self):
        """Empty update payload is valid."""
        data = AccountUpdate()
        assert data.account_name is None
        assert data.api_key is None
        assert data.api_secret is None
        assert data.refresh_token is None
        assert data.capital_amount is None
        assert data.is_active is None

    def test_partial_update(self):
        """Can update a single field."""
        data = AccountUpdate(capital_amount=Decimal("1000000"))
        assert data.capital_amount == Decimal("1000000")
        assert data.account_name is None

    def test_is_active_update(self):
        """Can update is_active field."""
        data = AccountUpdate(is_active=True)
        assert data.is_active is True

    def test_capital_must_be_positive_if_set(self):
        """Update capital with zero raises validation error."""
        with pytest.raises(ValidationError):
            AccountUpdate(capital_amount=Decimal("0"))

    def test_refresh_token_optional(self):
        """refresh_token is optional and defaults to None."""
        data = AccountUpdate()
        assert data.refresh_token is None

    def test_refresh_token_valid(self):
        """refresh_token accepts non-empty string."""
        data = AccountUpdate(refresh_token="valid_refresh_token_value")
        assert data.refresh_token == "valid_refresh_token_value"

    def test_refresh_token_empty_string_rejected(self):
        """Empty string refresh_token raises validation error."""
        with pytest.raises(ValidationError):
            AccountUpdate(refresh_token="")


class TestAccountResponseSchema:
    """Test AccountResponse Pydantic schema."""

    def test_response_creation(self):
        """AccountResponse can be created with all fields."""
        resp = AccountResponse(
            id="uuid-123",
            account_name="main",
            broker="fyers",
            fyers_app_id="APP",
            api_key="XYZW***...***ABCD",
            api_secret="MNOP***...***QRST",
            fyers_id="XY12345",
            has_totp=True,
            capital_amount=Decimal("500000"),
            is_active=True,
            auth_status="connected",
            has_refresh_token=True,
            created_at="2026-03-09T10:00:00+00:00",
            updated_at="2026-03-09T10:00:00+00:00",
        )
        assert resp.id == "uuid-123"
        assert resp.api_key == "XYZW***...***ABCD"
        assert resp.api_secret == "MNOP***...***QRST"
        assert resp.has_refresh_token is True

    def test_response_no_refresh_token(self):
        """AccountResponse has_refresh_token=False when no token stored."""
        resp = AccountResponse(
            id="uuid-456",
            account_name="no_token",
            broker="fyers",
            fyers_app_id="APP",
            api_key="***",
            api_secret="***",
            fyers_id="",
            has_totp=False,
            capital_amount=Decimal("100000"),
            is_active=False,
            auth_status="disconnected",
            has_refresh_token=False,
            created_at="2026-03-09T10:00:00+00:00",
            updated_at="2026-03-09T10:00:00+00:00",
        )
        assert resp.has_refresh_token is False

    def test_list_response(self):
        """AccountListResponse wraps accounts with count."""
        resp = AccountListResponse(accounts=[], count=0)
        assert resp.count == 0
        assert resp.accounts == []


# ============================================================================
# Credential Manager Integration Tests
# ============================================================================


class TestAccountCredentialEncryption:
    """Test Fernet encryption integration for account credentials."""

    def setup_method(self):
        """Generate fresh Fernet key for each test."""
        self.key = Fernet.generate_key().decode()
        self.cm = CredentialManager(self.key)

    def test_encrypt_api_key(self):
        """API key is encrypted and can be decrypted."""
        plaintext = "my_fyers_api_key_12345"
        encrypted = self.cm.encrypt_credential(plaintext)
        assert encrypted != plaintext
        decrypted = self.cm.decrypt_credential(encrypted)
        assert decrypted == plaintext

    def test_encrypt_api_secret(self):
        """API secret is encrypted and can be decrypted."""
        plaintext = "my_fyers_secret_67890"
        encrypted = self.cm.encrypt_credential(plaintext)
        decrypted = self.cm.decrypt_credential(encrypted)
        assert decrypted == plaintext

    def test_mask_credential_long(self):
        """Long credential is properly masked."""
        cred = "ABCDEFGHIJKLMNOP"
        masked = CredentialManager.mask_credential(cred)
        assert masked.startswith("ABCD")
        assert masked.endswith("MNOP")
        assert "***" in masked

    def test_mask_credential_short(self):
        """Short credential is fully masked."""
        cred = "AB"
        masked = CredentialManager.mask_credential(cred)
        assert masked == "***"

    def test_mask_empty_credential(self):
        """Empty credential returns empty string for masking."""
        # CredentialManager.mask_credential handles short strings
        masked = CredentialManager.mask_credential("")
        assert masked == "***"

    def test_encryption_uniqueness(self):
        """Same plaintext produces different ciphertext each time."""
        plaintext = "same_api_key_value"
        enc1 = self.cm.encrypt_credential(plaintext)
        enc2 = self.cm.encrypt_credential(plaintext)
        assert enc1 != enc2
        # Both decrypt to same value
        assert self.cm.decrypt_credential(enc1) == plaintext
        assert self.cm.decrypt_credential(enc2) == plaintext

    def test_re_encrypt_on_update(self):
        """Simulates re-encryption when credentials are updated."""
        old_key = "old_api_key_value"
        new_key = "new_api_key_value"

        old_encrypted = self.cm.encrypt_credential(old_key)
        new_encrypted = self.cm.encrypt_credential(new_key)

        assert old_encrypted != new_encrypted
        assert self.cm.decrypt_credential(old_encrypted) == old_key
        assert self.cm.decrypt_credential(new_encrypted) == new_key


# ============================================================================
# API Route Tests (using FastAPI TestClient)
# ============================================================================


class TestAccountAPI:
    """Test account CRUD API endpoints."""

    def setup_method(self):
        """Set up test fixtures."""
        self.fernet_key = Fernet.generate_key().decode()

    def _get_auth_header(self):
        """Generate valid JWT auth header for testing."""
        from backend.api.auth import create_access_token

        token = create_access_token({"sub": "admin"})
        return {"Authorization": f"Bearer {token}"}

    def test_list_accounts_requires_auth(self):
        """GET /api/v1/accounts without token returns 403."""
        from fastapi.testclient import TestClient
        from backend.main import app

        client = TestClient(app)
        response = client.get("/api/v1/accounts")
        assert response.status_code in (401, 403)

    def test_create_account_requires_auth(self):
        """POST /api/v1/accounts without token returns 403."""
        from fastapi.testclient import TestClient
        from backend.main import app

        client = TestClient(app)
        response = client.post("/api/v1/accounts", json={})
        assert response.status_code in (401, 403)

    def test_get_account_requires_auth(self):
        """GET /api/v1/accounts/{id} without token returns 403."""
        from fastapi.testclient import TestClient
        from backend.main import app

        client = TestClient(app)
        response = client.get("/api/v1/accounts/some-uuid")
        assert response.status_code in (401, 403)

    def test_update_account_requires_auth(self):
        """PATCH /api/v1/accounts/{id} without token returns 403."""
        from fastapi.testclient import TestClient
        from backend.main import app

        client = TestClient(app)
        response = client.patch("/api/v1/accounts/some-uuid", json={})
        assert response.status_code in (401, 403)

    def test_delete_account_requires_auth(self):
        """DELETE /api/v1/accounts/{id} without token returns 403."""
        from fastapi.testclient import TestClient
        from backend.main import app

        client = TestClient(app)
        response = client.delete("/api/v1/accounts/some-uuid")
        assert response.status_code in (401, 403)


# ============================================================================
# Account Create Schema Edge Cases
# ============================================================================


class TestAccountCreateEdgeCases:
    """Edge case tests for AccountCreate validation."""

    def test_account_name_with_spaces(self):
        """Account name with spaces is valid."""
        data = AccountCreate(
            account_name="My Trading Account",
            fyers_app_id="APP",
            api_key="key",
            api_secret="secret",
            capital_amount=Decimal("100"),
        )
        assert data.account_name == "My Trading Account"

    def test_account_name_exactly_100_chars(self):
        """Account name at exactly 100 chars is valid."""
        data = AccountCreate(
            account_name="x" * 100,
            fyers_app_id="APP",
            api_key="key",
            api_secret="secret",
            capital_amount=Decimal("100"),
        )
        assert len(data.account_name) == 100

    def test_large_capital_amount(self):
        """Large capital amount is accepted."""
        data = AccountCreate(
            account_name="big_account",
            fyers_app_id="APP",
            api_key="key",
            api_secret="secret",
            capital_amount=Decimal("9999999999999.99"),
        )
        assert data.capital_amount == Decimal("9999999999999.99")

    def test_small_capital_amount(self):
        """Small positive capital amount is accepted."""
        data = AccountCreate(
            account_name="small_account",
            fyers_app_id="APP",
            api_key="key",
            api_secret="secret",
            capital_amount=Decimal("0.01"),
        )
        assert data.capital_amount == Decimal("0.01")


# ============================================================================
# Account Route Module-Level Constants
# ============================================================================


class TestAccountConstants:
    """Test module constants and configuration."""

    def test_max_accounts_constant(self):
        """MAX_ACCOUNTS is set to 5."""
        from backend.api.routes.accounts import MAX_ACCOUNTS

        assert MAX_ACCOUNTS == 5

    def _make_account(self, **overrides):
        """Helper to create a fully populated Account for unit tests."""
        from datetime import datetime, timezone

        defaults = dict(
            account_name="test_account",
            broker="fyers",
            fyers_app_id="APP123",
            api_key_encrypted="",
            api_secret_encrypted="",
            refresh_token_encrypted="",
            capital_amount=Decimal("100000"),
            is_active=False,
            auth_status="disconnected",
        )
        defaults.update(overrides)
        account = Account(**defaults)
        account.id = overrides.get("id", "test-uuid")
        account.created_at = datetime.now(timezone.utc)
        account.updated_at = datetime.now(timezone.utc)
        return account

    def test_account_to_response_empty_credentials(self):
        """_account_to_response handles empty credential fields."""
        from backend.api.routes.accounts import _account_to_response

        account = self._make_account(account_name="empty_creds")
        resp = _account_to_response(account, cm=None)
        assert resp.api_key == ""
        assert resp.api_secret == ""

    def test_account_to_response_with_encrypted_credentials(self):
        """_account_to_response decrypts and masks credentials."""
        from backend.api.routes.accounts import _account_to_response

        key = Fernet.generate_key().decode()
        cm = CredentialManager(key)

        encrypted_key = cm.encrypt_credential("my_long_api_key_value_12345")
        encrypted_secret = cm.encrypt_credential("my_long_api_secret_value_67890")

        account = self._make_account(
            id="test-uuid-2",
            account_name="masked_test",
            api_key_encrypted=encrypted_key,
            api_secret_encrypted=encrypted_secret,
        )

        resp = _account_to_response(account, cm)
        # Should be masked, not plaintext
        assert resp.api_key != "my_long_api_key_value_12345"
        assert resp.api_secret != "my_long_api_secret_value_67890"
        assert "***" in resp.api_key
        assert "***" in resp.api_secret

    def test_account_to_response_with_no_cm_and_encrypted(self):
        """_account_to_response without CredentialManager masks non-empty creds as '***'."""
        from backend.api.routes.accounts import _account_to_response

        account = self._make_account(
            id="test-uuid-3",
            account_name="no_cm",
            api_key_encrypted="some_encrypted_value",
            api_secret_encrypted="some_encrypted_value",
        )

        resp = _account_to_response(account, cm=None)
        assert resp.api_key == "***"
        assert resp.api_secret == "***"


# ============================================================================
# Seed Data Tests
# ============================================================================


class TestDefaultAccountSeed:
    """Test default 'primary' account seed SQL."""

    def test_seed_sql_exists(self):
        """Seed file for default account exists."""
        from pathlib import Path

        seed_path = Path("database/seeds/default_account.sql")
        assert seed_path.exists(), f"Seed file not found: {seed_path}"

    def test_seed_sql_content(self):
        """Seed SQL contains correct default account values."""
        from pathlib import Path

        seed_path = Path("database/seeds/default_account.sql")
        content = seed_path.read_text()
        assert "'primary'" in content
        assert "'fyers'" in content
        assert "ON CONFLICT" in content
        assert "DO NOTHING" in content

    def test_schema_sql_exists(self):
        """Schema file for accounts table exists."""
        from pathlib import Path

        schema_path = Path("database/schemas/accounts.sql")
        assert schema_path.exists(), f"Schema file not found: {schema_path}"

    def test_schema_sql_content(self):
        """Schema SQL contains correct table definition."""
        from pathlib import Path

        schema_path = Path("database/schemas/accounts.sql")
        content = schema_path.read_text()
        assert "CREATE TABLE" in content
        assert "accounts" in content
        assert "account_name" in content
        assert "api_key_encrypted" in content
        assert "api_secret_encrypted" in content
        assert "refresh_token_encrypted" in content
        assert "capital_amount" in content
        assert "is_active" in content
        assert "auth_status" in content
        assert "gen_random_uuid()" in content
        assert "update_updated_at_column()" in content


# ============================================================================
# Router Registration Test
# ============================================================================


class TestRouterRegistration:
    """Test that accounts router is properly registered in main app."""

    def test_accounts_router_registered(self):
        """Accounts router is included in the FastAPI app."""
        from backend.main import app

        routes = [r.path for r in app.routes]
        assert "/api/v1/accounts" in routes or "/api/v1/accounts/" in routes or any(
            "/api/v1/accounts" in r for r in routes
        )

    def test_accounts_endpoints_exist(self):
        """All CRUD endpoints are registered."""
        from backend.main import app

        paths = set()
        for route in app.routes:
            if hasattr(route, "path"):
                paths.add(route.path)

        # Check key account endpoints exist
        assert "/api/v1/accounts" in paths or "/api/v1/accounts/" in paths
        assert "/api/v1/accounts/{account_id}" in paths


# ============================================================================
# CRUD Integration Tests (with mocked DB and auth)
# ============================================================================


class TestAccountCRUDOperations:
    """Test account CRUD endpoints with mocked database and auth."""

    def setup_method(self):
        """Set up test client with mocked dependencies."""
        from backend.main import app
        from backend.api.dependencies import get_current_user, get_db

        self.mock_db = AsyncMock()
        self.mock_db.add = MagicMock()
        self.fernet_key = Fernet.generate_key().decode()
        self.cm = CredentialManager(self.fernet_key)

        async def override_get_db():
            yield self.mock_db

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_current_user] = lambda: "admin"

        self._cm_patcher = patch(
            "backend.api.routes.accounts._get_credential_manager",
            return_value=self.cm,
        )
        self._cm_patcher.start()

        from fastapi.testclient import TestClient

        self.client = TestClient(app)
        self.app = app

    def teardown_method(self):
        """Clean up dependency overrides."""
        self._cm_patcher.stop()
        self.app.dependency_overrides.clear()

    def _mock_account(self, **overrides):
        """Create a mock Account with all required attributes."""
        defaults = dict(
            id="test-uuid-123",
            account_name="test_account",
            broker="fyers",
            fyers_app_id="APP123",
            api_key_encrypted="",
            api_secret_encrypted="",
            refresh_token_encrypted="",
            fyers_id="",
            totp_secret_encrypted="",
            pin_encrypted="",
            capital_amount=Decimal("100000"),
            is_active=False,
            auth_status="disconnected",
            created_at=datetime(2026, 3, 9, tzinfo=timezone.utc),
            updated_at=datetime(2026, 3, 9, tzinfo=timezone.utc),
        )
        defaults.update(overrides)
        mock = MagicMock()
        for k, v in defaults.items():
            setattr(mock, k, v)
        return mock

    def test_list_accounts_empty(self):
        """GET /api/v1/accounts returns empty list when no accounts."""
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.get("/api/v1/accounts")
        assert response.status_code == 200
        data = response.json()
        assert data["accounts"] == []
        assert data["count"] == 0

    def test_list_accounts_returns_data(self):
        """GET /api/v1/accounts returns accounts with masked credentials."""
        account = self._mock_account()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [account]
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.get("/api/v1/accounts")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 1
        assert data["accounts"][0]["account_name"] == "test_account"
        assert data["accounts"][0]["broker"] == "fyers"

    def test_create_account_success(self):
        """POST /api/v1/accounts creates account with masked creds in response."""
        count_result = MagicMock()
        count_result.scalar.return_value = 0
        unique_result = MagicMock()
        unique_result.scalar_one_or_none.return_value = None
        self.mock_db.execute = AsyncMock(side_effect=[count_result, unique_result])
        self.mock_db.commit = AsyncMock()

        async def set_db_fields(obj):
            obj.id = obj.id or "new-uuid"
            obj.created_at = obj.created_at or datetime(2026, 3, 9, tzinfo=timezone.utc)
            obj.updated_at = obj.updated_at or datetime(2026, 3, 9, tzinfo=timezone.utc)

        self.mock_db.refresh = AsyncMock(side_effect=set_db_fields)

        response = self.client.post("/api/v1/accounts", json={
            "account_name": "new_account",
            "fyers_app_id": "APP456",
            "api_key": "my_long_api_key_12345",
            "api_secret": "my_long_api_secret_67890",
            "capital_amount": "500000",
        })
        assert response.status_code == 201
        data = response.json()
        assert data["account_name"] == "new_account"
        assert data["broker"] == "fyers"
        assert "***" in data["api_key"]
        assert "***" in data["api_secret"]

    def test_create_account_max_limit_400(self):
        """POST /api/v1/accounts returns 400 when 5 accounts already exist."""
        count_result = MagicMock()
        count_result.scalar.return_value = 5
        self.mock_db.execute = AsyncMock(return_value=count_result)

        response = self.client.post("/api/v1/accounts", json={
            "account_name": "sixth",
            "fyers_app_id": "APP",
            "api_key": "key_value_123",
            "api_secret": "secret_value_456",
            "capital_amount": "100000",
        })
        assert response.status_code == 400
        assert "Maximum 5 accounts" in response.json()["detail"]

    def test_create_account_duplicate_name_409(self):
        """POST /api/v1/accounts returns 409 for duplicate account name."""
        count_result = MagicMock()
        count_result.scalar.return_value = 1
        existing = self._mock_account(account_name="taken")
        unique_result = MagicMock()
        unique_result.scalar_one_or_none.return_value = existing
        self.mock_db.execute = AsyncMock(side_effect=[count_result, unique_result])

        response = self.client.post("/api/v1/accounts", json={
            "account_name": "taken",
            "fyers_app_id": "APP",
            "api_key": "key_value_123",
            "api_secret": "secret_value_456",
            "capital_amount": "100000",
        })
        assert response.status_code == 409

    def test_get_account_success(self):
        """GET /api/v1/accounts/{id} returns account details."""
        account = self._mock_account(id="found-uuid")
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = account
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.get("/api/v1/accounts/found-uuid")
        assert response.status_code == 200
        assert response.json()["id"] == "found-uuid"

    def test_get_account_not_found_404(self):
        """GET /api/v1/accounts/{id} returns 404 for missing account."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.get("/api/v1/accounts/bad-uuid")
        assert response.status_code == 404

    def test_update_account_capital(self):
        """PATCH /api/v1/accounts/{id} updates capital_amount."""
        account = self._mock_account(id="upd-uuid")
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = account
        self.mock_db.execute = AsyncMock(return_value=mock_result)
        self.mock_db.commit = AsyncMock()
        self.mock_db.refresh = AsyncMock()

        response = self.client.patch(
            "/api/v1/accounts/upd-uuid",
            json={"capital_amount": "200000"},
        )
        assert response.status_code == 200

    def test_update_account_not_found_404(self):
        """PATCH /api/v1/accounts/{id} returns 404 for missing account."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.patch(
            "/api/v1/accounts/bad-uuid",
            json={"capital_amount": "100"},
        )
        assert response.status_code == 404

    def test_update_account_duplicate_name_409(self):
        """PATCH /api/v1/accounts/{id} returns 409 for duplicate name."""
        account = self._mock_account(id="upd-uuid")
        find_result = MagicMock()
        find_result.scalar_one_or_none.return_value = account

        existing = self._mock_account(id="other-uuid", account_name="taken")
        unique_result = MagicMock()
        unique_result.scalar_one_or_none.return_value = existing

        self.mock_db.execute = AsyncMock(side_effect=[find_result, unique_result])

        response = self.client.patch(
            "/api/v1/accounts/upd-uuid",
            json={"account_name": "taken"},
        )
        assert response.status_code == 409

    def test_delete_soft_deletes(self):
        """DELETE /api/v1/accounts/{id} sets is_active=False (soft-delete)."""
        account = self._mock_account(id="del-uuid", is_active=True)
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = account
        self.mock_db.execute = AsyncMock(return_value=mock_result)
        self.mock_db.commit = AsyncMock()

        response = self.client.delete("/api/v1/accounts/del-uuid")
        assert response.status_code == 200
        assert account.is_active is False
        assert "deactivated" in response.json()["detail"]

    def test_delete_not_found_404(self):
        """DELETE /api/v1/accounts/{id} returns 404 for missing account."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        self.mock_db.execute = AsyncMock(return_value=mock_result)

        response = self.client.delete("/api/v1/accounts/bad-uuid")
        assert response.status_code == 404
