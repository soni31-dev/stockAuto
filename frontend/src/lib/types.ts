export interface Account {
  id: string
  account_name: string
  broker: string
  fyers_app_id: string
  api_key: string
  api_secret: string
  fyers_id: string
  has_totp: boolean
  capital_amount: string
  is_active: boolean
  auth_status: string
  has_refresh_token: boolean
  created_at: string
  updated_at: string
}

export interface AccountListResponse {
  accounts: Account[]
  count: number
}

export interface AccountCreatePayload {
  account_name: string
  broker: string
  fyers_app_id: string
  api_key: string
  api_secret: string
  fyers_id: string
  totp_secret: string
  pin: string
  capital_amount: number
}

export interface AccountUpdatePayload {
  account_name?: string
  fyers_app_id?: string
  api_key?: string
  api_secret?: string
  fyers_id?: string
  totp_secret?: string
  pin?: string
  capital_amount?: number
  is_active?: boolean
}

export interface LoginResponse {
  access_token: string
  token_type: string
  expires_in: number
}

export interface Position {
  id: number
  symbol: string
  timeframe: string
  direction: 'LONG' | 'SHORT'
  entry_price: number
  current_price: number | null
  quantity: number
  unrealized_pnl: number | null
  realized_pnl: number | null
  sl_price: number
  confidence_score: number | null
  pattern_detected: string | null
  status: 'ACTIVE' | 'PARTIAL_EXIT' | 'CLOSED'
  account_id: string
  // The stop-loss working at FYERS: ours, accepted, and not cancelled, filled
  // or UNKNOWN. sl_price is only the planned price.
  stop_loss_live: boolean
  stop_loss_order_id: string | null
  // What FYERS last showed for it: 3 = SL-M, 4 = stop-limit with this limit.
  stop_loss_type?: number | null
  stop_loss_limit?: number | null
  // A stop-loss you placed yourself in the FYERS app: working, and never
  // modified or cancelled by this app.
  stop_loss_manual?: boolean
}

// A working FYERS order this app did not place: shown, never touched.
export interface OutsideOrder {
  account_id: string
  order_id: string
  symbol: string
  side: 'BUY' | 'SELL'
  quantity: number
  price: number | null
}

export interface PositionListResponse {
  positions: Position[]
  count: number
  outside_orders?: OutsideOrder[]
}

export interface PositionsWebSocketMessage {
  positions: Position[]
  outside_orders?: OutsideOrder[]
  timestamp: string
}

export interface DimensionScores {
  order_flow: number | null
  ema: number | null
  rsi: number | null
  macd: number | null
  sr_vwap: number | null
  fii_dii: number | null
}

export interface ConfidenceBreakdownResponse {
  position_id: number
  final_score: number
  dimension_breakdown: DimensionScores
  dimension_weights: DimensionScores
  raw_scores: DimensionScores
  dimensions_available: number
  dimensions_missing: string[]
  pattern_detected: string | null
  entry_reasoning: string | null
}

export interface ConfigParameter {
  parameter_name: string
  parameter_value: string
  data_type: 'int' | 'float' | 'bool' | 'string' | 'json'
  category: string
  min_value: number | null
  max_value: number | null
  default_value: string
  description: string | null
  is_editable: boolean
}

export interface ConfigResponse {
  categories: Record<string, ConfigParameter[]>
}

export interface ConfigUpdatePayload {
  parameters: { parameter_name: string; parameter_value: string }[]
}

export interface Trade {
  id: number
  symbol: string
  timeframe: string
  direction: 'LONG' | 'SHORT'
  pattern_detected: string | null
  confidence_score: number | null
  entry_price: number
  exit_price: number | null
  quantity: number
  pnl: number | null // before charges
  charges: number | null
  net_pnl: number | null
  pnl_pct: number | null
  duration_seconds: number | null
  exit_reason: string | null
  opened_at: string
  closed_at: string | null
  account_id: string
}

export interface TradeListResponse {
  trades: Trade[]
  total_count: number
  page: number
  page_size: number
  total_pages: number
}

export interface TradeDetail extends Trade {
  dimension_breakdown: DimensionScores | null
  entry_reasoning: string | null
}

