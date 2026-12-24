# Architecture

Written from the code graph and then checked against the source, as of commit `ce22d8e`.
It describes what the code **does**, which is not always what its comments or `CLAUDE.md` say.
Nothing here was tested by running the app or calling FYERS. It comes from reading the code.

**This is the code before the `redesign/v1-core` branch.** That branch implements `docs/TARGET_V1_CORE.md`:
items 1–9 and 11 below no longer apply (item 10, no audit record for scan trades, still does), paper, live
and backtest share one exit decision, and ORB, the smart time-stop, `close_orphan` and `sweep_account` are
deleted. The sections below have not been rewritten for it.

## Read this first: things that do not work as described

| # | What | Where |
|---|------|-------|
| 1 | **The global kill switch also stops the 5-minute scan's exit checks** (2R target, 1R partial, trailing stop, software stop, paper exits). Stops at FYERS, the loss monitor and the 15:20 square-off keep running. | `trading_orchestrator.py` `run_live_scan` |
| 2 | **The kill switch is probably not saved across a restart.** It is written with an `UPDATE` to the `system_config` row `kill_switch_global_stop`, and nothing in the repo creates that row. Unless someone added it by hand, the update changes nothing. | `main.py` `_ks_persist` |
| 3 | **If that row does exist and says `true` at startup, no scheduled job starts at all**: no loss monitor, no stop watchdog, no square-off, no daily login. "Resume" clears the flag but does not start the scheduler. | `main.py` `if not kill_switch._global_stop` |
| 4 | **Per-account stops are never saved.** A restart clears them. | `kill_switch.restore_from_db` is passed an empty set |
| 5 | **Turning live trading off also turns off the scan's exit checks for open live positions.** | `_execute_paper_scan`, `if live_mode_active` |
| 6 | **The bullish/bearish regime gate never blocks anything.** The stored regime is `TRENDING`, `RANGING`, `VOLATILE` or `NEUTRAL`. The gate compares it with `BULLISH` and `BEARISH`. | `_execute_paper_scan`, "Task 5" |
| 7 | **The 30-minute event blackout does nothing.** It reads a table, `upcoming_events`, that no schema creates. The error is logged only at debug level. | `_execute_paper_scan`, "Task 6" |
| 8 | **The ORB breakout signal cannot fire.** Nothing calls the function that writes `orb_ranges`. | `orb_range_service.capture_and_store` |
| 9 | **Weights and pattern settings saved in the database are not used by the scan.** It builds the scorer and the pattern detector with built-in defaults. | `_execute_paper_scan` |
| 10 | **The scan writes no audit record for trades or skips.** The audit page has no trade decisions, and the dashboard's "why did we enter" view has no data. | the only writer of `TRADE_ENTRY` is unused code |
| 11 | **Startup closes FYERS positions we have no record of**, with a market order. This includes a position you opened by hand, unless the symbol has an order in doubt or a working order that is not ours. | `crash_recovery._reconcile` → `close_orphan` |

## The big picture

```
FYERS candles ─► regime ─► patterns ─► filters ─► confidence score ─► more filters
                                                                          │
                          paper position ◄── paper ┐                      ▼
                                                   ├── plan_trade (risk + charges gate, per account)
   preflight ─► orders.send ─► FYERS ◄── live ─────┘
                     │
                     └─► stop-loss at FYERS ─► watched every 20 s ─► close
                                                                      │
                              dashboard ◄── REST polling + /ws/positions
```

One process does everything. FastAPI serves the API, and an APScheduler inside it runs the jobs.
A lock file (`/tmp/stock_automation_startup.lock`) lets only one worker start them.
PostgreSQL holds state. An append-only file, the order journal, backs up order state.

### Startup order (`backend/main.py`)

1. Check that only `services/orders.py` can reach FYERS order endpoints. A failure stops startup.
2. Log in every active account.
3. Seed config if `system_config` is empty.
4. Crash recovery: compare our positions with FYERS (see item 11).
5. Re-check symbol holds and take the "carried in" snapshots.
6. Build the orchestrator, wire its callbacks, start the scheduler (unless the kill switch is on).
7. Send a "service restarted" alert.

## The layers

### 1. FYERS data

- `services/account_auth_manager.py` logs in up to 5 accounts, each on its own.
- Every FYERS client outside `orders.py` is read-only (`ReadOnlyFyers`).
- **There is no Zerodha failover.** `broker_manager.py` and `zerodha_client.py` exist, but the app never imports them.
- `services/fyers_rate_limiter.py` paces calls.
- The scan makes **one** history call per symbol (5-minute candles) and builds 15M, 1H and 4H
  from it (`_fetch_scan_candles`). Unfinished candles are dropped.
