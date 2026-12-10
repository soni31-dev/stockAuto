"""
FYERS TOTP-based automated login.

Automates the full FYERS login flow without browser interaction:
1. Send login OTP request → get request_key
2. Verify TOTP code → get request_key
3. Verify PIN → get access_token
4. Use access_token to get auth_code via OAuth
5. Exchange auth_code for session access_token

Requires: FYERS client ID, TOTP secret, PIN, App ID, Secret Key
"""

import hashlib
import logging
import urllib.parse

import pyotp
import requests

logger = logging.getLogger(__name__)

FYERS_LOGIN_API = "https://api-t2.fyers.in/vagator/v2"
FYERS_API = "https://api-t1.fyers.in/api/v3"


class FyersAutoLoginError(Exception):
    """Raised when automated FYERS login fails."""

    def __init__(self, step: str, message: str):
        self.step = step
        super().__init__(f"Auto-login failed at {step}: {message}")


def _decode_jwt_claims(token: str) -> dict:
    """Best-effort decode of a JWT payload. Returns {} if it is not a JWT."""
    try:
        import base64
        import json as _json

        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return _json.loads(base64.urlsafe_b64decode(payload))
    except Exception:  # noqa: BLE001 — diagnostics only, never fatal
        return {}


def auto_login(
    fyers_id: str,
    totp_secret: str,
    pin: str,
    app_id: str,
    secret_key: str,
    redirect_url: str,
) -> dict:
    """
    Perform fully automated FYERS login using TOTP.

    Args:
        fyers_id: FYERS client ID (e.g. FAI46281)
        totp_secret: TOTP secret key for 2FA
        pin: 4-digit FYERS PIN
        app_id: FYERS App ID (e.g. 1HYMPWBQJV-100)
        secret_key: FYERS Secret Key
        redirect_url: OAuth redirect URL

    Returns:
        dict with access_token and refresh_token from FYERS

    Raises:
        FyersAutoLoginError: On any step failure
    """
    def _safe_json(r):
        try:
            return r.json()
        except Exception:
            raise FyersAutoLoginError(
                "json_parse",
                f"Non-JSON response (status {r.status_code}): {r.text[:200]}"
            )

    # Step 1: Send login OTP request
    logger.info("FYERS auto-login step 1: send_login_otp for %s", fyers_id)
    r1 = requests.post(
        f"{FYERS_LOGIN_API}/send_login_otp",
        json={"fy_id": fyers_id, "app_id": "2"},
        timeout=15,
    )
    resp1 = _safe_json(r1)
    if resp1.get("s") != "ok":
        raise FyersAutoLoginError("send_login_otp", resp1.get("message", str(resp1)))
    request_key = resp1["request_key"]
    logger.info("FYERS auto-login step 1: success, got request_key")

    # Step 2: Verify TOTP
    totp_code = pyotp.TOTP(totp_secret).now()
    logger.info("FYERS auto-login step 2: verify_otp with TOTP code")
    r2 = requests.post(
        f"{FYERS_LOGIN_API}/verify_otp",
        json={"request_key": request_key, "otp": totp_code},
        timeout=15,
    )
    resp2 = _safe_json(r2)
    if resp2.get("s") != "ok":
        raise FyersAutoLoginError("verify_otp", resp2.get("message", str(resp2)))
    request_key = resp2["request_key"]
    logger.info("FYERS auto-login step 2: TOTP verified")

    # Step 3: Verify PIN
    logger.info("FYERS auto-login step 3: verify_pin")
    r3 = requests.post(
        f"{FYERS_LOGIN_API}/verify_pin",
        json={
            "request_key": request_key,
            "identity_type": "pin",
            "identifier": pin,
        },
        timeout=15,
    )
    resp3 = _safe_json(r3)
    if resp3.get("s") != "ok":
        raise FyersAutoLoginError("verify_pin", resp3.get("message", str(resp3)))
    login_token = resp3["data"]["access_token"]
    logger.info("FYERS auto-login step 3: PIN verified, got login token")

    # Step 4: Get auth code via OAuth
    logger.info("FYERS auto-login step 4: get auth_code")
    app_id_hash = hashlib.sha256(f"{app_id}:{secret_key}".encode()).hexdigest()
    # The App ID suffix is the app type: "XXXX-100" (web app) or "XXXX-200"
    # (the static-IP app FYERS issues for algo order placement under the SEBI
    # retail-algo rules). FYERS rejects step 4 with "apptype mismatch" if the
    # appType sent here differs from the suffix, so derive it instead of
    # hardcoding "100".
    app_part, _, app_type = app_id.partition("-")
    app_type = app_type or "100"
    r4 = requests.post(
        f"{FYERS_API}/token",
        json={
            "fyers_id": fyers_id,
            "app_id": app_part,
            "redirect_uri": redirect_url,
            "appType": app_type,
            "code_challenge": "",
            "state": "auto_login",
            "scope": "",
            "nonce": "",
            "response_type": "code",
            "create_cookie": True,
        },
        headers={"authorization": f"Bearer {login_token}"},
        timeout=15,
    )
    resp4 = _safe_json(r4)
    if resp4.get("s") != "ok":
        raise FyersAutoLoginError("get_auth_code", resp4.get("message", str(resp4)))

    auth_code = ""

    # Format 1: response contains a redirect URL with auth_code= query param
    if "auth_code=" in resp4.get("Url", ""):
        auth_code = urllib.parse.parse_qs(
            urllib.parse.urlparse(resp4["Url"]).query
        ).get("auth_code", [""])[0]
    # Format 2: explicit authorization_code field in data
    elif resp4.get("data", {}).get("authorization_code"):
        auth_code = resp4["data"]["authorization_code"]
    # Format 3: data.auth is a JWT authorisation grant.
    #
    # Do NOT be fooled by its sub claim: FYERS issues this JWT with
    # sub="access_token" even though it is only a ~5-minute grant carrying an
    # at_hash (an OpenID ID-token marker) and the app's permission scopes. Used
    # directly as a bearer token every FYERS endpoint rejects it with -16
    # "Could not authenticate the user", which is silent — the scheduler keeps
    # running and simply never sees any market data. It must go through the
    # step-5 exchange to become a real trading token.
    elif resp4.get("data", {}).get("auth", "").startswith("eyJ"):
        jwt_token = resp4["data"]["auth"]
        auth_code = jwt_token
        _claims = _decode_jwt_claims(jwt_token)
        logger.info(
            "FYERS auto-login step 4: grant JWT sub=%s lifetime=%ss permissions=%s",
            _claims.get("sub"),
            (_claims.get("exp", 0) - _claims.get("iat", 0)) or "unknown",
            resp4.get("data", {}).get("permissions"),
        )
    # Format 4: top-level code field (non-empty)
    elif resp4.get("code"):
        auth_code = resp4["code"]

    if not auth_code:
        raise FyersAutoLoginError(
            "get_auth_code", f"No auth_code in response: {resp4}"
        )
    logger.info("FYERS auto-login step 4: got auth_code")

    # Step 5: Exchange auth code for access token
    logger.info("FYERS auto-login step 5: exchange auth_code for access_token")
    from fyers_apiv3 import fyersModel

    session = fyersModel.SessionModel(
        client_id=app_id,
        secret_key=secret_key,
        redirect_uri=redirect_url,
        response_type="code",
        grant_type="authorization_code",
    )
    session.set_token(auth_code)
    token_response = session.generate_token()

    if not isinstance(token_response, dict) or token_response.get("s") != "ok":
        error_msg = (
            token_response.get("message", "Unknown error")
            if isinstance(token_response, dict)
            else str(token_response)
        )
        # -437 means FYERS would not turn the grant into a token. In practice
        # that is the app not having been consented to for this account: the
        # TOTP flow can log in, but only a one-time browser authorisation can
        # approve the app's permission scopes. Say so instead of failing blank.
        if "invalid auth code" in error_msg.lower() or "-437" in error_msg:
            raise FyersAutoLoginError(
                "generate_token",
                f"{error_msg} — FYERS refused to exchange the grant. This "
                f"usually means app {app_id} has not been authorised for this "
                f"account yet. Connect once via the browser OAuth flow "
                f"(Accounts → Connect), after which TOTP auto-login works.",
            )
        raise FyersAutoLoginError("generate_token", error_msg)

    logger.info("FYERS auto-login complete: got access_token")
    return token_response