export interface TradeFilters {
  date_from?: string
  date_to?: string
  symbol?: string
  pattern?: string
  outcome?: string
  timeframe?: string
}

export interface SystemStatusResponse {
  status: string
  version: string
  uptime_seconds: number
  database: string
  database_health: string
  order_websockets: Record<string, unknown>
  broker_api: string
  market_data_ws: string
  kill_switch_status: Record<string, unknown>
  daily_pnl: number
  open_positions_count: number
  timestamp: string
}

export interface AlertEntry {
  id: number
  event_type: string
  event_description: string
  symbol: string | null
  timeframe: string | null
  logged_at: string
}

export interface CalendarEvent {
  id: string
  event_type: string
  event_date: string
  event_time: string | null
  symbol: string | null
  risk_level: string
  confidence_adjustment: number
  position_size_multiplier: number
  trading_enabled: boolean
  notes: string | null
  is_recurring: boolean
  recurrence_pattern: string | null
  created_at: string
  updated_at: string
}

export interface CalendarEventListResponse {
  events: CalendarEvent[]
  count: number
}

export interface BacktestConfig {
  start_date: string
  end_date: string
  initial_capital: number
  symbols: string[]
  confidence_threshold: number
  max_positions: number
  risk_per_trade: number
  pattern_filters: string[]
}

export interface PatternStats {
  pattern: string
  trades: number
  win_rate: number
  avg_pnl: number
  total_pnl: number
}

export interface SymbolStats {
  symbol: string
  trades: number
  win_rate: number
  avg_pnl: number
  total_pnl: number
}

export interface EquityCurvePoint {
  date: string
  capital: number
}

/** One account's result from POST /accounts/reconnect-all. */
export interface ReconnectOutcome {
  account_id: string
  account_name: string
  success: boolean
  has_totp: boolean
  auto_activated: boolean
  error: string | null
}

/** Summary returned by the paper-trading scan endpoint. */
export interface PaperScanResult {
  symbols_scanned?: number
  patterns_found?: number
  trades_opened?: number
  trades_skipped?: number
  skipped_reasons?: string[]
  positions_updated?: number
  positions_closed?: number
  errors?: string[]
}

/** Headline metrics — returned nested under `overall` or flat at the top level. */
export interface BacktestOverallStats {
  total_trades?: number
  winning_trades?: number
  losing_trades?: number
  win_rate?: number
  total_pnl?: number
  avg_pnl?: number
  avg_pnl_per_trade?: number
  max_drawdown?: number
  max_drawdown_pct?: number
  max_drawdown_amount?: number
  sharpe_ratio?: number
  max_consecutive_wins?: number
  max_consecutive_losses?: number
}

/** One row of a per-pattern / per-symbol / per-timeframe breakdown. Field names
 *  vary across backend versions, hence the several optional aliases. */
export interface BacktestStatBucket {
  total_trades?: number
  trades?: number
  win_rate?: number
  avg_pnl?: number
  avg_pnl_per_trade?: number
  total_pnl?: number
}

export interface BacktestResults extends BacktestOverallStats {
  // API returns nested structure with 'overall', 'per_pattern', etc.
  overall?: BacktestOverallStats
  per_pattern?: Record<string, BacktestStatBucket>
  per_timeframe?: Record<string, BacktestStatBucket>
  by_pattern?: Record<string, BacktestStatBucket>
  by_symbol?: Record<string, BacktestStatBucket>
  equity_curve?: EquityCurvePoint[]
  pattern_stats?: PatternStats[]
  symbol_stats?: SymbolStats[]
}

export interface BacktestJob {
  id: string
  name: string
  status: 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED'
  config: BacktestConfig
  results: BacktestResults | null
  error_message: string | null
  created_at: string
  completed_at: string | null
}

export interface BacktestJobListResponse {
  jobs: BacktestJob[]
  count: number
}

export interface PaperPosition {
  id: number
  account_id: number
  symbol: string
  timeframe: string
  direction: 'LONG' | 'SHORT'
  quantity: number
  entry_price: number
  current_price: number | null
  stop_loss: number | null
  status: string
  pnl: number | null
  pnl_percent: number | null
  pattern_name: string | null
  confidence_score: number | null
  entry_time: string | null
  exit_time: string | null
  exit_reason: string | null
}

