# Order path map: every way an order reaches FYERS

Branch `fix/audit-findings`. Built from the commit that adds this file. The
Graphify code graph was rebuilt from a clean working tree at that commit
(`graphify update .`, code-only AST; it doesn't record a SHA, so the tree was
checked clean and `git rev-parse HEAD` noted when it was built). Paper/test
only: nothing here was run against real FYERS.

## 1. The FYERS order endpoints, and who may call them

| Endpoint (FYERS SDK) | Our client method | Called only from |
|---|---|---|
| `place_order` | `FyersAuthManager.place_order` `fyers_client.py:375` (one attempt) | `orders.send` `orders.py:837` |
| `update_order` (modify) | `FyersAuthManager.modify_order` `fyers_client.py:415` (one attempt; was 3) | `orders.modify_stop` `orders.py:919` |
| `cancel_order` | `FyersAuthManager.cancel_order` `fyers_client.py:450` | `orders.cancel` `orders.py:896` |
| `exit_positions` | **removed** (was `fyers_client.py:492`) | nothing |
| `convert_position`, basket, multileg, GTT | none | nothing |
| raw HTTP | none: `fyers_auto_login.py` posts only to the login/token URLs; `symbol_master.py` downloads the public symbol list | |

Zerodha (`zerodha_client.py`) and `BrokerManager` have no order methods at all.
`fyers_rate_limiter.py` only names the order calls (so the data budget never
delays them); it calls none of them.

**Enforced by `tests/test_order_path_guard.py`.** It fails if any code
outside those three functions uses an order endpoint (by attribute or by name
string), if `exit_positions` or any other order method comes back on the
client, if anything posts to a FYERS order URL, if a `FyersModel` is built
anywhere new, or if `orders.send` loses a guard or sends before journaling.

## 2. The guarded functions (`backend/services/orders.py`)

| Function | What every call gets |
|---|---|
| `send` `:763` (new orders) | ENTRY: `new_orders_blocked` `:750` (ALLOW_LIVE_TRADING, kill switch) · saved first (`store.record`, so a CLOSE hits the DB unique indexes `one_active_close_per_position` / `_per_symbol`) · `CREATED→SENDING` once (`store.attempted`; never twice) · journaled and fsynced (file + directory) · one attempt · lost answer = UNKNOWN, never resent |
| `cancel` `:884` | journaled (`CANCEL <id>`) first, else not sent · one attempt · logged with the reason |
| `modify_stop` `:902` | only a STOP_LOSS of ours that FYERS ACCEPTED (never a close, an entry, or an order in doubt) · journaled (`MODIFY <id>`) first · one attempt |

Cancels and stop moves aren't stopped by ALLOW_LIVE_TRADING or the kill switch:
they can't open a position, and closes and protection depend on them.

## 3. Bypasses found (CRITICAL) and fixed

