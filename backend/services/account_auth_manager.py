"""Multi-account FYERS authentication orchestrator.

Manages independent authentication for up to 5 FYERS broker accounts.
Each account authenticates independently — one failure does NOT block others.
"""

import asyncio
import logging
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import get_settings
from backend.models.account import Account
from backend.services.broker_api import (
    AuthenticationError,
    AuthResult,
    BrokerName,
    BrowserAuthRequired,
)
from backend.services.fyers_client import FyersAuthManager
from backend.utils.encryption import CredentialManager

logger = logging.getLogger(__name__)


class AccountAuthManager:
    """Manages FYERS authentication across multiple accounts."""

    def __init__(self):
        self._managers: dict[str, FyersAuthManager] = {}

    @property
    def authenticated_account_ids(self) -> list[str]:
        """Return list of account IDs that have authenticated managers."""
        return list(self._managers.keys())

    async def authenticate_account(
        self, account_id: str, db: AsyncSession
    ) -> AuthResult:
        """Authenticate a single account. Updates DB auth_status.

        A failure is alerted: an account that can't log in can't protect or
        close its positions.
        """
        result = await self._authenticate_account(account_id, db)
        if not result.success:
            from backend.services.critical_alert import send_critical_alert
            await send_critical_alert(
                f"auth-failed:{account_id}",
                f"FYERS login FAILED for account {account_id}: "
                f"{str(result.error_message)[:200]}. It can't place, protect or close "
                f"orders until it logs in.")
        return result

    async def _authenticate_account(
        self, account_id: str, db: AsyncSession
    ) -> AuthResult:
        result = await db.execute(
            select(Account).where(Account.id == account_id)
        )
        account = result.scalar_one_or_none()
        if not account:
            return AuthResult(
                success=False,
                error_message=f"Account not found: {account_id}",
                broker=BrokerName.FYERS,
            )

        settings = get_settings()
        cm = CredentialManager(settings.fernet_key)

        try:
            manager = FyersAuthManager.from_account(
                account, cm, redirect_url=settings.fyers_redirect_url
            )
        except Exception as e:
            account.auth_status = "error"
            await db.commit()
            return AuthResult(
                success=False,
                error_message=f"Credential error: {e}",
                broker=BrokerName.FYERS,
            )

        # If TOTP is configured, skip refresh token and go straight to TOTP
        has_totp = bool(account.fyers_id and account.totp_secret_encrypted and account.pin_encrypted)
        if has_totp:
            logger.info("TOTP configured for %s, using auto-login", account.account_name)
            try:
                from backend.services.fyers_auto_login import auto_login
                from datetime import datetime as dt, timezone as tz

                totp_secret = cm.decrypt_credential(account.totp_secret_encrypted)
                pin = cm.decrypt_credential(account.pin_encrypted)
                secret_key = cm.decrypt_credential(account.api_secret_encrypted)

                token_response = auto_login(
                    fyers_id=account.fyers_id,
                    totp_secret=totp_secret,
                    pin=pin,
                    app_id=account.fyers_app_id,
                    secret_key=secret_key,
                    redirect_url=settings.fyers_redirect_url,
                )

                access_token = token_response.get("access_token")
                refresh_token = token_response.get("refresh_token")

                manager._access_token = access_token
                manager._token_timestamp = dt.now(tz.utc)
                if refresh_token:
                    manager._refresh_token = refresh_token

                from fyers_apiv3 import fyersModel as fm
                # FYERS SDK v3 expects "{app_id}:{access_token}".
                # For implicit-flow JWTs (data.auth path), also try prefixed format.
                fyers_token = f"{account.fyers_app_id}:{access_token}"
                manager._fyers_model = fm.FyersModel(
                    client_id=account.fyers_app_id,
                    is_async=False,
                    token=fyers_token,
                    log_path="",
                )
                # Validate the token against FYERS before reporting success.
                # This check is authoritative: a token that FYERS rejects must
                # never be recorded as "connected". Reporting success for a dead
                # token hides the failure completely — the scheduler keeps
                # running, every market-data call returns -16, and the system
                # silently stops trading while the dashboard shows green.
                validation_error = None
                try:
                    _profile = manager._fyers_model.get_profile()
                    if _profile.get("s") != "ok":
                        # Try without prefix (some FYERS app types use bare JWT)
                        logger.warning(
                            "FYERS token with prefix failed (%s), trying bare JWT",
                            _profile.get("message", "unknown")
                        )
                        manager._fyers_model = fm.FyersModel(
                            client_id=account.fyers_app_id,
                            is_async=False,
                            token=access_token,
                            log_path="",
                        )
                        _profile2 = manager._fyers_model.get_profile()
                        if _profile2.get("s") != "ok":
                            validation_error = str(
                                _profile2.get("message") or _profile2
                            )
                            logger.error(
                                "Both token formats rejected by FYERS for %s: %s",
                                account.account_name, _profile2,
                            )
                        else:
                            logger.info(
                                "FYERS bare JWT works for %s (app may use implicit flow)",
                                account.account_name
                            )
                    else:
                        logger.info("FYERS prefixed token validated for %s", account.account_name)
                except Exception as _ve:  # noqa: BLE001 — network/SDK failure
                    validation_error = f"validation call failed: {_ve}"
                    logger.error(
                        "FYERS token validation errored for %s: %s",
                        account.account_name, _ve,
                    )

                if validation_error:
                    manager._fyers_model = None
                    account.auth_status = "error"
                    await db.commit()
                    return AuthResult(
                        success=False,
                        error_message=(
                            f"FYERS rejected the access token: {validation_error}"
                        ),
                        broker=BrokerName.FYERS,
                    )

                self._managers[account_id] = manager
                account.auth_status = "connected"
                await db.commit()

                logger.info("TOTP auto-login successful for %s", account.account_name)
                return AuthResult(
                    success=True,
                    access_token=access_token,
                    broker=BrokerName.FYERS,
                    attempts=1,
                )
            except Exception as e:
                logger.error("TOTP auto-login failed for %s: %s", account.account_name, e)
                account.auth_status = "error"
                await db.commit()
                return AuthResult(
                    success=False,
                    error_message=f"TOTP auto-login failed: {e}",
                    broker=BrokerName.FYERS,
                )

        try:
            auth_result = await manager.authenticate(account_id=account_id)

            # Success — store manager
            self._managers[account_id] = manager
            account.auth_status = "connected"

            # Persist refresh token if available
            if manager._refresh_token:
                account.refresh_token_encrypted = cm.encrypt_credential(
                    manager._refresh_token
                )

            await db.commit()
            logger.info(
                "Account authenticated: %s (id=%s)",
                account.account_name,
                account_id,
            )
            return auth_result

        except BrowserAuthRequired as e:
            # Try TOTP auto-login if configured
            if account.fyers_id and account.totp_secret_encrypted and account.pin_encrypted:
                logger.info(
                    "Attempting TOTP auto-login for %s", account.account_name
                )
                try:
                    from backend.services.fyers_auto_login import auto_login

                    totp_secret = cm.decrypt_credential(account.totp_secret_encrypted)
                    pin = cm.decrypt_credential(account.pin_encrypted)
                    secret_key = cm.decrypt_credential(account.api_secret_encrypted)

                    token_response = auto_login(
                        fyers_id=account.fyers_id,
                        totp_secret=totp_secret,
                        pin=pin,
                        app_id=account.fyers_app_id,
                        secret_key=secret_key,
                        redirect_url=settings.fyers_redirect_url,
                    )

                    # Store tokens via the manager
                    access_token = token_response.get("access_token")
                    refresh_token = token_response.get("refresh_token")

                    manager._access_token = access_token
                    manager._token_timestamp = __import__("datetime").datetime.now(
                        __import__("datetime").timezone.utc
                    )
                    if refresh_token:
                        manager._refresh_token = refresh_token
                        account.refresh_token_encrypted = cm.encrypt_credential(refresh_token)

                    from fyers_apiv3 import fyersModel as fm
                    manager._fyers_model = fm.FyersModel(
                        client_id=account.fyers_app_id,
                        is_async=False,
                        token=access_token,
                        log_path="",
                    )

                    self._managers[account_id] = manager
                    account.auth_status = "connected"
                    await db.commit()

                    logger.info(
                        "TOTP auto-login successful for %s", account.account_name
                    )
                    return AuthResult(
                        success=True,
                        access_token=access_token,
                        broker=BrokerName.FYERS,
                        attempts=1,
                    )
                except Exception as auto_err:
                    logger.error(
                        "TOTP auto-login failed for %s: %s",
                        account.account_name,
                        auto_err,
                    )
                    # Fall through to browser auth

            await db.commit()
            return AuthResult(
                success=False,
                error_message="Browser authentication required",
                auth_url=e.auth_url,
                broker=BrokerName.FYERS,
            )

        except AuthenticationError as e:
            # Refresh token failed — try TOTP auto-login if configured
            if account.fyers_id and account.totp_secret_encrypted and account.pin_encrypted:
                logger.info(
                    "Refresh token failed, attempting TOTP auto-login for %s",
                    account.account_name,
                )
                try:
                    from backend.services.fyers_auto_login import auto_login
                    from datetime import datetime as dt, timezone as tz

                    totp_secret = cm.decrypt_credential(account.totp_secret_encrypted)
                    pin = cm.decrypt_credential(account.pin_encrypted)
                    secret_key = cm.decrypt_credential(account.api_secret_encrypted)

                    token_response = auto_login(
                        fyers_id=account.fyers_id,
                        totp_secret=totp_secret,
                        pin=pin,
                        app_id=account.fyers_app_id,
                        secret_key=secret_key,
                        redirect_url=settings.fyers_redirect_url,
                    )

                    access_token = token_response.get("access_token")
                    refresh_token = token_response.get("refresh_token")

                    manager._access_token = access_token
                    manager._token_timestamp = dt.now(tz.utc)
                    if refresh_token:
                        manager._refresh_token = refresh_token
                        account.refresh_token_encrypted = cm.encrypt_credential(refresh_token)

                    from fyers_apiv3 import fyersModel as fm
                    manager._fyers_model = fm.FyersModel(
                        client_id=account.fyers_app_id,
                        is_async=False,
                        token=access_token,
                        log_path="",
                    )

                    self._managers[account_id] = manager
                    account.auth_status = "connected"
                    await db.commit()

                    logger.info(
                        "TOTP auto-login successful for %s (after refresh failure)",
                        account.account_name,
                    )
                    return AuthResult(
                        success=True,
                        access_token=access_token,
                        broker=BrokerName.FYERS,
                        attempts=1,
                    )
                except Exception as auto_err:
                    logger.error(
                        "TOTP auto-login also failed for %s: %s",
                        account.account_name,
                        auto_err,
                    )

            account.auth_status = "error"
            await db.commit()
            logger.error(
                "Auth failed for %s: %s", account.account_name, e
            )
            # Send Telegram alert for auth failure
            await self._send_auth_failure_alert(
                account.account_name, str(e)
            )
            return AuthResult(
                success=False,
                error_message=str(e),
                broker=BrokerName.FYERS,
            )

    async def authenticate_all_active(
        self, db: AsyncSession
    ) -> dict[str, AuthResult]:
        """Authenticate all active accounts in parallel.

        Each account gets its own DB session to avoid concurrent access on a
        single AsyncSession (which is not safe for parallel ``gather`` use).
        The caller's ``db`` is only used for the initial account query.
        """
        result = await db.execute(
            select(Account).where(Account.is_active == True)
        )
        accounts = result.scalars().all()

        if not accounts:
            return {}

        tasks = [self._safe_authenticate(a) for a in accounts]
        results = await asyncio.gather(*tasks)

        return dict(results)

    async def _safe_authenticate(
        self, account: Account,
    ) -> tuple[str, AuthResult]:
        """Wrapper that catches all exceptions per-account (error isolation).

        Creates its own DB session so parallel tasks never share one.
        """
        from backend.database import get_async_session

        try:
            async with get_async_session() as session:
                auth_result = await self.authenticate_account(str(account.id), session)
                return (str(account.id), auth_result)
        except Exception as e:
            logger.error(
                "Auth error for account %s: %s", account.account_name, e
            )
            try:
                async with get_async_session() as err_session:
                    from sqlalchemy import update
                    await err_session.execute(
                        update(Account)
                        .where(Account.id == account.id)
                        .values(auth_status="error")
                    )
                    await err_session.commit()
            except Exception:
                pass
            return (
                str(account.id),
                AuthResult(
                    success=False,
                    error_message=str(e),
                    broker=BrokerName.FYERS,
                ),
            )

    def get_access_token(self, account_id: str) -> Optional[str]:
        """Get access token for account. Returns None if not authenticated."""
        manager = self._managers.get(account_id)
        if manager and manager.is_authenticated():
            return manager.get_access_token()
        return None

    async def _send_auth_failure_alert(
        self, account_name: str, error_message: str
    ) -> None:
        """Send Telegram alert for auth failure. Silently fails if notification not configured."""
        try:
            settings = get_settings()
            if not settings.telegram_bot_token or not settings.telegram_chat_id:
                logger.debug("Telegram not configured, skipping auth failure alert")
                return
            from backend.services.notification import TelegramAlerter

            alerter = TelegramAlerter(
                settings.telegram_bot_token, settings.telegram_chat_id
            )
            await alerter.send_alert(
                f"Auth failed for {account_name}: {error_message}"
            )
        except Exception as e:
            logger.warning("Failed to send auth failure alert: %s", e)

    def is_authenticated(self, account_id: str) -> bool:
        """Check if account is currently authenticated."""
        manager = self._managers.get(account_id)
        return manager.is_authenticated() if manager else False

    async def disconnect_account(
        self, account_id: str, db: AsyncSession
    ) -> None:
        """Disconnect account: clear tokens, update DB status."""
        self._managers.pop(account_id, None)

        result = await db.execute(
            select(Account).where(Account.id == account_id)
        )
        account = result.scalar_one_or_none()
        if account:
            account.auth_status = "disconnected"
            account.refresh_token_encrypted = ""
            await db.commit()
            logger.info(
                "Account disconnected: %s (id=%s)",
                account.account_name,
                account_id,
            )

    async def authenticate_with_auth_code(
        self, account_id: str, auth_code: str, db: AsyncSession
    ) -> AuthResult:
        """Complete OAuth flow with auth code from browser redirect."""
        result = await db.execute(
            select(Account).where(Account.id == account_id)
        )
        account = result.scalar_one_or_none()
        if not account:
            return AuthResult(
                success=False,
                error_message=f"Account not found: {account_id}",
                broker=BrokerName.FYERS,
            )

        settings = get_settings()
        cm = CredentialManager(settings.fernet_key)

        try:
            manager = FyersAuthManager.from_account(
                account, cm, redirect_url=settings.fyers_redirect_url
            )
        except Exception as e:
            return AuthResult(
                success=False,
                error_message=f"Credential error: {e}",
                broker=BrokerName.FYERS,
            )

        try:
            auth_result = await manager.authenticate_with_auth_code(auth_code)

            self._managers[account_id] = manager
            account.auth_status = "connected"

            # Store refresh token for future automated auth
            if manager._refresh_token:
                account.refresh_token_encrypted = cm.encrypt_credential(
                    manager._refresh_token
                )

            await db.commit()
            logger.info(
                "Account authenticated via auth code: %s (id=%s)",
                account.account_name,
                account_id,
            )
            return auth_result

        except AuthenticationError as e:
            account.auth_status = "error"
            await db.commit()
            return AuthResult(
                success=False,
                error_message=str(e),
                broker=BrokerName.FYERS,
            )


# Singleton instance
_account_auth_manager: Optional[AccountAuthManager] = None


def get_account_auth_manager() -> AccountAuthManager:
    """Get or create the singleton AccountAuthManager instance."""
    global _account_auth_manager
    if _account_auth_manager is None:
        _account_auth_manager = AccountAuthManager()
    return _account_auth_manager
