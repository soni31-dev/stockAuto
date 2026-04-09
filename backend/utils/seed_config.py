"""Seed system_config table with default parameter values.

Called on startup if the table is empty, ensuring the Config UI
shows all parameters on first run.
"""

import logging
from typing import Optional

logger = logging.getLogger(__name__)

# All default configuration parameters grouped by category.
# Format: (parameter_name, value, data_type, category, min_value, max_value, description, is_editable)
DEFAULT_CONFIGS = [
    # -------------------------------------------------------------------------
    # Risk Management  (category = 'risk')
    # Source: backend/core/risk_manager.py  _DB_PARAM_MAP
    # Note: pct fields stored as fractions in the DB (0.01 = 1%).
    # -------------------------------------------------------------------------
    ("risk_per_trade_pct", "0.01", "float", "risk", "0.005", "0.03", "Max risk per trade as fraction of capital", True),
    ("daily_loss_limit_pct", "0.03", "float", "risk", "0.01", "0.05", "Daily loss limit as fraction of capital", True),
    ("daily_loss_alert_threshold_pct", "0.02", "float", "risk", "0.01", "0.04", "Daily loss alert threshold as fraction", True),
    ("max_open_positions", "3", "int", "risk", "1", "10", "Maximum concurrent open positions", True),
    ("max_symbol_allocation_pct", "0.20", "float", "risk", "0.10", "0.50", "Max capital allocation per symbol", True),
    ("max_quantity_sanity", "10000", "int", "risk", "100", "50000", "Max order quantity sanity check", True),
    ("sl_min_distance_pct", "0.005", "float", "risk", "0.001", "0.02", "Minimum SL distance as fraction of price", True),
    ("sl_max_distance_pct", "0.05", "float", "risk", "0.02", "0.10", "Maximum SL distance as fraction of price", True),
    ("sl_atr_multiplier_5m", "1.5", "float", "risk", "0.5", "3.0", "SL ATR multiplier for 5m timeframe", True),
    ("sl_atr_multiplier_15m", "1.5", "float", "risk", "0.5", "3.0", "SL ATR multiplier for 15m timeframe", True),
    ("sl_atr_multiplier_1h", "2.0", "float", "risk", "1.0", "4.0", "SL ATR multiplier for 1h timeframe", True),
    ("trailing_sl_activation_r", "1.0", "float", "risk", "0.5", "3.0", "R-multiple to activate trailing SL", True),
    ("trailing_sl_lock_pct", "0.80", "float", "risk", "0.50", "0.95", "Trailing SL lock fraction of profit", True),
    ("trailing_sl_modification_threshold_pct", "0.003", "float", "risk", "0.001", "0.01", "Min price move to update trailing SL", True),
    ("trailing_sl_tighten_r", "2.0", "float", "risk", "1.0", "5.0", "R-multiple to tighten trailing SL", True),
    ("trailing_sl_tighten_lock_pct", "0.90", "float", "risk", "0.70", "0.99", "Tightened trailing SL lock fraction", True),
    ("new_trade_cutoff_time", "15:00", "string", "risk", None, None, "Stop new trades after this time (IST)", True),
    ("auto_squareoff_time", "15:20", "string", "risk", None, None, "Auto square-off time (IST)", True),
    ("auto_squareoff_warning_minutes", "10", "int", "risk", "5", "30", "Minutes before squareoff to warn", True),
    # UI-only risk parameters (no _DB_PARAM_MAP but read by risk_manager)
    ("cooldown_after_loss_minutes", "15", "int", "risk", "5", "60", "Cooldown period after a loss (minutes)", True),
    ("daily_profit_target_pct", "0.02", "float", "risk", "0.01", "0.05", "Daily profit target as fraction", True),
    ("max_trades_per_day", "6", "int", "risk", "1", "20", "Maximum trades per day", True),

    # -------------------------------------------------------------------------
    # Confidence Engine  (category = 'confidence')
    # Source: backend/core/confidence_engine.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("confidence_pattern_single", "20", "int", "confidence", "5", "40", "Score for single candle pattern", True),
    ("confidence_pattern_dual", "30", "int", "confidence", "10", "50", "Score for dual candle pattern", True),
    ("confidence_pattern_triple", "40", "int", "confidence", "15", "60", "Score for triple candle pattern", True),
    ("confidence_pattern_chart", "40", "int", "confidence", "15", "60", "Score for chart pattern", True),
    ("confidence_ema_both", "20", "int", "confidence", "5", "30", "Score when both EMAs aligned", True),
    ("confidence_ema_mixed", "10", "int", "confidence", "0", "20", "Score when EMAs mixed", True),
    ("confidence_ema_none", "0", "int", "confidence", "0", "10", "Score when no EMA alignment", True),
    ("confidence_volume_high_pct", "1.5", "float", "confidence", "1.0", "3.0", "Volume ratio for high volume", True),
    ("confidence_volume_high_score", "10", "int", "confidence", "5", "20", "Score for high volume", True),
    ("confidence_volume_normal_pct", "1.0", "float", "confidence", "0.5", "1.5", "Volume ratio for normal volume", True),
    ("confidence_volume_normal_score", "5", "int", "confidence", "0", "15", "Score for normal volume", True),
    ("confidence_volume_avg_period", "20", "int", "confidence", "5", "50", "Volume average lookback period", True),
    ("confidence_min_threshold", "60", "int", "confidence", "40", "80", "Minimum confidence score to trade", True),
    ("confidence_high_threshold", "70", "int", "confidence", "60", "90", "High confidence threshold", True),
    ("confidence_position_size_bonus", "0.20", "float", "confidence", "0.0", "0.50", "Position size bonus for high confidence", True),
    ("confidence_rsi_optimal_min", "40.0", "float", "confidence", "20.0", "50.0", "RSI optimal zone minimum", True),
    ("confidence_rsi_optimal_max", "60.0", "float", "confidence", "50.0", "80.0", "RSI optimal zone maximum", True),
    ("confidence_rsi_optimal_points", "10", "int", "confidence", "0", "20", "Points for RSI in optimal zone", True),
    ("confidence_macd_bullish_points", "10", "int", "confidence", "0", "20", "Points for MACD bullish alignment", True),

    # -------------------------------------------------------------------------
    # Dimension Weights  (category = 'dimension_weights')
    # Source: backend/core/dimension_integration_engine.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("dimension_weight_order_flow", "0.30", "float", "dimension_weights", "0.0", "1.0", "Order Flow dimension weight", True),
    ("dimension_weight_ema", "0.20", "float", "dimension_weights", "0.0", "1.0", "EMA dimension weight", True),
    ("dimension_weight_rsi", "0.15", "float", "dimension_weights", "0.0", "1.0", "RSI dimension weight", True),
    ("dimension_weight_macd", "0.15", "float", "dimension_weights", "0.0", "1.0", "MACD dimension weight", True),
    ("dimension_weight_sr_vwap", "0.10", "float", "dimension_weights", "0.0", "1.0", "S/R+VWAP dimension weight", True),
    ("dimension_weight_fii_dii", "0.10", "float", "dimension_weights", "0.0", "1.0", "FII/DII dimension weight", True),

    # -------------------------------------------------------------------------
    # Scanner / Timeframes  (category = 'scanner')
    # Source: backend/core/timeframe_scanner.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("scanner_timeframes", "5m,15m,1h", "string", "scanner", None, None, "Active timeframes (comma-separated)", True),
    ("scanner_max_workers", "3", "int", "scanner", "1", "5", "Max concurrent scan workers", True),
    ("scanner_scan_timeout", "5", "int", "scanner", "1", "30", "Scan timeout per timeframe (seconds)", True),

    # -------------------------------------------------------------------------
    # Timeframe Priority  (category = 'timeframe_priority')
    # Source: backend/core/execution/timeframe_coordinator.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("timeframe_priority_1h", "3", "int", "timeframe_priority", "1", "10", "1h timeframe priority level", True),
    ("timeframe_priority_15m", "2", "int", "timeframe_priority", "1", "10", "15m timeframe priority level", True),
    ("timeframe_priority_5m", "1", "int", "timeframe_priority", "1", "10", "5m timeframe priority level", True),

    # -------------------------------------------------------------------------
    # Exit Window  (category = 'exit_window')
    # Source: backend/core/execution/exit_window.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("exit_window_5m", "15", "int", "exit_window", "5", "60", "Exit window for 5m trades (minutes)", True),
    ("exit_window_15m", "60", "int", "exit_window", "15", "180", "Exit window for 15m trades (minutes)", True),
    ("exit_window_1h", "240", "int", "exit_window", "60", "480", "Exit window for 1h trades (minutes)", True),

    # -------------------------------------------------------------------------
    # EMA Indicator  (category = 'ema')
    # Source: backend/core/indicators/ema_engine.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("ema_5m_fast", "20", "int", "ema", "5", "50", "EMA fast period for 5m", True),
    ("ema_5m_slow", "50", "int", "ema", "20", "100", "EMA slow period for 5m", True),
    ("ema_15m_fast", "13", "int", "ema", "5", "30", "EMA fast period for 15m", True),
    ("ema_15m_slow", "26", "int", "ema", "10", "60", "EMA slow period for 15m", True),
    ("ema_1h_fast", "9", "int", "ema", "5", "20", "EMA fast period for 1h", True),
    ("ema_1h_slow", "21", "int", "ema", "10", "50", "EMA slow period for 1h", True),

    # -------------------------------------------------------------------------
    # EMA Gradient Scoring  (category = 'ema_gradient')
    # Source: backend/core/indicators/ema_gradient.py  _EMA_GRADIENT_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("ema_gradient_alignment_points", "15", "int", "ema_gradient", "5", "30", "Points for EMA alignment", True),
    ("ema_gradient_steep_slope_points", "10", "int", "ema_gradient", "5", "20", "Points for steep EMA slope", True),
    ("ema_gradient_moderate_slope_points", "5", "int", "ema_gradient", "0", "15", "Points for moderate EMA slope", True),
    ("ema_gradient_steep_threshold_pct", "0.5", "float", "ema_gradient", "0.1", "2.0", "Steep slope threshold (%)", True),
    ("ema_gradient_moderate_threshold_pct", "0.2", "float", "ema_gradient", "0.05", "1.0", "Moderate slope threshold (%)", True),
    ("ema_gradient_slope_lookback", "3", "int", "ema_gradient", "2", "10", "Slope lookback candles", True),

    # -------------------------------------------------------------------------
    # RSI Indicator  (category = 'rsi')
    # Source: backend/core/indicators/rsi_engine.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("rsi_period", "14", "int", "rsi", "5", "30", "RSI calculation period", True),

    # -------------------------------------------------------------------------
    # RSI Gradient Scoring  (category = 'rsi_gradient')
    # Source: backend/core/indicators/rsi_gradient_scorer.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("rsi_gradient_optimal_min", "50", "int", "rsi_gradient", "30", "60", "RSI optimal zone lower bound", True),
    ("rsi_gradient_optimal_max", "60", "int", "rsi_gradient", "50", "80", "RSI optimal zone upper bound", True),
    ("rsi_gradient_optimal_pts", "15", "int", "rsi_gradient", "5", "30", "Points for RSI in optimal zone", True),
    ("rsi_gradient_acceptable_pts", "10", "int", "rsi_gradient", "0", "20", "Points for RSI in acceptable zone", True),
    ("rsi_gradient_intermediate_pts", "7", "int", "rsi_gradient", "0", "15", "Points for RSI in intermediate zone", True),
    ("rsi_gradient_extreme_pts", "5", "int", "rsi_gradient", "0", "10", "Points for RSI in extreme zone", True),
    ("rsi_gradient_bonus_pts", "5", "int", "rsi_gradient", "0", "15", "Bonus for favourable RSI gradient", True),
    ("rsi_gradient_lookback", "3", "int", "rsi_gradient", "2", "10", "RSI gradient lookback candles", True),

    # -------------------------------------------------------------------------
    # MACD Indicator  (category = 'macd')
    # Source: backend/core/indicators/macd_engine.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("macd_fast_period", "12", "int", "macd", "5", "20", "MACD fast EMA period", True),
    ("macd_slow_period", "26", "int", "macd", "15", "40", "MACD slow EMA period", True),
    ("macd_signal_period", "9", "int", "macd", "5", "15", "MACD signal period", True),

    # -------------------------------------------------------------------------
    # MACD Histogram Scoring  (category = 'macd_histogram')
    # Source: backend/core/indicators/macd_histogram_scorer.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("macd_histogram_increasing_pts", "15", "int", "macd_histogram", "5", "30", "Points for increasing histogram", True),
    ("macd_histogram_flat_pts", "10", "int", "macd_histogram", "0", "20", "Points for flat histogram", True),
    ("macd_histogram_decreasing_pts", "5", "int", "macd_histogram", "0", "15", "Points for decreasing histogram", True),
    ("macd_histogram_crossover_bonus_pts", "5", "int", "macd_histogram", "0", "15", "Bonus for histogram crossover", True),
    ("macd_histogram_lookback", "3", "int", "macd_histogram", "2", "10", "Histogram lookback candles", True),

    # -------------------------------------------------------------------------
    # ATR Indicator  (category = 'atr')
    # Source: backend/core/indicators/atr_engine.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("atr_period", "14", "int", "atr", "7", "30", "ATR calculation period", True),
    ("atr_average_period", "20", "int", "atr", "10", "50", "ATR average period for comparison", True),
    ("atr_volatile_multiplier", "2.0", "float", "atr", "1.5", "4.0", "ATR multiplier for volatile regime", True),
    ("atr_elevated_multiplier", "1.5", "float", "atr", "1.0", "3.0", "ATR multiplier for elevated regime", True),
    ("atr_pct_low_threshold", "0.5", "float", "atr", "0.1", "1.5", "ATR% low threshold", True),
    ("atr_pct_high_threshold", "2.0", "float", "atr", "1.0", "5.0", "ATR% high threshold", True),

    # -------------------------------------------------------------------------
    # ADX Indicator  (category = 'adx')
    # Source: backend/core/indicators/adx_engine.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("adx_period", "14", "int", "adx", "7", "30", "ADX calculation period", True),
    ("adx_trending_threshold", "25.0", "float", "adx", "15.0", "40.0", "ADX trending threshold", True),
    ("adx_ranging_threshold", "20.0", "float", "adx", "10.0", "30.0", "ADX ranging threshold", True),

    # -------------------------------------------------------------------------
    # VWAP Indicator  (category = 'vwap')
    # Source: backend/core/indicators/vwap_engine.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("vwap_consistency_window", "20", "int", "vwap", "5", "50", "VWAP consistency window (candles)", True),
    ("vwap_consistency_tolerance_pct", "0.005", "float", "vwap", "0.001", "0.02", "VWAP consistency tolerance (%)", True),
    ("vwap_ranging_threshold", "0.70", "float", "vwap", "0.40", "0.95", "VWAP ranging regime threshold", True),

    # -------------------------------------------------------------------------
    # VWAP Pullback Scoring  (category = 'vwap_pullback')
    # Source: backend/core/indicators/vwap_pullback_scorer.py  _VWAP_PB_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("vwap_pullback_tolerance_pct", "0.003", "float", "vwap_pullback", "0.001", "0.01", "VWAP pullback tolerance (%)", True),
    ("vwap_sr_confluence_tolerance_pct", "0.005", "float", "vwap_pullback", "0.001", "0.02", "S/R confluence tolerance (%)", True),
    ("vwap_pullback_points", "10", "int", "vwap_pullback", "5", "20", "Points for VWAP pullback", True),
    ("vwap_sr_confluence_bonus", "5", "int", "vwap_pullback", "0", "15", "Bonus for S/R confluence at VWAP", True),
    ("vwap_pullback_max_score", "15", "int", "vwap_pullback", "10", "30", "Max VWAP pullback score", True),

    # -------------------------------------------------------------------------
    # S/R + VWAP Combined Scoring  (category = 'sr_vwap_combined')
    # Source: backend/core/indicators/sr_vwap_combined_scorer.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("sr_vwap_sr_tolerance_pct", "0.003", "float", "sr_vwap_combined", "0.001", "0.01", "S/R proximity tolerance (%)", True),
    ("sr_vwap_vwap_tolerance_pct", "0.003", "float", "sr_vwap_combined", "0.001", "0.01", "VWAP proximity tolerance (%)", True),
    ("sr_vwap_confluence_tolerance_pct", "0.005", "float", "sr_vwap_combined", "0.001", "0.02", "S/R+VWAP confluence tolerance (%)", True),
    ("sr_vwap_sr_proximity_pts", "10", "int", "sr_vwap_combined", "5", "20", "Points for S/R proximity", True),
    ("sr_vwap_vwap_proximity_pts", "10", "int", "sr_vwap_combined", "5", "20", "Points for VWAP proximity", True),
    ("sr_vwap_confluence_bonus_pts", "5", "int", "sr_vwap_combined", "0", "15", "Bonus for S/R+VWAP confluence", True),
    ("sr_vwap_max_score", "15", "int", "sr_vwap_combined", "10", "30", "Max S/R+VWAP combined score", True),

    # -------------------------------------------------------------------------
    # Volume Profile Scoring  (category = 'volume_profile')
    # Source: backend/core/indicators/volume_profile_scorer.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("volume_profile_lookback_days", "20", "int", "volume_profile", "5", "60", "Volume profile lookback days", True),
    ("volume_profile_recency_weight_recent", "2.0", "float", "volume_profile", "1.0", "5.0", "Weight for recent volume data", True),
    ("volume_profile_recency_weight_mid", "1.5", "float", "volume_profile", "1.0", "3.0", "Weight for mid-period volume data", True),
    ("volume_profile_recency_weight_old", "1.0", "float", "volume_profile", "0.5", "2.0", "Weight for old volume data", True),
    ("volume_profile_recent_days", "5", "int", "volume_profile", "2", "15", "Days considered recent", True),
    ("volume_profile_mid_days", "10", "int", "volume_profile", "5", "30", "Days considered mid-period", True),
    ("volume_profile_hvn_threshold_pct", "1.5", "float", "volume_profile", "1.0", "3.0", "HVN threshold multiplier", True),
    ("volume_profile_lvn_threshold_pct", "0.5", "float", "volume_profile", "0.1", "1.0", "LVN threshold multiplier", True),
    ("volume_profile_hvn_bonus_pts", "5", "int", "volume_profile", "0", "15", "Bonus points for price at HVN", True),
    ("volume_profile_hvn_tolerance_pct", "0.003", "float", "volume_profile", "0.001", "0.01", "HVN proximity tolerance (%)", True),

    # -------------------------------------------------------------------------
    # Market Regime  (category = 'regime')
    # Source: backend/core/market_regime.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("regime_adx_trending_threshold", "25", "int", "regime", "15", "35", "ADX threshold for trending regime", True),
    ("regime_adx_ranging_threshold", "20", "int", "regime", "10", "25", "ADX threshold for ranging regime", True),
    ("regime_vwap_trending_max", "0.50", "float", "regime", "0.20", "0.80", "VWAP trending max deviation", True),
    ("regime_vwap_ranging_min", "0.70", "float", "regime", "0.40", "0.95", "VWAP ranging min consistency", True),
    ("regime_atr_trending_max_multiplier", "1.5", "float", "regime", "1.0", "3.0", "ATR trending max multiplier", True),
    ("regime_volatile_multiplier", "2.0", "float", "regime", "1.5", "3.0", "ATR multiplier for volatile regime", True),
    ("regime_persistence_checks", "2", "int", "regime", "1", "5", "Regime persistence confirmation checks", True),

    # -------------------------------------------------------------------------
    # Pattern Filtering  (category = 'pattern_filtering')
    # Source: backend/core/pattern_filter.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("pattern_filter_enabled", "true", "bool", "pattern_filtering", None, None, "Enable regime-based pattern filtering", True),
    ("pattern_filter_ranging_allowed_types", "reversal", "string", "pattern_filtering", None, None, "Allowed pattern types in ranging regime", True),
    ("pattern_filter_volatile_min_modifier", "10", "int", "pattern_filtering", "0", "30", "Volatile regime min confidence modifier", True),

    # -------------------------------------------------------------------------
    # Stock Selection  (category = 'stock_selection')
    # Source: backend/core/stock_selector.py  _DB_PARAM_MAP, _LIQ_DB_PARAM_MAP,
    #         _ATR_VOL_DB_PARAM_MAP, _MC_DB_PARAM_MAP, _WS_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    # RS (Relative Strength)
    ("rs_lookback_days", "5", "int", "stock_selection", "3", "20", "Relative Strength lookback days", True),
    ("rs_exclude_threshold", "-5.0", "float", "stock_selection", "-20.0", "0.0", "RS exclusion threshold (%)", True),
    ("rs_scoring_thresholds", "high:5.0,medium:0.0,low:-5.0", "string", "stock_selection", None, None, "RS scoring tier thresholds", True),
    ("rs_scoring_points", "high:30,medium:15,low:5", "string", "stock_selection", None, None, "RS scoring tier points", True),
    # Liquidity
    ("liq_lookback_days", "5", "int", "stock_selection", "3", "20", "Liquidity lookback days", True),
    ("liq_min_turnover_cr", "50.0", "float", "stock_selection", "10.0", "200.0", "Min daily turnover (Cr)", True),
    ("liq_scoring_thresholds", "high:100.0,medium:50.0", "string", "stock_selection", None, None, "Liquidity scoring tier thresholds", True),
    ("liq_scoring_points", "high:15,medium:10,low:5", "string", "stock_selection", None, None, "Liquidity scoring tier points", True),
    # ATR Volatility
    ("atr_vol_period_days", "14", "int", "stock_selection", "7", "30", "ATR% calculation period", True),
    ("atr_vol_min_pct", "0.5", "float", "stock_selection", "0.1", "2.0", "ATR% minimum filter", True),
    ("atr_vol_max_pct", "3.0", "float", "stock_selection", "1.0", "10.0", "ATR% maximum filter", True),
    ("atr_vol_scoring_thresholds", "high:1.5,medium:0.75,low:0.5", "string", "stock_selection", None, None, "ATR% scoring tier thresholds", True),
    ("atr_vol_scoring_points", "high:15,medium:10,low:5", "string", "stock_selection", None, None, "ATR% scoring tier points", True),
    # Market Cap
    ("mc_large_cap_threshold_cr", "20000.0", "float", "stock_selection", "10000.0", "50000.0", "Large cap threshold (Cr)", True),
    ("mc_mid_cap_threshold_cr", "5000.0", "float", "stock_selection", "2000.0", "15000.0", "Mid cap threshold (Cr)", True),
    ("mc_scoring_points", "large_cap:5,mid_cap:3,small_cap:1", "string", "stock_selection", None, None, "Market cap scoring tier points", True),
    ("mc_allow_small_cap", "false", "bool", "stock_selection", None, None, "Allow small cap stocks", True),
    # Watchlist Scoring
    ("ws_final_size", "20", "int", "stock_selection", "5", "50", "Final watchlist size", True),
    ("ws_min_score", "35", "int", "stock_selection", "20", "60", "Min composite score for watchlist", True),

    # -------------------------------------------------------------------------
    # OBI (Order Book Imbalance)  (category = 'obi')
    # Source: backend/core/obi_engine.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("obi_strong_threshold", "0.3", "float", "obi", "0.1", "0.6", "OBI strong imbalance threshold", True),
    ("obi_cache_ttl_seconds", "1", "int", "obi", "1", "10", "OBI cache TTL (seconds)", True),

    # -------------------------------------------------------------------------
    # OBI Gradient Scoring  (category = 'obi_scoring')
    # Source: backend/core/obi_gradient_scorer.py  _OBI_SCORING_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("obi_scoring_strong_threshold", "0.3", "float", "obi_scoring", "0.1", "0.6", "OBI scoring strong threshold", True),
    ("obi_scoring_extreme_threshold", "0.6", "float", "obi_scoring", "0.3", "0.9", "OBI scoring extreme threshold", True),
    ("obi_scoring_base_points", "15", "int", "obi_scoring", "5", "30", "OBI base alignment points", True),
    ("obi_scoring_gradient_points", "10", "int", "obi_scoring", "0", "20", "OBI gradient bonus points", True),
    ("obi_scoring_extreme_points", "5", "int", "obi_scoring", "0", "15", "OBI extreme imbalance bonus", True),
    ("obi_scoring_max_score", "30", "int", "obi_scoring", "15", "50", "OBI max composite score", True),
    ("obi_scoring_gradient_lookback_seconds", "5", "int", "obi_scoring", "1", "30", "OBI gradient lookback (seconds)", True),

    # -------------------------------------------------------------------------
    # Volume Delta  (category = 'volume_delta')
    # Source: backend/core/volume_delta_engine.py  _VOLUME_DELTA_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("volume_delta_window_seconds", "60", "int", "volume_delta", "10", "300", "Volume delta calculation window (seconds)", True),

    # -------------------------------------------------------------------------
    # Large Order Detection  (category = 'large_order')
    # Source: backend/core/large_order_detector.py  _LARGE_ORDER_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("large_order_threshold_multiplier", "5.0", "float", "large_order", "2.0", "20.0", "Large order size multiplier vs median", True),
    ("large_order_window_seconds", "300", "int", "large_order", "60", "600", "Large order detection window (seconds)", True),
    ("large_order_bonus_points", "5", "int", "large_order", "0", "15", "Confidence bonus for large order", True),
    ("large_order_min_samples", "10", "int", "large_order", "5", "50", "Minimum order samples required", True),
    ("large_order_max_recent", "50", "int", "large_order", "10", "200", "Max recent orders to track", True),

    # -------------------------------------------------------------------------
    # FII/DII Bias  (category = 'fii_dii')
    # Source: backend/core/fii_dii_bias.py  _BIAS_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("fii_bias_lookback_days", "5", "int", "fii_dii", "3", "20", "FII/DII bias lookback days", True),
    ("fii_bias_strong_consecutive_days", "5", "int", "fii_dii", "3", "10", "Consecutive days for strong bias", True),
    ("fii_bias_strong_cumulative_cr", "5000.0", "float", "fii_dii", "1000.0", "20000.0", "Cumulative flow for strong bias (Cr)", True),
    ("fii_bias_persistence_days", "2", "int", "fii_dii", "1", "5", "Bias persistence days", True),
    ("fii_bias_choppy_divergence_pct", "0.60", "float", "fii_dii", "0.30", "0.90", "Choppy divergence threshold", True),

    # -------------------------------------------------------------------------
    # FII/DII Confidence Adjustment  (category = 'fii_dii')
    # Source: backend/core/fii_dii_adjustment.py  _FII_ADJ_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("fii_confidence_bullish_strong", "10", "int", "fii_dii", "0", "20", "Confidence boost: FII bullish strong", True),
    ("fii_confidence_bullish", "7", "int", "fii_dii", "0", "15", "Confidence boost: FII bullish", True),
    ("fii_confidence_bearish_strong", "10", "int", "fii_dii", "0", "20", "Confidence penalty: FII bearish strong", True),
    ("fii_confidence_bearish", "7", "int", "fii_dii", "0", "15", "Confidence penalty: FII bearish", True),
    ("fii_confidence_counter_penalty", "-5", "int", "fii_dii", "-20", "0", "Penalty for counter-FII trade", True),
    ("fii_confidence_choppy_penalty", "-3", "int", "fii_dii", "-15", "0", "Penalty during choppy FII flow", True),
    ("fii_choppy_position_size_multiplier", "0.80", "float", "fii_dii", "0.50", "1.0", "Position size multiplier in choppy", True),
    ("fii_confidence_override_enabled", "false", "bool", "fii_dii", None, None, "Enable FII/DII confidence override", True),

    # -------------------------------------------------------------------------
    # ORB Detector  (category = 'orb')
    # Source: backend/core/orb_detector.py  _DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("orb_capture_start_time", "09:15", "string", "orb", None, None, "ORB capture start time (IST)", True),
    ("orb_capture_end_time", "09:45", "string", "orb", None, None, "ORB capture end time (IST)", True),
    ("orb_min_range_pct", "0.5", "float", "orb", "0.1", "2.0", "ORB minimum range %", True),
    ("orb_capture_enabled", "true", "bool", "orb", None, None, "Enable ORB range capture", True),

    # -------------------------------------------------------------------------
    # ORB Breakout  (category = 'orb_breakout')
    # Source: backend/core/orb_breakout_detector.py  _ORB_BREAKOUT_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("orb_breakout_volume_pct", "1.2", "float", "orb_breakout", "1.0", "3.0", "Volume % above avg for ORB breakout", True),
    ("orb_breakout_volume_lookback", "5", "int", "orb_breakout", "3", "20", "Volume avg lookback for ORB breakout", True),
    ("orb_breakout_nifty_required", "true", "bool", "orb_breakout", None, None, "Require Nifty alignment for ORB breakout", True),

    # -------------------------------------------------------------------------
    # ORB Risk  (category = 'orb_risk')
    # Source: backend/core/orb_risk_calculator.py  _ORB_RISK_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("orb_entry_cutoff_time", "11:00", "string", "orb_risk", None, None, "ORB entry cutoff time (IST)", True),

    # -------------------------------------------------------------------------
    # Exit Priority  (category = 'exit_priority')
    # Source: backend/core/exit_manager.py  _EXIT_PRIORITY_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("exit_priority_enabled", "true", "bool", "exit_priority", None, None, "Enable exit priority framework", True),
    ("exit_priority_levels", "6", "int", "exit_priority", "1", "10", "Number of exit priority levels", True),
    ("exit_check_interval_seconds", "5", "int", "exit_priority", "1", "30", "Exit check interval (seconds)", True),
    ("exit_audit_enabled", "true", "bool", "exit_priority", None, None, "Enable exit audit logging", True),

    # -------------------------------------------------------------------------
    # Exit ATR Target  (category = 'exit_atr_target')
    # Source: backend/core/exit_manager.py  _ATR_TARGET_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("exit_atr_target_multiplier_5m", "1.5", "float", "exit_atr_target", "0.5", "5.0", "ATR target multiplier for 5m exit", True),
    ("exit_atr_target_multiplier_15m", "2.0", "float", "exit_atr_target", "0.5", "5.0", "ATR target multiplier for 15m exit", True),
    ("exit_atr_target_multiplier_1h", "2.5", "float", "exit_atr_target", "1.0", "6.0", "ATR target multiplier for 1h exit", True),

    # -------------------------------------------------------------------------
    # Exit S/R Zone  (category = 'exit_sr_zone')
    # Source: backend/core/exit_manager.py  _SR_ZONE_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("exit_sr_zone_tolerance_pct", "0.003", "float", "exit_sr_zone", "0.001", "0.01", "S/R zone exit tolerance (%)", True),

    # -------------------------------------------------------------------------
    # Exit Dead Trade  (category = 'exit_dead_trade')
    # Source: backend/core/exit_manager.py  _DEAD_TRADE_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("exit_dead_trade_confidence_threshold", "40", "int", "exit_dead_trade", "20", "60", "Dead trade confidence threshold", True),
    ("exit_dead_trade_halfway_pct", "0.5", "float", "exit_dead_trade", "0.2", "0.8", "Dead trade halfway progress %", True),

    # -------------------------------------------------------------------------
    # Exit Max Time  (category = 'exit_max_time')
    # Source: backend/core/exit_manager.py  _MAX_TIME_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("exit_max_time_buffer_candles", "2", "int", "exit_max_time", "0", "10", "Buffer candles before max time exit", True),

    # -------------------------------------------------------------------------
    # Momentum Death Exit  (category = 'momentum_death')
    # Source: backend/core/exit_manager.py  _MOMENTUM_DEATH_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("momentum_death_rsi_long_threshold", "75.0", "float", "momentum_death", "60.0", "90.0", "RSI threshold for long momentum death", True),
    ("momentum_death_rsi_short_threshold", "25.0", "float", "momentum_death", "10.0", "40.0", "RSI threshold for short momentum death", True),

    # -------------------------------------------------------------------------
    # Breakeven Manager  (category = 'breakeven')
    # Source: backend/core/breakeven_manager.py  _BREAKEVEN_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("breakeven_after_partial_enabled", "true", "bool", "breakeven", None, None, "Move SL to breakeven after partial exit", True),
    ("breakeven_buffer_pct", "0.0", "float", "breakeven", "0.0", "0.01", "Breakeven buffer above entry (%)", True),

    # -------------------------------------------------------------------------
    # 1R Profit  (category = 'one_r_profit')
    # Source: backend/core/one_r_profit.py  _ONE_R_PROFIT_DB_PARAM_MAP
    # -------------------------------------------------------------------------
    ("one_r_profit_enabled", "true", "bool", "one_r_profit", None, None, "Enable 1R partial profit taking", True),
    ("one_r_profit_target_r", "1.0", "float", "one_r_profit", "0.5", "3.0", "R-multiple target for partial exit", True),
    ("one_r_partial_exit_pct", "50.0", "float", "one_r_profit", "20.0", "80.0", "Percentage of position to exit at 1R", True),
]


