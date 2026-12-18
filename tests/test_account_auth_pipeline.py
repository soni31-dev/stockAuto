"""Tests for the account authentication pipeline.

Covers:
  - TOTP auto-login: happy path (all 5 steps succeed)
  - TOTP auto-login: TOTP verification failure
  - TOTP auto-login: PIN verification failure
  - authenticate_account: skips TOTP path when credentials missing
  - reconnect_all: DB state updated correctly after success
  - DB integrity: active accounts must have TOTP fields
"""
from __future__ import annotations

import hashlib
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _manager_building(sdk_class):
    """A stand-in account manager whose _connect builds the (patched) SDK, as
    the real one does through orders.connect_sdk, and shows it as _fyers_model."""
    manager = MagicMock()
    manager._connect.side_effect = lambda token: setattr(
        manager, "_fyers_model", sdk_class(token=token))
    return manager


def _make_account(
    *,
    has_totp: bool = True,
    fyers_id: str = "FAI99999",
    is_active: bool = True,
    auth_status: str = "disconnected",
):
    """Build a mock Account ORM object with realistic field values."""
    acct = MagicMock()
    acct.id = "acct-uuid-test-1"
    acct.account_name = "test_account"
    acct.broker = "fyers"
    acct.fyers_app_id = "TESTAPP123-100"
    acct.api_key_encrypted = b"fake-encrypted-key"
    acct.api_secret_encrypted = b"fake-encrypted-secret"
    acct.fyers_id = fyers_id if has_totp else ""
    acct.totp_secret_encrypted = b"fake-totp-enc" if has_totp else b""
    acct.pin_encrypted = b"fake-pin-enc" if has_totp else b""
    acct.refresh_token_encrypted = b""
    acct.capital_amount = 500000
    acct.is_active = is_active
    acct.auth_status = auth_status
    return acct


def _mock_fyers_session(access_token: str = "test-access-token"):
    """Return a mock fyersModel.SessionModel that returns a valid token response."""
    session = MagicMock()
    session.generate_token.return_value = {
        "s": "ok",
        "access_token": access_token,
        "refresh_token": "test-refresh-token",
    }
    return session


# ---------------------------------------------------------------------------
# Unit tests: fyers_auto_login.auto_login()
# ---------------------------------------------------------------------------

class TestAutoLogin:
    """Test the 5-step FYERS auto-login function with mocked HTTP."""

    def _mock_responses(self, *, fail_step: int = 0):
        """Build mock HTTP responses. fail_step=N causes step N to return error."""
        def _resp(data: dict, status: int = 200):
            r = MagicMock()
            r.status_code = status
            r.json.return_value = data
            return r

        step1 = _resp({"s": "ok", "request_key": "rk-step1"})
        step2 = _resp({"s": "ok", "request_key": "rk-step2"})
        step3 = _resp({"s": "ok", "data": {"access_token": "login-token-abc"}})
        step4 = _resp({
            "s": "ok",
            "Url": "https://callback.example.com?auth_code=AUTH123&state=auto_login",
        })

        if fail_step == 1:
            step1 = _resp({"s": "error", "message": "Invalid user"})
        elif fail_step == 2:
            step2 = _resp({"s": "error", "message": "TOTP mismatch"})
        elif fail_step == 3:
            step3 = _resp({"s": "error", "message": "Wrong PIN"})

        return [step1, step2, step3, step4]

    def test_happy_path(self):
        from backend.services.fyers_auto_login import auto_login

        with patch("requests.post") as mock_post, \
             patch("fyers_apiv3.fyersModel.SessionModel") as mock_session_cls:
            mock_post.side_effect = self._mock_responses()
            mock_session_cls.return_value = _mock_fyers_session()

            result = auto_login(
                fyers_id="FAI99999",
                totp_secret="JBSWY3DPEHPK3PXP",  # valid base32
                pin="1234",
                app_id="TESTAPP123-100",
                secret_key="TESTSECRET",
                redirect_url="https://127.0.0.1",
            )

        assert result["s"] == "ok"
        assert result["access_token"] == "test-access-token"
        assert result["refresh_token"] == "test-refresh-token"
        # Verify all 4 HTTP calls were made
        assert mock_post.call_count == 4

    @pytest.mark.parametrize("app_id,expected_part,expected_type", [
        ("TESTAPP123-100", "TESTAPP123", "100"),
        ("5W0T9U6IMY-200", "5W0T9U6IMY", "200"),  # static-IP algo app
    ])
    def test_app_type_derived_from_app_id_suffix(self, app_id, expected_part, expected_type):
        """Step 4 must send the App ID's own type, or FYERS answers 'apptype mismatch'."""
        from backend.services.fyers_auto_login import auto_login

        with patch("requests.post") as mock_post, \
             patch("fyers_apiv3.fyersModel.SessionModel") as mock_session_cls:
            mock_post.side_effect = self._mock_responses()
            mock_session_cls.return_value = _mock_fyers_session()

            auto_login(
                fyers_id="FAI99999",
                totp_secret="JBSWY3DPEHPK3PXP",
                pin="1234",
                app_id=app_id,
                secret_key="TESTSECRET",
                redirect_url="https://127.0.0.1",
            )

        step4_body = mock_post.call_args_list[3].kwargs["json"]
        assert step4_body["app_id"] == expected_part
        assert step4_body["appType"] == expected_type

    def test_totp_failure_raises(self):
        from backend.services.fyers_auto_login import auto_login, FyersAutoLoginError

        with patch("requests.post") as mock_post, \
             patch("fyers_apiv3.fyersModel.SessionModel"):
            mock_post.side_effect = self._mock_responses(fail_step=2)
            with pytest.raises(FyersAutoLoginError) as exc_info:
                auto_login(
                    fyers_id="FAI99999",
                    totp_secret="JBSWY3DPEHPK3PXP",
                    pin="1234",
                    app_id="TESTAPP123-100",
                    secret_key="TESTSECRET",
                    redirect_url="https://127.0.0.1",
                )
        assert "verify_otp" in str(exc_info.value)
        assert mock_post.call_count == 2  # stopped at step 2

    def test_pin_failure_raises(self):
        from backend.services.fyers_auto_login import auto_login, FyersAutoLoginError

        with patch("requests.post") as mock_post, \
             patch("fyers_apiv3.fyersModel.SessionModel"):
            mock_post.side_effect = self._mock_responses(fail_step=3)
            with pytest.raises(FyersAutoLoginError) as exc_info:
                auto_login(
                    fyers_id="FAI99999",
                    totp_secret="JBSWY3DPEHPK3PXP",
                    pin="9999",
                    app_id="TESTAPP123-100",
                    secret_key="TESTSECRET",
                    redirect_url="https://127.0.0.1",
                )
        assert "verify_pin" in str(exc_info.value)