- Data is **polled**. The market-data, depth and order websocket managers exist, but nothing
  starts them. The scan's order-flow score uses a REST depth call, or a candle estimate.

### 2. Market regime

`_execute_regime_check`, every 15 minutes, on the Nifty 50 index. ADX and ATR decide
`TRENDING`, `RANGING`, `VOLATILE` or `NEUTRAL`, saved to `market_regime_log`.
The VWAP input is a fixed 0.5.

The scan uses the latest value to nudge the score up or down (`core/regime_pattern_score.py`).
The hard directional gate does nothing (item 6).

### 3. Universe and patterns

- About 80 symbols, or 30 F&O midcaps (dashboard toggle), less a hardcoded banned list.
- In the scan, the 9:10 stock selection only changes the **order** of symbols. It adds and removes none.
- `core/pattern_detector.py` checks single, two and three candle patterns on the last three
  completed candles of 1H, 15M and 5M. Its chart-pattern methods are not called by the scan.
- Duplicates keep the highest timeframe.

### 4. Filters before scoring

In this order:

1. Invalid entry or stop, or neutral direction.
2. Banned patterns (3, hardcoded) and banned timeframes. **5M is banned**, so 5M patterns are found and then dropped.
3. Adaptive blocklist: pattern and timeframe pairs with a poor recent win rate.
4. Volume: the last candle needs 1.5 times the 10-candle average.
5. Regime gate (inactive, item 6).
6. Event blackout (inactive, item 7).

Before any symbol is looked at, the whole entry phase can be skipped: past 15:00, outside
09:30–14:30 (`core/time_filter.py`), or a high-impact event in `event_calendar` (`core/event_gate.py`).
A symbol can also be skipped after a recent big loss (cooldown).

### 5. Confidence score

`core/dimension_integration_engine.py` gives 0–100 from six parts:

| Part | Weight | Where the raw number comes from |
|------|--------|---------------------------------|
| Order flow | 30% | `core/obi_service.py`, or `_candle_order_flow_score` |
| EMA | 20% | `_compute_indicators` (in the route file) |
| RSI | 15% | same |
| MACD | 15% | same |
| Support/resistance + VWAP | 10% | same |
| FII/DII | 10% | `core/fii_dii_bias.py` + `core/fii_dii_adjustment.py` |

A missing part's weight is shared among the rest. The score is then adjusted for regime,
sector money flow and volume profile.

The bar to trade is the account's `confidence_threshold` (default 70).

### 6. Filters after scoring

- For 15M signals: the 1H chart must agree (`core/mtf_confirmation.py`).
- For 1H signals: price must be on the right side of the 4H 20-EMA.
- Per account: sector and direction limits (`core/sector_limits.py`), symbol not already held,
  not stopped for having no price, and a live price available.

### 7. Risk and charge gate

`core/trade_gate.py:plan_trade` (179 lines, no I/O). For each account it either returns a
`TradePlan` (size, target, expected profit and loss after charges) or a `Skip` with a reason.

1. Stopped for the day, unknown P&L, low confidence, too many positions or trades, price already past the stop.
2. Size: as large as capital per trade allows, then down until the loss at the stop fits the maximum risk.
3. Worth it after charges: minimum net profit and minimum net reward-to-risk.
4. Losing this trade must not break the daily loss limit.

Its limits come only from the account's Trading Settings (one PAPER row, one LIVE row).

### 8. Orders

Paper: `_place_paper` claims the signal and writes a `PaperPosition`. No slippage is applied to the fill.

Live: `_place_live` → `core/live_preflight.py` → `core/live_executor.py` → `services/orders.py`.

Preflight, in order: `ALLOW_LIVE_TRADING`, the dashboard toggle, confidence, trade value,
today's realised loss, kill switch, login, 09:30–14:45 window.

## Scheduled jobs

All times IST. "Trading days" means the job does nothing on weekends and NSE holidays.

| When | Job | Days | What it does |
|------|-----|------|--------------|
| Every 20 s, 09:15–15:30 | loss limit monitor | trading | snapshots, settle unfinished orders, daily loss limit, quote outage, stop watchdog, holds. After 15:20 retries the square-off. |
| 08:45 | symbol master | all | loads tick sizes (also once at startup) |
| 09:00 | daily login | all | new FYERS tokens |
| 09:10 | stock selection | trading | ranks Nifty 50, writes `daily_watchlist` |
| Every 15 min | regime check | trading | section 2 |
| Every 5 min, at :05 s | scan | trading | manage open positions, then look for new ones |
| 15:20 | square-off | all | closes all paper and live positions |
| 16:00 | journal rotation | all | archives a finished order journal |
| 19:00 | FII/DII scrape | trading | stores the day's flows |

