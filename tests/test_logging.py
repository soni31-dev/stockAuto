"""
Tests for structured logging configuration (Story 1.7).
"""

import json
import logging
import logging.handlers
import os
import tempfile

import pytest

from backend.utils.logging import (
    CredentialMaskingFilter,
    CustomJsonFormatter,
    setup_logging,
)


class TestSetupLogging:
    """Tests for setup_logging() function."""

    def setup_method(self):
        """Reset root logger before each test."""
        root = logging.getLogger()
        root.handlers.clear()
        root.setLevel(logging.WARNING)

    def test_setup_logging_configures_root_logger_with_json_handler(self):
        """setup_logging() should add at least one handler with JSON formatting to root logger."""
        with tempfile.TemporaryDirectory() as tmpdir:
            log_file = os.path.join(tmpdir, "test.json.log")
            setup_logging(log_file=log_file)

            root = logging.getLogger()
            json_handlers = [
                h
                for h in root.handlers
                if isinstance(h.formatter, CustomJsonFormatter)
            ]
            assert len(json_handlers) >= 1, "Root logger should have a JSON-formatted handler"

    def test_setup_logging_sets_root_logger_to_info(self):
        """setup_logging() should set root logger level to INFO."""
        with tempfile.TemporaryDirectory() as tmpdir:
            log_file = os.path.join(tmpdir, "test.json.log")
            setup_logging(log_file=log_file)

            root = logging.getLogger()
            assert root.level == logging.INFO

    def test_setup_logging_configures_rotating_file_handler(self):
        """setup_logging() should configure RotatingFileHandler with 100MB maxBytes and 7 backups."""
        with tempfile.TemporaryDirectory() as tmpdir:
            log_file = os.path.join(tmpdir, "test.json.log")
            setup_logging(log_file=log_file)

            root = logging.getLogger()
            rotating_handlers = [
                h
                for h in root.handlers
                if isinstance(h, logging.handlers.RotatingFileHandler)
            ]
            assert len(rotating_handlers) == 1, "Should have exactly one RotatingFileHandler"
            handler = rotating_handlers[0]
            assert handler.maxBytes == 100 * 1024 * 1024, "maxBytes should be 100MB"
            assert handler.backupCount == 7, "backupCount should be 7"

    def test_setup_logging_configures_stream_handler(self):
        """setup_logging() should add a StreamHandler for console output."""
        with tempfile.TemporaryDirectory() as tmpdir:
            log_file = os.path.join(tmpdir, "test.json.log")
            setup_logging(log_file=log_file)

            root = logging.getLogger()
            stream_handlers = [
                h
                for h in root.handlers
                if isinstance(h, logging.StreamHandler)
                and not isinstance(h, logging.FileHandler)
            ]
            assert len(stream_handlers) == 1, "Should have exactly one StreamHandler"

    def test_getlogger_inherits_json_formatting(self):
        """Existing getLogger(__name__) calls should inherit JSON formatting after setup_logging()."""
        with tempfile.TemporaryDirectory() as tmpdir:
            log_file = os.path.join(tmpdir, "test.json.log")
            setup_logging(log_file=log_file)

            child_logger = logging.getLogger("backend.services.test_module")
            assert child_logger.getEffectiveLevel() == logging.INFO

            # Verify the child logger uses the root's handlers (JSON formatted)
            root = logging.getLogger()
            assert len(root.handlers) > 0
            for handler in root.handlers:
                if isinstance(handler, logging.handlers.RotatingFileHandler):
                    assert isinstance(handler.formatter, CustomJsonFormatter)


class TestCustomJsonFormatter:
    """Tests for CustomJsonFormatter."""

    def test_produces_valid_json_with_required_fields(self):
        """CustomJsonFormatter should produce valid JSON with timestamp, level, component."""
        formatter = CustomJsonFormatter()
        handler = logging.StreamHandler()
        handler.setFormatter(formatter)

        logger = logging.getLogger("test.json.formatter")
        logger.handlers.clear()
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)

        record = logger.makeRecord(
            "test.json.formatter",
            logging.INFO,
            "test.py",
            1,
            "Test message",
            (),
            None,
        )
        output = formatter.format(record)
        data = json.loads(output)

        assert "timestamp" in data
        assert "level" in data
        assert data["level"] == "INFO"
        assert "component" in data
        assert data["component"] == "test.json.formatter"

    def test_includes_trading_specific_extra_fields(self):
        """CustomJsonFormatter should include symbol, timeframe, trade_id when provided."""
        formatter = CustomJsonFormatter()

        record = logging.LogRecord(
            name="test.trading",
            level=logging.INFO,
            pathname="test.py",
            lineno=1,
            msg="Trade executed",
            args=(),
            exc_info=None,
        )
        record.symbol = "RELIANCE"
        record.timeframe = "5m"
        record.trade_id = "TRD-001"

        output = formatter.format(record)
        data = json.loads(output)

        assert data.get("symbol") == "RELIANCE"
        assert data.get("timeframe") == "5m"
        assert data.get("trade_id") == "TRD-001"


