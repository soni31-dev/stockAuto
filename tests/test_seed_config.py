"""Tests for seed_config.py — verifies parameter coverage and quality."""

from backend.utils.seed_config import DEFAULT_CONFIGS


class TestSeedConfigCoverage:

    def test_minimum_150_parameters(self):
        """PRD specifies 150+ configurable parameters."""
        assert len(DEFAULT_CONFIGS) >= 150

    def test_no_duplicate_keys(self):
        keys = [c[0] for c in DEFAULT_CONFIGS]
        assert len(keys) == len(set(keys)), f"Duplicates: {[k for k in keys if keys.count(k) > 1]}"

    def test_all_entries_have_correct_format(self):
        """Each entry must be an 8-tuple."""
        for i, cfg in enumerate(DEFAULT_CONFIGS):
            assert len(cfg) == 8, f"Entry {i} ({cfg[0]}): expected 8 fields, got {len(cfg)}"

    def test_all_data_types_valid(self):
        valid_types = {"int", "float", "bool", "string"}
        for cfg in DEFAULT_CONFIGS:
            assert cfg[2] in valid_types, f"{cfg[0]}: invalid data_type '{cfg[2]}'"

    def test_key_categories_present(self):
        categories = {c[3] for c in DEFAULT_CONFIGS}
        for required in ["risk", "confidence", "dimension_weights", "stock_selection",
                         "regime", "pattern_filtering", "scanner", "fii_dii", "obi"]:
            assert required in categories, f"Missing category: {required}"

    def test_critical_params_present(self):
        keys = {c[0] for c in DEFAULT_CONFIGS}
        for required in [
            "risk_per_trade_pct", "daily_loss_limit_pct", "max_open_positions",
            "confidence_min_threshold", "dimension_weight_order_flow",
            "scanner_timeframes", "rs_lookback_days", "ws_min_score",
        ]:
            assert required in keys, f"Missing critical param: {required}"
