"""FII/DII data scraper for NSE institutional flow data.

Story 8.1: NSE FII/DII Data Scraper.

Fetches daily FII (Foreign Institutional Investor) and DII (Domestic
Institutional Investor) net buy/sell data from NSE. Uses a two-step
session approach: first obtains cookies from nseindia.com, then
fetches the API endpoint with those cookies.

Contains:
- FIIDIIScraperConfig: Frozen dataclass for scraper configuration
- FIIDIIResult: Frozen dataclass for scraper results
- FIIDIIScraper: Engine class that fetches and parses NSE data
- format_fii_dii_alert: Formats success alert message
- format_consecutive_failure_alert: Formats consecutive failure warning
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import aiohttp
from tenacity import (
    RetryError,
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

logger = logging.getLogger(__name__)

# Module-level defaults
_DEFAULT_ENABLED = True
_DEFAULT_FETCH_TIME = "19:00"
_DEFAULT_TIMEOUT_SECONDS = 30
_DEFAULT_RETRY_ATTEMPTS = 3
_DEFAULT_DATA_SOURCE_URL = "https://www.nseindia.com/api/fiidiiTradeReact"

# DB parameter names → class field names
_FII_DB_PARAM_MAP: dict[str, str] = {
    "fii_scraper_enabled": "enabled",
    "fii_scraper_time": "fetch_time",
    "fii_scraper_timeout_seconds": "timeout_seconds",
    "fii_scraper_retry_attempts": "retry_attempts",
    "fii_scraper_data_source_url": "data_source_url",
}

# NSE requires browser-like headers
_NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Referer": "https://www.nseindia.com/reports/fii-dii",
}


@dataclass(frozen=True)
class FIIDIIScraperConfig:
    """Immutable configuration for FII/DII data scraper."""

    enabled: bool = _DEFAULT_ENABLED
    fetch_time: str = _DEFAULT_FETCH_TIME
    timeout_seconds: int = _DEFAULT_TIMEOUT_SECONDS
    retry_attempts: int = _DEFAULT_RETRY_ATTEMPTS
    data_source_url: str = _DEFAULT_DATA_SOURCE_URL

    @classmethod
    def defaults(cls) -> "FIIDIIScraperConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "FIIDIIScraperConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'fii_dii'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load FII/DII scraper config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        enabled = _DEFAULT_ENABLED
        fetch_time = _DEFAULT_FETCH_TIME
        timeout_seconds = _DEFAULT_TIMEOUT_SECONDS
        retry_attempts = _DEFAULT_RETRY_ATTEMPTS
        data_source_url = _DEFAULT_DATA_SOURCE_URL

        for row in result:
            field = _FII_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "enabled":
                    enabled = row.parameter_value.lower() in ("true", "1", "yes")
                elif field == "fetch_time":
                    fetch_time = str(row.parameter_value)
                elif field == "timeout_seconds":
                    timeout_seconds = int(row.parameter_value)
                elif field == "retry_attempts":
                    retry_attempts = int(row.parameter_value)
                elif field == "data_source_url":
                    data_source_url = str(row.parameter_value)
            except (ValueError, TypeError) as exc:
                logger.warning(
                    "Invalid FII/DII config value for %s: %s, using default",
                    row.parameter_name, exc,
                )

        return cls(
            enabled=enabled,
            fetch_time=fetch_time,
            timeout_seconds=timeout_seconds,
            retry_attempts=retry_attempts,
            data_source_url=data_source_url,
        )


@dataclass(frozen=True)
class FIIDIIResult:
    """Immutable result from FII/DII data fetch."""

    data_date: date
    fii_buy_cr: Decimal | None
    fii_sell_cr: Decimal | None
    fii_net_cr: Decimal | None
    dii_buy_cr: Decimal | None
    dii_sell_cr: Decimal | None
    dii_net_cr: Decimal | None
    success: bool
    error_reason: str | None
    data_source: str


class FIIDIIScraper:
    """Engine that fetches FII/DII data from NSE.

    Pure engine pattern: does NOT interact with DB or send alerts.
    Returns FIIDIIResult for the caller to handle.
    """

    def __init__(self, config: FIIDIIScraperConfig) -> None:
        self.config = config

    async def fetch_fii_dii(self, target_date: date) -> FIIDIIResult:
        """Fetch FII/DII data for the given date.

        Uses two-step NSE session: first GET to nseindia.com for cookies,
        then GET to the API endpoint. Retries on transient failures.
        """
        try:
            timeout = aiohttp.ClientTimeout(total=self.config.timeout_seconds)
            async with aiohttp.ClientSession(
                headers=_NSE_HEADERS, timeout=timeout
            ) as session:
                data = await self._fetch_with_retry(session)
                return self._parse_response(data, target_date)
        except RetryError as exc:
            last_exc = exc.last_attempt.exception() if exc.last_attempt else exc
            error_msg = f"All {self.config.retry_attempts} retry attempts exhausted: {last_exc}"
            logger.error("FII/DII fetch failed after retries: %s", error_msg)
            return FIIDIIResult(
                data_date=target_date,
                fii_buy_cr=None, fii_sell_cr=None, fii_net_cr=None,
                dii_buy_cr=None, dii_sell_cr=None, dii_net_cr=None,
                success=False, error_reason=error_msg, data_source="nse_api",
            )
        except Exception as exc:
            error_msg = f"FII/DII fetch failed: {exc}"
            logger.error(error_msg, exc_info=True)
            return FIIDIIResult(
                data_date=target_date,
                fii_buy_cr=None, fii_sell_cr=None, fii_net_cr=None,
                dii_buy_cr=None, dii_sell_cr=None, dii_net_cr=None,
                success=False, error_reason=error_msg, data_source="nse_api",
            )

    async def _fetch_with_retry(self, session: aiohttp.ClientSession) -> list[dict]:
        """Fetch with tenacity retry, built dynamically from config."""

        @retry(
            retry=retry_if_exception_type((aiohttp.ClientError, asyncio.TimeoutError)),
            stop=stop_after_attempt(self.config.retry_attempts),
            wait=wait_exponential(multiplier=2, min=2, max=30),
            before_sleep=before_sleep_log(logger, logging.INFO),
        )
        async def _do_fetch() -> list[dict]:
            # Step 1: Prime the session with NSE's cookies.
            #
            # NSE's bot protection answers 403 to this request from datacenter
            # IPs, but it still issues the Set-Cookie headers the API needs.
            # Treating a non-200 here as fatal aborted every run before the API
            # was ever tried — which is why no FII/DII data was ever collected.
            # The API response below is the only status that actually matters.
            async with session.get("https://www.nseindia.com/") as resp:
                if resp.status != 200:
                    logger.debug(
                        "NSE homepage returned %s (cookies still set) — "
                        "continuing to API",
                        resp.status,
                    )

            # Step 2: Fetch API data with cookies
            async with session.get(self.config.data_source_url) as resp:
                if resp.status != 200:
                    raise aiohttp.ClientError(
                        f"NSE API returned status {resp.status}"
                    )
                return await resp.json(content_type=None)

        return await _do_fetch()

    def _parse_response(self, data: list[dict], target_date: date) -> FIIDIIResult:
        """Parse NSE JSON response into FIIDIIResult."""
        if not isinstance(data, list):
            return FIIDIIResult(
                data_date=target_date,
                fii_buy_cr=None, fii_sell_cr=None, fii_net_cr=None,
                dii_buy_cr=None, dii_sell_cr=None, dii_net_cr=None,
                success=False,
                error_reason=f"Unexpected response format: expected list, got {type(data).__name__}",
                data_source="nse_api",
            )

        fii_data = None
        dii_data = None

        for entry in data:
            category = entry.get("category", "").upper()
            if "FII" in category:
                fii_data = entry
            elif "DII" in category:
                dii_data = entry

        if fii_data is None or dii_data is None:
            missing = []
            if fii_data is None:
                missing.append("FII")
            if dii_data is None:
                missing.append("DII")
            return FIIDIIResult(
                data_date=target_date,
                fii_buy_cr=None, fii_sell_cr=None, fii_net_cr=None,
                dii_buy_cr=None, dii_sell_cr=None, dii_net_cr=None,
                success=False,
                error_reason=f"Missing {', '.join(missing)} data in response",
                data_source="nse_api",
            )

        # Use the trading date NSE reports, not the day we happened to run.
        # The scrape runs daily (weekends too); stamping target_date saved
        # Friday's figures again as Saturday's and Sunday's rows, which then
        # counted as extra days in the FII/DII bias lookback.
        data_date = _parse_nse_date(fii_data.get("date")) or target_date

        try:
            return FIIDIIResult(
                data_date=data_date,
                fii_buy_cr=Decimal(str(fii_data["buyValue"])),
                fii_sell_cr=Decimal(str(fii_data["sellValue"])),
                fii_net_cr=Decimal(str(fii_data["netValue"])),
                dii_buy_cr=Decimal(str(dii_data["buyValue"])),
                dii_sell_cr=Decimal(str(dii_data["sellValue"])),
                dii_net_cr=Decimal(str(dii_data["netValue"])),
                success=True,
                error_reason=None,
                data_source="nse_api",
            )
        except (KeyError, InvalidOperation) as exc:
            return FIIDIIResult(
                data_date=target_date,
                fii_buy_cr=None, fii_sell_cr=None, fii_net_cr=None,
                dii_buy_cr=None, dii_sell_cr=None, dii_net_cr=None,
                success=False,
                error_reason=f"Failed to parse response values: {exc}",
                data_source="nse_api",
            )


def _parse_nse_date(value) -> date | None:
    """Parse NSE's "11-Mar-2026" date format; None if absent or malformed."""
    if not value:
        return None
    try:
        return datetime.strptime(str(value).strip(), "%d-%b-%Y").date()
    except ValueError:
        logger.warning("Unrecognised NSE FII/DII date %r — using run date", value)
        return None