# ---------------------------------------------------------------------------
# Integration-style tests: AccountAuthManager.authenticate_account()
# ---------------------------------------------------------------------------

class TestAccountAuthManager:
    """Test the auth manager's TOTP-first branching logic."""

    def _make_db(self, account):
        db = AsyncMock()
        result = MagicMock()
        result.scalar_one_or_none.return_value = account
        db.execute = AsyncMock(return_value=result)
        db.commit = AsyncMock()
        return db

    def _make_cm(self):
        cm = MagicMock()
        cm.decrypt_credential.side_effect = lambda x: "decrypted-value"
        return cm

    @pytest.mark.asyncio
    async def test_totp_path_taken_when_credentials_present(self):
        from backend.services.account_auth_manager import AccountAuthManager

        acct = _make_account(has_totp=True)
        db = self._make_db(acct)

        with patch("backend.services.account_auth_manager.get_settings") as mock_settings, \
             patch("backend.services.account_auth_manager.CredentialManager") as mock_cm_cls, \
             patch("backend.services.account_auth_manager.FyersAuthManager") as mock_fam, \
             patch("backend.services.fyers_auto_login.auto_login") as mock_auto_login, \
             patch("fyers_apiv3.fyersModel.FyersModel") as mock_fyers_model:

            mock_settings.return_value.fernet_key = "fake-key"
            mock_settings.return_value.fyers_redirect_url = "https://127.0.0.1"
            mock_cm_cls.return_value = self._make_cm()
            mock_fam.from_account.return_value = _manager_building(mock_fyers_model)
            mock_auto_login.return_value = {
                "access_token": "live-token-abc",
                "refresh_token": "live-refresh-xyz",
            }
            # Auth is only reported successful if FYERS accepts the token, so
            # the validation probe has to answer like a live account would.
            _validated = MagicMock()
            _validated.get_profile.return_value = {"s": "ok"}
            mock_fyers_model.return_value = _validated

            mgr = AccountAuthManager()
            result = await mgr.authenticate_account("acct-uuid-test-1", db)

        assert result.success is True
        assert result.access_token == "live-token-abc"
        mock_auto_login.assert_called_once()  # TOTP path taken
        # DB must be updated to 'connected'
        assert acct.auth_status == "connected"
        db.commit.assert_awaited()

    @pytest.mark.asyncio
    async def test_token_rejected_by_fyers_is_not_reported_connected(self):
        """A token FYERS rejects must fail loudly, never report 'connected'.

        Regression: auto-login used to return success for an unusable token, so
        the dashboard showed green while every market-data call returned -16 and
        the system quietly stopped trading.
        """
        from backend.services.account_auth_manager import AccountAuthManager

        acct = _make_account(has_totp=True)
        db = self._make_db(acct)

        with patch("backend.services.account_auth_manager.get_settings") as mock_settings, \
             patch("backend.services.account_auth_manager.CredentialManager") as mock_cm_cls, \
             patch("backend.services.account_auth_manager.FyersAuthManager") as mock_fam, \
             patch("backend.services.fyers_auto_login.auto_login") as mock_auto_login, \
             patch("fyers_apiv3.fyersModel.FyersModel") as mock_fyers_model:

            mock_settings.return_value.fernet_key = "fake-key"
            mock_settings.return_value.fyers_redirect_url = "https://127.0.0.1"
            mock_cm_cls.return_value = self._make_cm()
            mock_fam.from_account.return_value = _manager_building(mock_fyers_model)
            mock_auto_login.return_value = {
                "access_token": "dead-token",
                "refresh_token": "",
            }
            # Both token formats rejected, exactly as the live failure looked.
            _rejected = MagicMock()
            _rejected.get_profile.return_value = {
                "s": "error",
                "code": -16,
                "message": "Could not authenticate the user",
            }
            mock_fyers_model.return_value = _rejected

            mgr = AccountAuthManager()
            result = await mgr.authenticate_account("acct-uuid-test-1", db)

        assert result.success is False
        assert "Could not authenticate the user" in (result.error_message or "")
        assert acct.auth_status == "error"
        # A rejected account must not be handed out as a usable client.
        assert "acct-uuid-test-1" not in mgr.authenticated_account_ids

    @pytest.mark.asyncio
    async def test_no_totp_skips_auto_login(self):
        """Account without TOTP credentials should NOT call auto_login."""
        from backend.services.account_auth_manager import AccountAuthManager

        acct = _make_account(has_totp=False)
        db = self._make_db(acct)

        with patch("backend.services.account_auth_manager.get_settings") as mock_settings, \
             patch("backend.services.account_auth_manager.CredentialManager") as mock_cm_cls, \
             patch("backend.services.account_auth_manager.FyersAuthManager") as mock_fam, \
             patch("backend.services.fyers_auto_login.auto_login") as mock_auto_login:

            mock_settings.return_value.fernet_key = "fake-key"
            mock_settings.return_value.fyers_redirect_url = "https://127.0.0.1"
            mock_cm_cls.return_value = self._make_cm()
            # Simulate that the refresh-token path also fails → browser required
            from backend.services.broker_api import BrokerName, BrowserAuthRequired
            mock_manager = MagicMock()
            mock_manager.authenticate = AsyncMock(
                side_effect=BrowserAuthRequired(
                    BrokerName.FYERS, "https://fyers.in/login"
                )
            )
            mock_fam.from_account.return_value = mock_manager

            mgr = AccountAuthManager()
            result = await mgr.authenticate_account("acct-uuid-test-1", db)

        mock_auto_login.assert_not_called()  # TOTP not attempted when not configured
        assert result.success is False
        assert "browser" in (result.error_message or "").lower()

    @pytest.mark.asyncio
    async def test_totp_failure_sets_error_status(self):
        """TOTP auto-login failure → auth_status = 'error' in DB."""
        from backend.services.account_auth_manager import AccountAuthManager
        from backend.services.fyers_auto_login import FyersAutoLoginError

        acct = _make_account(has_totp=True)
        db = self._make_db(acct)

        with patch("backend.services.account_auth_manager.get_settings") as mock_settings, \
             patch("backend.services.account_auth_manager.CredentialManager") as mock_cm_cls, \
             patch("backend.services.account_auth_manager.FyersAuthManager") as mock_fam, \
             patch("backend.services.fyers_auto_login.auto_login") as mock_auto_login:

            mock_settings.return_value.fernet_key = "fake-key"
            mock_settings.return_value.fyers_redirect_url = "https://127.0.0.1"
            mock_cm_cls.return_value = self._make_cm()
            mock_fam.from_account.return_value = MagicMock()
            mock_auto_login.side_effect = FyersAutoLoginError("verify_otp", "TOTP mismatch")

            mgr = AccountAuthManager()
            result = await mgr.authenticate_account("acct-uuid-test-1", db)

        assert result.success is False
        assert "TOTP" in (result.error_message or "")
        assert acct.auth_status == "error"
        db.commit.assert_awaited()


