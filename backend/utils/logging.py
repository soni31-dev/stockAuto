"""
Structured JSON logging configuration for the Stock Automation Trading System.

Provides:
- CustomJsonFormatter: JSON log formatter with trading-specific fields
- CredentialMaskingFilter: Masks sensitive data (API keys, tokens, passwords) in logs
- setup_logging(): Configures root logger with rotating file handler and console output
"""

import logging
import logging.handlers
import os
import re
from datetime import datetime, timezone


from pythonjsonlogger import jsonlogger


# Patterns that indicate credential-like data in key=value format.
# Only compound terms are matched to avoid false positives on bare "token" or "secret".
# Only = and : separators are matched; "is" is excluded to avoid false positives
# like "access token is valid" or "password is required".
_CREDENTIAL_KEY_PATTERNS = re.compile(
    r"(api[_ ]?key|secret[_ ]?key|access[_ ]?token|fernet[_ ]?key|jwt[_ ]?secret|password|db[_ ]?password)"
    r"(\s*[=:]\s*)(\S+)",
    re.IGNORECASE,
)

# Standalone long alphanumeric strings that look like tokens/keys (16+ chars)
_TOKEN_PATTERN = re.compile(
    r"(eyJ[A-Za-z0-9_-]+\.[\w-]+(?:\.[\w-]+)?)"  # JWT tokens
)

# Extra fields on log records that may contain credentials
_SENSITIVE_FIELD_NAMES = frozenset(
    {
        "api_key",
        "secret_key",
        "access_token",
        "password",
        "token",
        "secret",
        "fernet_key",
        "jwt_secret",
        "authorization",
    }
)


def _mask_value(value: str) -> str:
    """Mask a credential value, showing only last 4 characters."""
    if len(value) <= 4:
        return "****"
    return f"****{value[-4:]}"


class CustomJsonFormatter(jsonlogger.JsonFormatter):
    """Custom JSON formatter with trading-specific fields."""

    def add_fields(self, log_record, record, message_dict):
        super().add_fields(log_record, record, message_dict)
        log_record["timestamp"] = datetime.now(timezone.utc).isoformat()
        log_record["level"] = record.levelname
        log_record["component"] = record.name
        if hasattr(record, "trade_id"):
            log_record["trade_id"] = record.trade_id
        if hasattr(record, "symbol"):
            log_record["symbol"] = record.symbol
        if hasattr(record, "timeframe"):
            log_record["timeframe"] = record.timeframe


class CredentialMaskingFilter(logging.Filter):
    """Filter that masks credential-like data in log messages and extra fields."""

    def filter(self, record: logging.LogRecord) -> bool:
        # Format the message first (resolve %s args), then mask the result.
        # This prevents breaking parameterized log messages like "api_key=%s".
        if isinstance(record.msg, str):
            try:
                if record.args:
                    formatted = record.msg % record.args
                else:
                    formatted = record.msg
            except (TypeError, ValueError):
                formatted = record.msg

            masked = _CREDENTIAL_KEY_PATTERNS.sub(
                lambda m: f"{m.group(1)}{m.group(2)}{_mask_value(m.group(3))}", formatted
            )
            masked = _TOKEN_PATTERN.sub(
                lambda m: _mask_value(m.group(1)), masked
            )

            record.msg = masked
            record.args = None

        # Mask sensitive extra fields on the record
        for field_name in _SENSITIVE_FIELD_NAMES:
            if hasattr(record, field_name):
                val = getattr(record, field_name)
                if isinstance(val, str) and val:
                    setattr(record, field_name, _mask_value(val))

        return True


def setup_logging(
    log_file: str = "logs/application.json.log",
    level: int = logging.INFO,
) -> None:
    """
    Configure the root logger with structured JSON logging.

    Sets up:
    - RotatingFileHandler writing JSON to log_file (100MB, 7 backups)
    - StreamHandler for human-readable console output
    - CredentialMaskingFilter on all handlers

    All existing loggers using getLogger(__name__) automatically inherit this config.
    """
    # Ensure log directory exists
    log_dir = os.path.dirname(log_file)
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Clear any existing handlers to avoid duplicates
    root_logger.handlers.clear()

    # Create credential masking filter
    masking_filter = CredentialMaskingFilter()

    # JSON file handler with rotation
    file_handler = logging.handlers.RotatingFileHandler(
        filename=log_file,
        maxBytes=100 * 1024 * 1024,  # 100MB
        backupCount=7,
        encoding="utf-8",
    )
    json_formatter = CustomJsonFormatter()
    file_handler.setFormatter(json_formatter)
    file_handler.addFilter(masking_filter)
    root_logger.addHandler(file_handler)

    # Human-readable console handler
    console_handler = logging.StreamHandler()
    console_formatter = logging.Formatter(
        "%(asctime)s [%(levelname)-8s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    console_handler.setFormatter(console_formatter)
    console_handler.addFilter(masking_filter)
    root_logger.addHandler(console_handler)