def format_fii_dii_alert(result: FIIDIIResult) -> str:
    """Format a success alert for FII/DII data.

    Format: "Institutional Flow — {date}\nFII: {sign}{net} Cr\nDII: {sign}{net} Cr\nNet: {sign}{total} Cr"

    Raises ValueError if result has None net values (i.e. failed result).
    """
    if result.fii_net_cr is None or result.dii_net_cr is None:
        raise ValueError("Cannot format alert for result with None net values")
    date_str = result.data_date.strftime("%d-%b-%Y")
    fii_sign = "+" if result.fii_net_cr >= 0 else ""
    dii_sign = "+" if result.dii_net_cr >= 0 else ""
    net_total = result.fii_net_cr + result.dii_net_cr
    net_sign = "+" if net_total >= 0 else ""

    return (
        f"\U0001f4b0 Institutional Flow \u2014 {date_str}\n"
        f"\n"
        f"FII: {fii_sign}{result.fii_net_cr} Cr\n"
        f"DII: {dii_sign}{result.dii_net_cr} Cr\n"
        f"Net: {net_sign}{net_total} Cr"
    )


def format_consecutive_failure_alert(days: int) -> str:
    """Format a warning alert for consecutive days without FII/DII data."""
    return (
        f"\u26a0\ufe0f FII/DII data unavailable for {days} consecutive days.\n"
        f"Manual entry may be needed via Dashboard."
    )