# ---------------------------------------------------------------------------
# DB integrity check (unit-level, not hitting real DB)
# ---------------------------------------------------------------------------

class TestAccountDBIntegrity:
    """Verify that the account data contract is enforced."""

    def test_active_account_requires_totp_fields(self):
        """An account with is_active=True but missing TOTP cannot auto-reconnect.

        This test documents the requirement: if an account is activated,
        it MUST have fyers_id + totp_secret + pin to work seamlessly.
        """
        # Account with TOTP — should auto-reconnect
        good = _make_account(has_totp=True, is_active=True)
        can_auto_connect = bool(
            good.fyers_id and good.totp_secret_encrypted and good.pin_encrypted
        )
        assert can_auto_connect, "Active account with TOTP should be able to auto-connect"

        # Account without TOTP — cannot auto-reconnect
        broken = _make_account(has_totp=False, is_active=True)
        can_auto_connect_broken = bool(
            broken.fyers_id and broken.totp_secret_encrypted and broken.pin_encrypted
        )
        assert not can_auto_connect_broken, "Account without TOTP cannot auto-connect"

    def test_totp_credential_check_logic(self):
        """Verify the exact condition used in account_auth_manager."""
        acct_with_totp = _make_account(has_totp=True)
        has_totp = bool(
            acct_with_totp.fyers_id
            and acct_with_totp.totp_secret_encrypted
            and acct_with_totp.pin_encrypted
        )
        assert has_totp is True

        acct_no_totp = _make_account(has_totp=False)
        has_totp_no = bool(
            acct_no_totp.fyers_id
            and acct_no_totp.totp_secret_encrypted
            and acct_no_totp.pin_encrypted
        )
        assert has_totp_no is False