Also running outside the scheduler: a 1-second "exit monitoring" loop that **does nothing**
(its body is `pass`), and the `/ws/positions` push to each open dashboard.

There is no 9:15 websocket subscribe and no 9:15–9:45 ORB capture job.

A scan takes about 2 minutes and never overlaps itself. So the software target, partial and
trailing checks run about once every 5 minutes. Only the stop at FYERS acts in between.

## The life of a live order

### Order states (`order_intents`, defined in `services/orders.py`)

```
CREATED ─► SENDING ─► ACCEPTED ─► FILLED | CANCELLED | RESOLVED
   │          ├─────► REJECTED
   │          └─────► UNKNOWN ─► ACCEPTED | REJECTED | FILLED | CANCELLED | RESOLVED
   └────────────────► CANCELLED   (never sent)
```

States only move forward. "In doubt" means `UNKNOWN`, or `ACCEPTED` with a cancel FYERS never confirmed.

### Entry

1. **Claim the signal** (`signal_claims`), so one signal trades once.
2. **Save the stop and the emergency exit first**, so they can be sent even if the database then fails.
3. **`orders.send` the market entry.** It refuses if: FYERS was not readable since restart,
   the account is not connected, live is not allowed, the kill switch is on, or the symbol has
   an order in doubt or a hold. It writes the database row and the journal line, then makes **exactly one attempt**.
4. **No clear answer:** look for the order by its tag. Still not found means `UNKNOWN`. It is never sent again.
5. **Wait up to about 3 s** for FYERS to show the fill.
6. **`orders.send_stop`** places an SL-M stop. It is refused if the stops would exceed what is held.
   - Entry only partly filled: cancel the rest, place one stop for the filled part.
   - Stop rejected: emergency market exit, unless another stop is already working.
   - Stop unknown: keep the position and let recovery attach it.
7. **Write the `Position` row.** If that fails the orders stay live, and recovery records the position later.

### While it is open

- The stop rests at FYERS. FYERS may hold our SL-M as a stop-limit with a limit about 1.5% away.
- Every 20 s the watchdog compares that stop with what we expect.
- Every 5 min the scan checks: software stop, 2R target, half off at 1R (if set), trailing stop.
- Every 20 s the loss monitor can close everything for the account.

### Close (`_close_live_position`, the main path)

1. Refuse if the symbol is held.
2. Settle any earlier exit order.
3. Read FYERS' net quantity. If unreadable or on the opposite side, send nothing.
4. Refuse if you placed your own stop in FYERS.
5. Save the close order and a replacement stop.
6. Cancel the stop and wait until FYERS **shows** it ended.
7. Send a market close, never for more than is held.
8. Rejected or partly filled: put a stop back. Unknown answer: send nothing more and alert.

Callers: scan, square-off, loss monitor, watchdog, per-account kill switch, manual close, recovery.

Three other paths also send closes: the emergency exit in `live_executor.py`, the orphan close
in `order_recovery.py`, and the admin's one-share live test.

### Kill switch

- **Global** (`/trading/killall`): blocks new live entries. Closes nothing. Also stops the scan (item 1).
- **Per account:** blocks new live entries **and closes that account's positions**, then closes
  anything else at FYERS for that account.

## Stop management layer

About 5,200 lines.

### `services/orders.py` — 2,948 lines

The only code that can send, change or cancel an order.

| Part | What it does |
|------|--------------|
| SDK seal (`_vault`, `_seal*`, `verify_sealed`) | blocks any other route to the FYERS order endpoints |
| `send`, `send_stop`, `cancel`, `cancel_and_confirm`, `modify_stop` | the only order actions. Stops only tighten. |
| `IntentStore`, state machine, `in_doubt` | order rows and the one definition of "in doubt" |
| Journal (`_append`, `journal_in_doubt`, `replay_journal`, `rotate_journal`) | file backup of orders and holds for when the database is down |
| Symbol holds (`set_hold`, `release_hold`, `known_hold`) | freeze a symbol whose stop does not match its position |
| Held quantity (`ensure_snapshot`, `judge_held`, `cross_check`, `held_from_fyers`) | what the account carried in plus today's fills, checked against FYERS positions |
| Stop checks (`stop_room`, `stop_lock`, `stop_row`, `stop_protects`, `limit_breached`) | is there room for a stop, and is this one protecting |