export interface PaperPositionListResponse {
  positions: PaperPosition[]
  count: number
}

export interface AccountFunds {
  account_id: string
  available_balance: number
  used_margin: number
  total_balance: number
  raw: Array<{ id: number; title: string; equityAmount: number }>
}

export interface TradingProfile {
  total_capital: number
  max_capital_per_trade: number
  min_trade_value: number
  daily_loss_limit: number
  max_risk_per_trade: number
  max_open_positions: number
  max_trades_per_day: number
  min_net_profit: number
  min_net_rr: number
  confidence_threshold: number
  partial_exit_1r: boolean
  target_r: number
  trailing_enabled: boolean
  updated_by: string
  updated_at: string
}

export interface TradingSettingsAccount {
  account_id: string
  account_name: string
  paper: TradingProfile | null
  live: TradingProfile | null
  available_funds: number | null
  funds_error: string | null
}

export interface TradingSettingsResponse {
  active_mode: 'PAPER' | 'LIVE'
  is_admin: boolean
  default_confidence: number
  labels: Record<string, string>
  accounts: TradingSettingsAccount[]
}

export interface AccountToday {
  account_id: string
  account_name: string
  mode: 'PAPER' | 'LIVE'
  settings_missing: boolean
  pnl_known: boolean // false: an open position has no live price
  net_pnl: number | null
  charges: number | null
  loss_limit: number | null
  loss_limit_used: number | null
  trades_today: number
  max_trades: number | null
  open_positions: number
  max_open_positions: number | null
  halted: boolean
  halt_reason: string | null
  without_price: string[]
  stopped_symbols: string[]
}

export interface UnresolvedOrder {
  tag: string
  account_id: string
  symbol: string
  purpose: 'ENTRY' | 'STOP_LOSS' | 'CLOSE'
  sent_at: string
  quantity: number
  side: 'BUY' | 'SELL'
  needs_you: boolean // false while the app is still looking for it
}

/** An open live position with no stop-loss at the broker. */
export interface UnprotectedPosition {
  position_id: number
  account_id: string
  symbol: string
  direction: 'LONG' | 'SHORT'
  quantity: number
  unresolved_order: boolean
  warning: string
  // Its stop-loss covers less than the position: this many shares have none.
  uncovered_quantity?: number
  // Its stop-loss is larger than the position: nothing is sent in the symbol.
  stop_too_large?: boolean
  // Its oversized stop-loss was cancelled: a new one may cover this many shares.
  held_quantity?: number
  // That stop-loss filled during the cancel: the position may be reversed.
  reversed?: boolean
  // Its stop-loss at FYERS is not the one we expect (wrong side or trigger): why.
  not_protecting?: string
}

/** A symbol nothing is sent in until FYERS shows it settled. */
export interface HeldSymbol {
  account_id: string
  symbol: string
  state: 'OVERSIZED' | 'NO_STOP' | 'REVERSED'
  why: string
  since: string | null
  from_an_earlier_day: boolean
  // Only the order journal has it (its database row was never written).
  journal_only: boolean
  warning: string
}

/** What FYERS shows for a held symbol, and why its hold may not be released (or null). */
export interface HoldReleasePreview {
  hold: HeldSymbol
  fyers: FyersSnapshot & { holdings: Record<string, unknown>[] | null }
  problem: string | null
  confirm: string
}

/** What FYERS showed for a stock. Information only: its books can lag. */
export interface FyersSnapshot {
  read_at: string
  note: string
  orders: Record<string, unknown>[] | null
  trades: Record<string, unknown>[] | null
  position: number | null
  error?: string
}

/** What a manual close / stop-loss would send, from FYERS just now. */
export interface ManualPlan {
  position_id: number
  symbol: string
  direction: 'LONG' | 'SHORT'
  has_stop_loss: boolean
  fyers_quantity: number | null
  quantity: number
  problem: string | null
  close_confirm: string
  stop_confirm: string
  released_if_confirmed: string[]
  fyers: FyersSnapshot
}