async def seed_config_if_empty(session) -> int:
    """Populate system_config with defaults if the table is empty.

    Returns the number of rows inserted (0 if table was already populated).
    """
    from sqlalchemy import text

    try:
        result = await session.execute(text("SELECT COUNT(*) FROM system_config"))
        count = result.scalar()
        if count and count > 0:
            logger.info("system_config already has %d rows, skipping seed", count)
            return 0
    except Exception as e:
        logger.warning("Could not check system_config count: %s", e)
        return 0

    inserted = 0
    for cfg in DEFAULT_CONFIGS:
        name, value, dtype, category = cfg[0], cfg[1], cfg[2], cfg[3]
        min_val, max_val = cfg[4], cfg[5]
        description = cfg[6]
        is_editable = cfg[7]

        try:
            await session.execute(
                text(
                    "INSERT INTO system_config "
                    "(parameter_name, parameter_value, data_type, category, "
                    "min_value, max_value, default_value, description, is_editable) "
                    "VALUES (:name, :value, :dtype, :category, "
                    ":min_val, :max_val, :value, :description, :is_editable)"
                ),
                {
                    "name": name, "value": value, "dtype": dtype,
                    "category": category, "min_val": min_val, "max_val": max_val,
                    "description": description, "is_editable": is_editable,
                },
            )
            inserted += 1
        except Exception as e:
            logger.warning("Failed to seed config %s: %s", name, e)

    await session.commit()
    logger.info("Seeded %d config parameters into system_config", inserted)
    return inserted
