-- Migration 039: Trade-quality filters (Week 1-3 plan).
--
-- Adds runtime-tunable system_config rows for the eight new defensive and
-- quality filters. All values match the module-level defaults so applying
-- this migration is behaviour-compatible until an operator changes a row.
--
-- New filters:
--   1. Adaptive pattern blocklist
--   2. Time-of-day entry filter
--   3. Per-symbol loss cooldown
--   4. Smart time-stop
--   5. Daily drawdown circuit breaker
--   6. Multi-timeframe confirmation
--   7. Regime-conditional pattern matrix
--   8. Sector concentration limit
--
-- Idempotent: ON CONFLICT (parameter_name) DO NOTHING.

INSERT INTO system_config
    (parameter_name, parameter_value, data_type, category, default_value, description)
VALUES
-- 1. Adaptive blocklist
('adaptive_blocklist_enabled',         'true', 'bool',   'trade_quality', 'true',
 'Enable rolling-stats pattern blocklist'),
('adaptive_blocklist_lookback_trades', '20',   'int',    'trade_quality', '20',
 'Trades to look back per (pattern, timeframe) for win-rate calc'),
('adaptive_blocklist_min_sample',      '4',    'int',    'trade_quality', '4',
 'Minimum closed trades before blocklist applies'),
('adaptive_blocklist_min_winrate_pct', '20',   'float',  'trade_quality', '20',
 'Auto-disable patterns whose rolling win rate falls below this %'),
('adaptive_blocklist_cooldown_days',   '5',    'int',    'trade_quality', '5',
 'Days a blocked pattern stays blocked before a probe trade'),

-- 2. Time-of-day filter (DEFAULT DISABLED — backtest showed it cost ₹4.8K
--    in late-day winners on the Apr 16-29 sample. Operator can re-enable.)
('time_filter_enabled',     'false', 'bool',   'trade_quality', 'false',
 'Enable time-of-day entry filter'),
('time_filter_entry_start', '09:30', 'string', 'trade_quality', '09:30',
 'No new entries before this IST time'),
('time_filter_entry_end',   '14:30', 'string', 'trade_quality', '14:30',
 'No new entries after this IST time'),

-- 3. Per-symbol loss cooldown
('symbol_cooldown_enabled',        'true', 'bool',  'trade_quality', 'true',
 'Enable per-symbol cooldown after large losses'),
('symbol_cooldown_loss_r',         '1.5',  'float', 'trade_quality', '1.5',
 'Loss in R-multiples that triggers cooldown'),
('symbol_cooldown_loss_pct',       '0.01', 'float', 'trade_quality', '0.01',
 'Loss as decimal fraction of capital that triggers cooldown'),
('symbol_cooldown_days',           '3',    'int',   'trade_quality', '3',
 'Days to lock a symbol after a triggering loss'),

-- 4. Smart time-stop
('smart_time_stop_enabled',          'true', 'bool',  'trade_quality', 'true',
 'Enable momentum-confirmed dead-trade exit'),
('smart_time_stop_min_candles_open', '2',    'int',   'trade_quality', '2',
 'Candles position must be open before smart time-stop applies'),
('smart_time_stop_pnl_band_r',       '0.5',  'float', 'trade_quality', '0.5',
 'Indecisive band size in R for smart time-stop'),

-- 5. Daily drawdown circuit breaker
('daily_drawdown_enabled',     'true',  'bool',  'trade_quality', 'true',
 'Enable daily drawdown circuit breaker'),
('daily_drawdown_loss_pct',    '0.010', 'float', 'trade_quality', '0.010',
 'Daily loss % of capital that halts new entries'),
('daily_drawdown_warning_pct', '0.007', 'float', 'trade_quality', '0.007',
 'Daily loss % of capital that triggers a warning'),

-- 6. MTF confirmation (DEFAULT DISABLED — untested impact on hot-streak data)
('mtf_confirmation_enabled',          'false', 'bool',  'trade_quality', 'false',
 'Enable multi-timeframe confirmation for 5M/15M trades'),
('mtf_confirmation_min_1h_confidence','60',    'int',   'trade_quality', '60',
 '1H confidence required when EMA alignment fails'),

-- 7. Regime-conditional pattern matrix (DEFAULT DISABLED — score nudge could
--    push valid trades below threshold during volatile regimes)
('regime_pattern_score_enabled', 'false', 'bool',  'trade_quality', 'false',
 'Enable regime-conditional confidence adjustment'),
('regime_trending_breakout',     '10',   'int',   'trade_quality', '10',
 'Confidence delta in TRENDING regime for breakout patterns'),
('regime_trending_continuation', '5',    'int',   'trade_quality', '5',
 'Confidence delta in TRENDING regime for continuation patterns'),
('regime_trending_reversal',     '-10',  'int',   'trade_quality', '-10',
 'Confidence delta in TRENDING regime for reversal patterns'),
('regime_ranging_reversal',      '10',   'int',   'trade_quality', '10',
 'Confidence delta in RANGING regime for reversal patterns'),
('regime_ranging_continuation',  '-5',   'int',   'trade_quality', '-5',
 'Confidence delta in RANGING regime for continuation patterns'),
('regime_ranging_breakout',      '-15',  'int',   'trade_quality', '-15',
 'Confidence delta in RANGING regime for breakout patterns'),
('regime_volatile_any',          '-10',  'int',   'trade_quality', '-10',
 'Confidence delta in VOLATILE regime for any pattern'),

-- 8. Sector concentration limit (DEFAULT DISABLED — backtest showed it
--    blocked ₹4.2K of winning trades during sector-wide rallies)
('sector_limit_enabled',           'false', 'bool', 'trade_quality', 'false',
 'Enable sector concentration limit'),
('sector_limit_max_per_sector',    '1',    'int',  'trade_quality', '1',
 'Maximum simultaneous positions per sector'),
('sector_limit_max_per_direction', '2',    'int',  'trade_quality', '2',
 'Maximum simultaneous positions in same direction (LONG or SHORT)')

ON CONFLICT (parameter_name) DO NOTHING;