| Where (before) | What | Fix |
|---|---|---|
| `paper_trading.py:2174`, `:2194` (live trailing stop) | `modify_order` straight to FYERS: no journal, no state check, **retried up to 3 times**, and `sl_order_id` can be a working *close*, which it would have turned into a stop. The new stop price was saved even when FYERS refused it. | `_trail_live_stop` `paper_trading.py:1028` → `orders.modify_stop`; price saved only once FYERS accepts |
| `paper_trading.py:1124` (any close: standing exit) | `cancel_order` direct | `orders.cancel` `:1148` |
| `paper_trading.py:1287` (partial exit not filled) | `cancel_order` direct | `orders.cancel` `:1312` |
| `order_recovery.py:298` (leftover stop) | `cancel_order` direct | `orders.cancel` `:298` |
| `order_recovery.py:346` (two exit orders) | `cancel_order` direct | `orders.cancel` `:344` |
| `order_recovery.py:605` (orphan's stop) | `cancel_order` direct | `orders.cancel` `:607` |
| `live_test_order.py:133`, `:153` | `cancel_order` direct | `orders.cancel` |
| `fyers_client.py:492` `exit_positions` | close-everything in one untagged call (not called yet, but available) | removed |

`place_order` had no bypass: `orders.send` was already its only caller.

## 4. Call map: entry point → … → FYERS

Observed, not inferred: a pytest plugin wrapped `orders.send`, `cancel` and
`modify_stop` and recorded the real call stack of every order the test suite
sent (646 calls). "Tests" = tests that took that exact path; examples given.
Every path ends in one of the three guarded functions, and from there in the
one client method above.

### Scheduler jobs (wired in `main.py` lifespan → `TradingOrchestrator`)

| Entry | Path | → | Tests |
|---|---|---|---|
| Scan (each candle) `_execute_paper_scan` `paper_trading.py:1726` | → `_place_trade` → `_place_live` `:1652` (preflight: master switch, kill switch, …) → `execute_live_trade` `live_executor.py:151` | `send(ENTRY)` | 1 · `test_order_paths_e2e::test_a_live_day_sends_everything_through_orders`; 120 more call `execute_live_trade` directly (`test_live_trading_path`, `test_order_safety`) |
| | … → `execute_live_trade` → `protect_entry` `:215` | `send(STOP_LOSS)` | 1 (live day) + 100 direct |
| | … → `protect_entry` → `_emergency_exit` `:117` (stop refused) | `send(CLOSE)` | 6 direct · `test_live_trading_path::test_sl_rejected_triggers_emergency_exit` |
| | → `_close_live_position` `:1052` → `_close_live` `:1082` (stop hit, 2R target, partial) | `send(CLOSE)` | 3 · `test_order_paths_e2e::test_the_live_scan_manages_a_position_through_orders[stop hit / 2R / partial]` |
| | … → `_close_live` → `clear_standing_exit` (its stop first) | `cancel` | 3 (same) |
| | … → `_finish_partial_exit` → `_replace_protective_sl` `:1418` (stop for the rest) | `send(STOP_LOSS)` | 1 (same, partial) |
| | → `_trail_live_stop` `:1028` | `modify_stop` | 1 · `…[trailing]`; 5 direct · `test_order_paths::TestTrailingStop` |
| Square-off 15:20 `_execute_auto_squareoff` `:2807` | → `close_live_positions` `:639` → `_close_live_position` → `_close_live` | `send(CLOSE)` | 5 · live day; `test_order_safety::test_loss_quote_and_1520_closes_racing_leave_one_working_order`; `test_order_safety::test_square_off_at_1520` |
| | … → `clear_standing_exit` | `cancel` | 5 (same) |
| Safety monitor (20 s) `check_loss_limits` `loss_limit.py:96` | → `_check` → `close_live_positions` (via alias `close = …` `:122`) → … → `_close_live` | `send(CLOSE)` | 12 · `test_quote_outage::test_configurable`, `test_default_is_half[10-True]`, `test_loss_limit` |
| (loss limit, whole-feed outage) | … → `clear_standing_exit` | `cancel` | 12 |
| (quote outage, one stock) | → `_check` → `_drop_symbol` → `close_live_positions` → … → `_close_live` | `send(CLOSE)` | 8 · `test_quote_outage::test_default_is_half[1-False]` |
| | … → `_replace_protective_sl` (close failed: stop back) | `send(STOP_LOSS)` | 3 · `test_quote_outage::test_keeps_its_stop_loss_and_alerts` |
| | … → `clear_standing_exit` | `cancel` | 8 |
| (order recovery, every 20 s) | → `resolve_orders` `order_recovery.py:82` → `_resolve_entry` → `protect_entry` | `send(STOP_LOSS)` | 1 · `test_order_paths_e2e::test_the_20_second_monitor_recovers_through_orders`; 5 via `resolve_orders` directly |
| | → `resolve_orders` → `_resolve_exit` → `_cancel_leftover_stop` | `cancel` | 2 · `test_order_safety::test_leftover_stop_is_kept_unless_the_position_is_known_to_be_closed` |
| | → `resolve_orders` → `_resolve_exit` → `settle_exit` (two exit orders) | `cancel` | 1 · `test_order_safety::test_restart_after_close_ack_recovers_working_close_before_retry` |
| | → `resolve_orders` → `_resolve_exit` → `_restore_stop` → `_replace_protective_sl` | `send(STOP_LOSS)` | 1 · `test_order_safety::test_unknown_then_found` |
| | → `resolve_orders` → `_resolve_exit` → `_close_live_position` → `clear_standing_exit` | `cancel` | 2 · `test_order_safety::test_close_that_turns_up_late[filled]` |
| | → `resolve_orders` → `_watch_quarantined` → `_close_live_position` (records a close FYERS shows filled; sends nothing new) | — | `test_review6::TestResolveDecidesNothingItself::test_late_close_after_resolve` |

### Startup (`main.py` lifespan → `CrashRecoveryManager.run_startup_recovery`)

| Path | → | Tests |
|---|---|---|
| → `resolve_orders` → `_resolve_entry` → `protect_entry` | `send(STOP_LOSS)` | 2 · `test_order_safety::test_after_the_entry_was_sent[entry-after]` |
| → `resolve_orders` → `_resolve_exit` → … → `clear_standing_exit` | `cancel` | 1 · `test_order_safety::test_mid_close` |
| → `_reconcile` → `close_orphan` `order_recovery.py:557` → `_close_orphan` (crash_recovery `:180`) | `cancel` (its stop) | 1 · `test_order_safety::test_orphans_own_stop_is_cancelled_first` |
| | `send(CLOSE)` | 3 · `test_order_safety::test_ordinary_orphan_is_still_closed`, `test_crash_recovery::test_reconcile_detects_orphans` |

### API routes

| Route | Path | → | Tests |
|---|---|---|---|
| `POST /orders/positions/{id}/close` (admin, typed phrase) | `manual_close` → `_manual` `orders.py:166` → `_close_live_position` → `_close_live` | `send(CLOSE)`, `cancel` | 1 · `test_review6::TestManualClose::test_needs_admin_the_phrase_and_fyers_unchanged`; refusals: `test_still_one_close_at_a_time`, `test_refused_if_fyers_now_shows_the_did_not_fill_close` |
| `POST /orders/positions/{id}/stop` (admin, typed phrase) | `manual_stop` → `_manual` → `_replace_protective_sl` | `send(STOP_LOSS)` | 4 · `test_order_safety::test_close_that_never_arrived_is_neither_sent_again_nor_given_a_stop` |
| `POST /orders/live-test` (admin, typed phrase) | `live_test_order` `orders.py:250` → `live_test_order.run` → `_cycle` `live_test_order.py:122` | `send(ENTRY)`, `send(STOP_LOSS)`, `cancel`, `send(CLOSE)` | `test_review6::TestLiveTestOrder::test_the_whole_cycle`, `test_a_failed_stop_leaves_a_managed_position_flagged`; `test_order_paths_e2e::test_test_order_whose_buy_never_fills_is_cancelled_through_orders` |
| `POST /accounts/{id}/trading/kill` (Accounts page; closes that account) | `kill_account_trading` `accounts.py:359` → `close_live_positions` → … → `_close_live` | `send(CLOSE)`, `cancel` | 1 · `test_order_paths_e2e::test_accounts_page_kill_closes_that_account_through_orders` |
| | → `sweep_account` `order_recovery.py:625` → `close_orphan` → `_close_orphan` | `send(CLOSE)` | 1 (same) + `test_order_safety::TestKillSwitchSweep::test_closes_what_is_not_ours_once` |
| `POST /orders/{tag}/resolve` | `resolve` → `resolve_by_user` (`protect_entry(place_stop=False)` for "filled" entries) | **none** | `test_review6::TestResolveDecidesNothingItself::test_sends_nothing_and_fyers_does_not_decide` (6 cases) |
| `POST /trading/killall`, `/system/kill-switch` (dashboard KILL SWITCH) | `stop_all` | **none** | `test_review6::TestKillSwitch::test_stops_new_orders_and_closes_nothing` |
| `POST /paper-trading/toggle-live`, `/system/alerts/test` | | **none** | `test_live_toggle_auth` |

Every path above has at least one test that drives it from that entry point.
Gaps found and filled by this change: the live scan's entry, exits and trailing
stop; the Accounts-page kill route; the monitor's recovery; a test order whose
buy never fills; the cancel and modify functions themselves
(`tests/test_order_paths.py`, `tests/test_order_paths_e2e.py`).

## 5. What the graph could and couldn't see

`graphify callers` resolved most function-to-function edges, but not calls on
untyped objects: every `client.cancel_order(...)`, `live_fyers.modify_order(...)`
and two of the three `orders.send` calls in `live_test_order.py` were "graph
misses" that its built-in rg cross-check listed. The loss limit calls
`close_live_positions` through an alias (`close = close_live_positions if …`),
which the graph has no edge for. It also had one false edge
(`volume_profile.build_profile → _resolve_exit`, a name clash). And
`graphify tests` links a test only to functions it calls directly. So the map
above was built from the graph plus rg plus the recorded call stacks, and the
permanent guard is an AST check of the source, which doesn't depend on any of
them.
