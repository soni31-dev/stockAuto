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
    )
    resp3 = _safe_json(r3)
    if resp3.get("s") != "ok":
        raise FyersAutoLoginError("verify_pin", resp3.get("message", str(resp3)))
    login_token = resp3["data"]["access_token"]
    logger.info("FYERS auto-login step 3: PIN verified, got login token")

    # Step 4: Get auth code via OAuth
    logger.info("FYERS auto-login step 4: get auth_code")
    app_id_hash = hashlib.sha256(f"{app_id}:{secret_key}".encode()).hexdigest()
    r4 = requests.post(
        f"{FYERS_API}/token",
        json={
            "fyers_id": fyers_id,
            "app_id": app_id.split("-")[0],  # Just the app part without -100
            "redirect_uri": redirect_url,
            "appType": "100",
            "code_challenge": "",
            "state": "auto_login",
            "scope": "",
            "nonce": "",
            "response_type": "code",
            "create_cookie": True,
        },
        headers={"authorization": f"Bearer {login_token}"},
    )
    resp4 = _safe_json(r4)
    if resp4.get("s") != "ok":
        raise FyersAutoLoginError("get_auth_code", resp4.get("message", str(resp4)))

    auth_code = ""
    direct_access_token = None

    # Format 1: response contains a redirect URL with auth_code= query param
    if "auth_code=" in resp4.get("Url", ""):
        auth_code = urllib.parse.parse_qs(
            urllib.parse.urlparse(resp4["Url"]).query
        ).get("auth_code", [""])[0]
    # Format 2: explicit authorization_code field in data
    elif resp4.get("data", {}).get("authorization_code"):
        auth_code = resp4["data"]["authorization_code"]
    # Format 3: data.auth is a JWT. Decode claims to determine token type.
    # FYERS may return either (a) the actual access_token directly (implicit flow)
    # or (b) a short-lived auth code in JWT format. We log the claims to diagnose.
    elif resp4.get("data", {}).get("auth", "").startswith("eyJ"):
        jwt_token = resp4["data"]["auth"]
        try:
            import base64, json as _json
            _payload_b64 = jwt_token.split(".")[1]
            _payload_b64 += "=" * (-len(_payload_b64) % 4)
            _claims = _json.loads(base64.urlsafe_b64decode(_payload_b64))
            logger.info(
                "FYERS auto-login step 4: data.auth JWT claims: sub=%s exp=%s iat=%s",
                _claims.get("sub"), _claims.get("exp"), _claims.get("iat"),
            )
            # sub="access_token" or sub="trading_access_token" → direct use
            # sub="auth_code" or missing → needs step 5 exchange (use as auth_code)
            _sub = str(_claims.get("sub", "")).lower()
            if "access" in _sub:
                direct_access_token = jwt_token
                logger.info("FYERS auto-login step 4: JWT sub=%s → use as access_token", _sub)
            else:
                # Use as auth_code in step 5
                auth_code = jwt_token
                logger.info("FYERS auto-login step 4: JWT sub=%s → use as auth_code in step 5", _sub)
        except Exception as _e:
            logger.warning("FYERS auto-login step 4: could not decode JWT: %s — treating as access_token", _e)
            direct_access_token = jwt_token
    # Format 4: top-level code field (non-empty)
    elif resp4.get("code"):
        auth_code = resp4["code"]

    if direct_access_token:
        logger.info("FYERS auto-login complete: access_token from step 4 (no exchange needed)")
        return {"s": "ok", "access_token": direct_access_token, "refresh_token": ""}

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
        raise FyersAutoLoginError("generate_token", error_msg)

    logger.info("FYERS auto-login complete: got access_token")
    return token_response