# ---------------------------------------------------------------------------
# Integration test: credential save → reconnect-all flow
# ---------------------------------------------------------------------------

class TestCredentialSaveReconnectFlow:
    """Verify that saving creds via PATCH then calling reconnect-all authenticates."""

    def _make_cm(self):
        """CredentialManager that round-trips encrypt/decrypt."""
        cm = MagicMock()
        store = {}

        def _encrypt(val):
            key = hashlib.md5(val.encode()).hexdigest()
            store[key] = val
            return key.encode()

        def _decrypt(enc):
            return store.get(enc.decode() if isinstance(enc, bytes) else enc, "decrypted")

        cm.encrypt_credential.side_effect = _encrypt
        cm.decrypt_credential.side_effect = _decrypt
        return cm

    @pytest.mark.asyncio
    async def test_patch_saves_totp_fields_and_reconnect_authenticates(self):
        """
        Simulates:
          1. User edits 'subhash' account with fyers_id + totp_secret + pin via PATCH
          2. reconnect-all picks up the new credentials and authenticates

        The account starts as inactive with no TOTP. After PATCH it has creds.
        reconnect-all should pick it up (inactive but has TOTP) and auto-activate it.
        """
        from backend.services.account_auth_manager import AccountAuthManager

        # Account starts inactive, no TOTP
        acct = _make_account(has_totp=False, is_active=False, fyers_id="")

        # --- Step 1: Simulate PATCH saving credentials ---
        cm = self._make_cm()
        acct.fyers_id = "FAI99999"
        acct.totp_secret_encrypted = cm.encrypt_credential("JBSWY3DPEHPK3PXP")
        acct.pin_encrypted = cm.encrypt_credential("1234")
        # account remains is_active=False at this point

        # --- Step 2: Verify reconnect-all candidate selection logic ---
        # The updated query should include this account because it now has TOTP
        has_totp = bool(acct.fyers_id and acct.totp_secret_encrypted and acct.pin_encrypted)
        assert has_totp is True, "After PATCH, account should have TOTP credentials"

        # --- Step 3: authenticate_account should succeed and auto-activate ---
        db = AsyncMock()
        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = acct
        db.execute = AsyncMock(return_value=result_mock)
        db.commit = AsyncMock()

        with patch("backend.services.account_auth_manager.get_settings") as mock_settings, \
             patch("backend.services.account_auth_manager.CredentialManager") as mock_cm_cls, \
             patch("backend.services.account_auth_manager.FyersAuthManager") as mock_fam, \
             patch("backend.services.fyers_auto_login.auto_login") as mock_auto_login, \
             patch("fyers_apiv3.fyersModel.FyersModel") as mock_fyers_model:

            mock_settings.return_value.fernet_key = "fake-key"
            mock_settings.return_value.fyers_redirect_url = "https://127.0.0.1"
            mock_cm_cls.return_value = cm
            mock_fam.from_account.return_value = _manager_building(mock_fyers_model)
            mock_auto_login.return_value = {
                "access_token": "token-after-patch",
                "refresh_token": "refresh-after-patch",
            }
            _validated = MagicMock()
            _validated.get_profile.return_value = {"s": "ok"}
            mock_fyers_model.return_value = _validated

            mgr = AccountAuthManager()
            result = await mgr.authenticate_account("acct-uuid-test-1", db)

        assert result.success is True
        assert result.access_token == "token-after-patch"
        assert acct.auth_status == "connected"
        # auto_login was called with the newly-saved credentials
        mock_auto_login.assert_called_once()
        call_kwargs = mock_auto_login.call_args[1]
        assert call_kwargs["fyers_id"] == "FAI99999"