class TestCredentialMaskingFilter:
    """Tests for CredentialMaskingFilter."""

    def test_masks_api_keys_in_log_messages(self):
        """CredentialMaskingFilter should mask API key patterns in log messages."""
        masking_filter = CredentialMaskingFilter()

        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname="test.py",
            lineno=1,
            msg="API key=ABCDEF123456789XYZ",
            args=(),
            exc_info=None,
        )
        masking_filter.filter(record)
        assert "ABCDEF123456789XYZ" not in record.getMessage()

    def test_masks_access_tokens_in_extra_fields(self):
        """CredentialMaskingFilter should mask access tokens in extra fields."""
        masking_filter = CredentialMaskingFilter()

        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname="test.py",
            lineno=1,
            msg="Token check",
            args=(),
            exc_info=None,
        )
        record.access_token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.abcdef"
        masking_filter.filter(record)
        assert "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" not in getattr(
            record, "access_token", ""
        )

    def test_preserves_non_credential_data(self):
        """CredentialMaskingFilter should not modify non-credential data."""
        masking_filter = CredentialMaskingFilter()

        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname="test.py",
            lineno=1,
            msg="Normal log message about trading RELIANCE",
            args=(),
            exc_info=None,
        )
        record.symbol = "RELIANCE"
        record.timeframe = "5m"
        masking_filter.filter(record)
        assert record.getMessage() == "Normal log message about trading RELIANCE"
        assert record.symbol == "RELIANCE"
        assert record.timeframe == "5m"

    def test_handles_partial_credential_patterns(self):
        """CredentialMaskingFilter should handle messages with partial credential keywords."""
        masking_filter = CredentialMaskingFilter()

        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname="test.py",
            lineno=1,
            msg="api_key=sk_live_abc123456789",
            args=(),
            exc_info=None,
        )
        masking_filter.filter(record)
        msg = record.getMessage()
        # The actual secret value should be masked
        assert "abc123456789" not in msg or "****" in msg

    def test_does_not_corrupt_non_credential_token_messages(self):
        """CredentialMaskingFilter should not corrupt messages using 'token' in non-credential contexts."""
        masking_filter = CredentialMaskingFilter()

        for msg_text in [
            "token is expired for user123",
            "Access token is valid",
            "Attempting auth via request token",
            "secret is that we use caching",
        ]:
            record = logging.LogRecord(
                name="test",
                level=logging.INFO,
                pathname="test.py",
                lineno=1,
                msg=msg_text,
                args=(),
                exc_info=None,
            )
            masking_filter.filter(record)
            assert record.getMessage() == msg_text, (
                f"Non-credential message was corrupted: {msg_text!r} -> {record.getMessage()!r}"
            )

    def test_masks_parameterized_credential_messages(self):
        """Regression: CredentialMaskingFilter should handle %s-style parameterized messages."""
        masking_filter = CredentialMaskingFilter()

        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname="test.py",
            lineno=1,
            msg="Connecting with api_key=%s",
            args=("MY_SECRET_KEY_1234",),
            exc_info=None,
        )
        masking_filter.filter(record)
        msg = record.getMessage()
        assert "MY_SECRET_KEY_1234" not in msg
        assert "****1234" in msg

    def test_masking_preserves_original_separator(self):
        """CredentialMaskingFilter should preserve the original separator (=, :, is)."""
        masking_filter = CredentialMaskingFilter()

        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname="test.py",
            lineno=1,
            msg="password: hunter2secret",
            args=(),
            exc_info=None,
        )
        masking_filter.filter(record)
        msg = record.getMessage()
        assert "password: " in msg or "password:" in msg
