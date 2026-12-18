"""Guards that keep the test suite away from real credentials and databases."""

from urllib.parse import urlsplit

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
TEST_DB_SUFFIX = "_test"


class UnsafeTestEnvironment(Exception):
    pass


def check_safe(env: dict) -> None:
    """Raise if ``env`` points at anything but a local test database."""
    if env.get("ENVIRONMENT", "").lower() == "production":
        raise UnsafeTestEnvironment("ENVIRONMENT=production")
    if env.get("DB_HOST") not in LOCAL_HOSTS:
        raise UnsafeTestEnvironment(f"DB_HOST={env.get('DB_HOST')!r} is not localhost")
    if not (env.get("DB_NAME") or "").endswith(TEST_DB_SUFFIX):
        raise UnsafeTestEnvironment(
            f"DB_NAME={env.get('DB_NAME')!r} does not end in {TEST_DB_SUFFIX!r}")
    for secret in ("FYERS_SECRET_KEY", "ZERODHA_API_SECRET", "TELEGRAM_BOT_TOKEN",
                   "DISCORD_WEBHOOK_URL"):
        if env.get(secret):
            raise UnsafeTestEnvironment(f"{secret} is set")


def env_from_url(url: str) -> dict:
    """DB_* settings from a postgresql:// URL."""
    u = urlsplit(url)
    return {
        "DB_HOST": u.hostname or "", "DB_PORT": str(u.port or 5432),
        "DB_NAME": u.path.lstrip("/"), "DB_USER": u.username or "",
        "DB_PASSWORD": u.password or "",
    }