### `services/order_recovery.py` — 1,082 lines

Settles what is unfinished. Every 20 s and at startup.

| Part | What it does |
|------|--------------|
| `reconcile_account` | first read of FYERS after a restart. Nothing is sent until it works. |
| `resolve_orders`, `_resolve_entry`, `_resolve_exit` | find out what happened to each open order. A filled, unrecorded entry gets a stop and a row. |
| `_watch_quarantined`, `_watch_lost` | keep looking for orders you resolved as not filled or never arrived |
| `alert_unprotected`, `live_stop_ids` | which positions have no stop (the red banner) |
| `never_arrived_problems`, `manual_stops` | rules for placing a stop beside a lost order, and spotting stops you placed yourself |
| `close_orphan`, `sweep_account` | close FYERS positions we have no record of |

### `services/stop_watchdog.py` — 767 lines

Every 20 s, live accounts only.

| Part | What it does |
|------|--------------|
| `check_stops` | per position: wrong side, wrong trigger or limit, too small, too large. Closes if price has gone past a stop-limit's limit (at most 3 tries). |
| `_sweep_stops` | starts from FYERS' order book: cancels our stops that do not fit what is held, or that have nothing to protect |
| `_cancel_oversized`, `_place_again` | cancel, hold the symbol, and place one correct stop where allowed |
| `_settle_holds`, `sweep_holds` | release a hold only when FYERS shows it is safe |
| `take_snapshots` | the morning "carried in" record |

### `core/live_executor.py` — 392 lines

One job: turn an approved trade into an entry, a stop and a `Position` row (`execute_live_trade`,
`protect_entry`), with the partial-fill and rejected-stop cases above.

## Data flow to the dashboard

The React app (`frontend/src`) mostly **polls** REST endpoints. Vite proxies `/api` and `/ws`.

| On screen | Endpoint | Refresh | Source |
|-----------|----------|---------|--------|
| Open positions | `/ws/positions` | 1 s | `positions` table + FYERS positions we have no row for (cached 15 s) |
| No-stop-loss banner | `/orders/unprotected` | 10 s | stop rows and symbol holds |
| Unresolved orders | `/orders/unresolved` | 15 s | `order_intents` |
| Today's P&L and limits | `/trading-settings/today` | 15 s | `services/trading_account.py` |
| Paper trading | `/paper-trading/*` | 15 s | `paper_positions` |
| Kill switch, status | `/system/status` | 5 s | in-memory switch + database |
| Mode banner | `/config`, toggles | 30 s | `system_config` |
| Trade history | `/trades` | on open | closed **live** positions only |
| Watchlist, regime, FII/DII | `/watchlist`, `/market-regime`, `/fii-dii` | on open or 15 s | their tables |
| Audit trail | `/audit` | on open | `audit_log` (no trade decisions, item 10) |

The root `/ws` socket only says "connected". On the status page, `market_data_ws` is the fixed
text `"connected"`, not a real check.

Settings pages that save values **no trading code reads**: per-account config
(`account_config`), and capital deployment phases (20/40/70/100%). Neither changes trade size.

## Where the design is tangled

### Why does `RiskManager` bridge so many communities?

It looks central but is not. Of its 187 links in the graph:

| Links | From |
|-------|------|
| 165 | tests |
| 16 | its own methods |
| 3 | `trading_orchestrator.py` |
| 2 | `main.py` |
| 1 | `confidence_engine.py` |

Two reasons:

1. **One class holds many unrelated jobs**: sizing, symbol allocation, open-position limits,
   capital cache, stop-loss price, trailing stop, time exit, cooldown, profit target, trade
   count, daily loss. Each has its own test group, so the graph sees many communities.
2. **Nothing in the running app uses it.** `main.py` creates it and gives it to the orchestrator.
   The orchestrator calls it only inside `on_candle_close`, which **nothing calls**. The real
   scan is in `api/routes/paper_trading.py`.

So it is 1,728 lines of old design next to the real one. The danger is that someone "fixes" a
rule there and nothing changes.

The same is true of the orchestrator's `on_candle_close`, `_execute_trade` and `_monitor_exits`.

### Is trades sizing done anywhere besides `plan_trade`?

| Place | Sizes how | Used? |
|-------|-----------|-------|
| `core/trade_gate.py:plan_trade` | capital per trade, max risk, charges | **yes**: every paper and live scan entry |
| `core/backtest_engine.py` (about line 250) | risk % ÷ stop distance, no charge filter | **yes**, by the Backtesting page. Backtest sizes and results do not match what the live system would do. |
| `core/risk_manager.py:calculate_position_size` | 1% risk rule × confidence × event multipliers | no (only from the unused `on_candle_close`) |
| `services/live_test_order.py` | always 1 share | yes, admin test only |

For scanned paper and live trades, the answer is **no**. `plan_trade` is the only sizer.
The event gate only passes it a multiplier. Preflight re-checks the value but does not resize.

### One rule, more than one place

Ordered by how much it could cost. "Dead" means the running app never uses that copy.

| Rule | Copies | Problem |
|------|--------|---------|
| **Stop, target, partial and trailing exits** | scan paper block; scan live block; stop at FYERS; watchdog `STOP_SKIPPED`; `risk_manager.py`, `exit_manager.py`, `one_r_profit.py`, `breakeven_manager.py` (all dead) | paper and live are two hand-written copies. The smart time stop exists for paper only, so paper results do not predict live. |
| **2R target** | `TARGET_R` in `trade_gate.py`; paper uses it; live has a literal `2.0` | changing `TARGET_R` would not change live exits |
| **What does FYERS hold?** | `orders.positions_net`, `orders.held_from_fyers`, `order_recovery.broker_positions`, `order_recovery.position_row`, `paper_trading._broker_net_qty`, `crash_recovery._get_broker_positions`, `positions._fetch_broker_positions_uncached` | they treat a missing row differently (unknown in one, zero in another) |
| **What happened to this order?** | `orders.find`, `orders.order_by_id`, `orders.stop_row`, `paper_trading._order_state` | four order-book readers |
| **Sending a close** | `_close_live_position`, `_emergency_exit`, `_close_orphan`, live test | each has its own safety checks |
| **Daily loss limit** | `loss_limit.py` (net, with open positions); `plan_trade` (would this trade break it); preflight (gross, closed only); `DailyPnLTracker`, `daily_drawdown.py` (dead) | preflight can disagree with the monitor |
| **Today's P&L** | `trading_account.load_state`, `live_preflight.fetch_today_realised_pnl`, `system.py` status | gross in one, net in the others |
| **Entry time window** | time filter 09:30–14:30; preflight 09:30–14:45; hardcoded 15:00; `NEW_TRADE_CUTOFF` 15:00 (dead) | the narrowest one wins, so live stops at 14:30 |
| **Confidence threshold** | settings in `plan_trade`; scan's early cut; preflight; fixed 70 for ORB; 60/70 labels in the scorer; `confidence_engine.py` | |
| **Events** | `event_gate.py` (`event_calendar`); blackout (`upcoming_events`, broken); `event_adjustment_service.py` (dead: an event's confidence adjustment is never applied) | three readers, one works |
| **Regime gate** | inline gate (broken); ORB's own copy (broken); `regime_pattern_score.py`; `pattern_filter.py` (dead) | only the score nudge works |
| **Indicators** | `_compute_indicators` in the route; the scorer classes in `core/indicators/` (dead) | the tested scorers are not the ones used |
| **Stock selection** | `_execute_stock_selection` in the route; `core/stock_selector.py`, 1,167 lines (dead) | same |
| **Kill switch check** | orchestrator, `_place_live`, preflight, `orders.send` | manual "run scan" can still open **paper** trades while the switch is on |

### Code the app never imports

25 modules, about 6,800 lines of about 39,000, are not imported by anything `main.py` loads.
The largest are `stock_selector.py`, `exit_manager.py`, `vwap_engine.py`, `one_r_profit.py`,
`volume_profile_scorer.py`, `breakeven_manager.py`, `sr_vwap_combined_scorer.py`. Many have
thorough tests, so a green test run says little about them.

`RiskManager` is not in that count: it is imported and created, then never used.

### The root cause

The system was built as tested engines under `core/`. The scan was then written separately
inside a route file, now over 3,000 lines, with its own inline versions. The old engines were
never removed or connected.

In order of value:

1. Fix items 1–5 above. They affect real money.
2. For each duplicated rule, keep one copy and delete the rest. Deleting dead code is the cheapest step.
3. Move the scan and the exit rules out of the route file, so paper and live share one exit function.
4. Either connect the broken filters (items 6–9) or remove them and their settings.

## Related documents

- `tests/ORDER_PATH_MAP.md` — every path to a FYERS order.
- `CLAUDE.md` — the detailed stop and hold rules. Its pipeline and schedule sections are out of date in places listed above.
