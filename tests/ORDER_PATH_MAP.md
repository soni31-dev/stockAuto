# Order path map: every way an order reaches FYERS

Branch `fix/audit-findings`. Built from the commit that adds this file. The
Graphify code graph was rebuilt from a clean working tree at that commit
(`graphify update .`, code-only AST; it doesn't record a SHA, so the tree was
checked clean and `git rev-parse HEAD` noted when it was built). Paper/test
only: nothing here was run against real FYERS.

## 1. The FYERS order endpoints, and who may call them

| Endpoint (FYERS SDK) | Our client method | Called only from |
|---|---|---|
| `place_order` | `FyersAuthManager.place_order` `fyers_client.py:387` (one attempt) | `orders.send` `orders.py:1228` |
| `modify_order` | `FyersAuthManager.modify_order` `fyers_client.py:428` (one attempt; was 3, and called `update_order`, which the SDK doesn't have) | `orders.modify_stop` `orders.py:1455` |
| `cancel_order` | `FyersAuthManager.cancel_order` `fyers_client.py:465` | `orders.cancel` `orders.py:1291` |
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
| | … → `execute_live_trade` → `protect_entry` `:272` | `send_stop` | 1 (live day) + 100 direct |
| | … → `protect_entry` → `_cancel_the_rest` (stop refused, entry only partly filled: cancel the remainder, ONE stop for the filled quantity; cancel not shown ended: hold + alert, no stop) | `cancel` via `cancel_and_confirm`, then `send_stop` | `test_stop_room::TestAnEntryStillFillingAtStopTime` |
| | … → `protect_entry` → `_emergency_exit` `:117` (stop refused) | `send(CLOSE)` | 6 direct · `test_live_trading_path::test_sl_rejected_triggers_emergency_exit` |
| | → `_close_live_position` `:1052` → `_close_live` `:1082` (stop hit, 2R target, partial) | `send(CLOSE)` | 3 · `test_order_paths_e2e::test_the_live_scan_manages_a_position_through_orders[stop hit / 2R / partial]` |
| | … → `_close_live` → `clear_standing_exit` (its stop first) | `cancel` | 3 (same) |
| | … → `_finish_partial_exit` → `_replace_protective_sl` `:1418` (stop for the rest) | `send_stop` | 1 (same, partial) |
| | → `_trail_live_stop` `:1028` | `modify_stop` | 1 · `…[trailing]`; 5 direct · `test_order_paths::TestTrailingStop` |
| Square-off 15:20 `_execute_auto_squareoff` `:2807` | → `close_live_positions` `:639` → `_close_live_position` → `_close_live` | `send(CLOSE)` | 5 · live day; `test_order_safety::test_loss_quote_and_1520_closes_racing_leave_one_working_order`; `test_order_safety::test_square_off_at_1520` |
| | … → `clear_standing_exit` | `cancel` | 5 (same) |
| Safety monitor (20 s) `check_loss_limits` `loss_limit.py:96` | → `_check` → `close_live_positions` (via alias `close = …` `:122`) → … → `_close_live` | `send(CLOSE)` | 12 · `test_quote_outage::test_configurable`, `test_default_is_half[10-True]`, `test_loss_limit` |
| (loss limit, whole-feed outage) | … → `clear_standing_exit` | `cancel` | 12 |
| (quote outage, one stock) | → `_check` → `_drop_symbol` → `close_live_positions` → … → `_close_live` | `send(CLOSE)` | 8 · `test_quote_outage::test_default_is_half[1-False]` |
| | … → `_replace_protective_sl` (close failed: stop back) | `send_stop` | 3 · `test_quote_outage::test_keeps_its_stop_loss_and_alerts` |
| | … → `clear_standing_exit` | `cancel` | 8 |
| (order recovery, every 20 s) | → `resolve_orders` `order_recovery.py:82` → `_resolve_entry` → `protect_entry` | `send_stop` | 1 · `test_order_paths_e2e::test_the_20_second_monitor_recovers_through_orders`; 5 via `resolve_orders` directly |
| | → `resolve_orders` → `_resolve_exit` → `_cancel_leftover_stop` | `cancel` | 2 · `test_order_safety::test_leftover_stop_is_kept_unless_the_position_is_known_to_be_closed` |
| | → `resolve_orders` → `_resolve_exit` → `settle_exit` (two exit orders) | `cancel` | 1 · `test_order_safety::test_restart_after_close_ack_recovers_working_close_before_retry` |
| | → `resolve_orders` → `_resolve_exit` → `_restore_stop` → `_replace_protective_sl` | `send_stop` | 1 · `test_order_safety::test_unknown_then_found` |
| | → `resolve_orders` → `_resolve_exit` → `_close_live_position` → `clear_standing_exit` | `cancel` | 2 · `test_order_safety::test_close_that_turns_up_late[filled]` |
| | → `resolve_orders` → `_watch_quarantined` → `_close_live_position` (records a close FYERS shows filled; sends nothing new) | — | `test_review6::TestResolveDecidesNothingItself::test_late_close_after_resolve` |

| Safety monitor (20 s), live accounts · `stop_watchdog.check_stops` | → `_check` → `check_stops` → a limit gone through (stop-limit) → `close_live_positions` → … → `_close_live` | `send(CLOSE)`, `cancel` | `test_stop_limit::TestTheSafetyMonitor` |
| | → `check_stops` → `_cancel_oversized` for a wrong-side stop (at once) and `_sweep_stops` (all working stops of a symbol against what `orders.judge_held` says is held (snapshot + today's fills; the positions row is a cross-check): ours that don't fit, would add or protect nothing (both books read); the user's are alert only; held unknown: all of ours but the attached one, or the one equal to our recorded quantity) → `orders.cancel_and_confirm` → `cancel`. Cancels are never held back by a symbol hold or the kill switch (they cannot open a position); the hold is written (database + journal `HOLD`) first | `cancel` | `test_stop_limit::TestAnOversizedStopIsCancelled`, `TestTheStopMustBeTheOneWeExpect`, `TestEveryWorkingStopInTheOrderBook`, `test_stop_room::TestTheSweepNeverLeavesMoreStopThanShares` |
| | → `_sweep_stops` → `_cancel_oversized` → `_place_again` (only after FYERS shows the position's own oversized stop CANCELLED and shares are still held; sized to held less the others' stops) | `send_stop` | `test_stop_room::TestOneNewStopAfterAnOversizedOne` |
| | → `check_stops` / `sweep_holds` → `_settle_holds` → `release_hold` (FYERS shows the hold settled: journal `RELEASE` + database delete) | **none** | `test_stop_limit::TestAHoldFromAnEarlierDay`, `test_hold_journal` |

### Startup (`main.py` lifespan → `CrashRecoveryManager.run_startup_recovery`)

| Path | → | Tests |
|---|---|---|
| → `resolve_orders` → `_resolve_entry` → `protect_entry` | `send_stop` | 2 · `test_order_safety::test_after_the_entry_was_sent[entry-after]` |
| → `resolve_orders` → `_resolve_exit` → … → `clear_standing_exit` | `cancel` | 1 · `test_order_safety::test_mid_close` |
| → `_reconcile` → `close_orphan` `order_recovery.py:557` → `_close_orphan` (crash_recovery `:180`) | `cancel` (its stop) | 1 · `test_order_safety::test_orphans_own_stop_is_cancelled_first` |
| | `send(CLOSE)` | 3 · `test_order_safety::test_ordinary_orphan_is_still_closed`, `test_crash_recovery::test_reconcile_detects_orphans` |

### API routes

| Route | Path | → | Tests |
|---|---|---|---|
| `POST /orders/positions/{id}/close` (admin, typed phrase) | `manual_close` → `_manual` `orders.py:166` → `_close_live_position` → `_close_live` | `send(CLOSE)`, `cancel` | 1 · `test_review6::TestManualClose::test_needs_admin_the_phrase_and_fyers_unchanged`; refusals: `test_still_one_close_at_a_time`, `test_refused_if_fyers_now_shows_the_did_not_fill_close` |
| `POST /orders/positions/{id}/stop` (admin, typed phrase) | `manual_stop` → `_manual` → `_replace_protective_sl` | `send_stop` | 4 · `test_order_safety::test_close_that_never_arrived_is_neither_sent_again_nor_given_a_stop` |
| `POST /orders/live-test` (admin, typed phrase) | `live_test_order` `orders.py:250` → `live_test_order.run` → `_cycle` `live_test_order.py:122` | `send(ENTRY)`, `send_stop`, `cancel`, `send(CLOSE)` | `test_review6::TestLiveTestOrder::test_the_whole_cycle`, `test_a_failed_stop_leaves_a_managed_position_flagged`; `test_order_paths_e2e::test_test_order_whose_buy_never_fills_is_cancelled_through_orders` |
| `POST /accounts/{id}/trading/kill` (Accounts page; closes that account) | `kill_account_trading` `accounts.py:359` → `close_live_positions` → … → `_close_live` | `send(CLOSE)`, `cancel` | 1 · `test_order_paths_e2e::test_accounts_page_kill_closes_that_account_through_orders` |
| | → `sweep_account` `order_recovery.py:625` → `close_orphan` → `_close_orphan` | `send(CLOSE)` | 1 (same) + `test_order_safety::TestKillSwitchSweep::test_closes_what_is_not_ours_once` |
| `POST /orders/holds/release` (admin, typed phrase `RELEASE HOLD <SYMBOL>`; the preview is `GET /orders/holds/release`) | `hold_release` → `hold_release_snapshot` (FYERS positions, order book, holdings: reads) → refused unless FYERS shows no position and no working order → `release_hold` (journal `RELEASE_PENDING`, then the database row, then `RELEASE_CONFIRMED`; the hold counts as held until the CONFIRMED) → `order_decisions` audit row | **none**: it lifts a block, sends nothing | `test_stop_limit::TestTheAdminReleaseOfAHold` |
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

## 6. REVIEW_7: the SDK sealed, and the three rules

Line numbers in sections 3-5 are from the commit that added this file; those
in sections 1 and 6 are current.

**Who holds the SDK.** Only `orders.py`. `orders.connect_sdk` `:220` builds
each account's `FyersModel` (from `FyersAuthManager._connect`
`fyers_client.py:133`) and keeps it in a private registry. Everything else,
`FyersAuthManager._fyers_model` included (`fyers_client.py:120`), gets a
`ReadOnlyFyers` `orders.py:158`: quotes, history, depth, order book, trade
book, positions, funds, profile, and nothing else. The client's three order
methods take the SDK from `orders.order_sdk` `:214`, which hands it out only
while `send`, `cancel` or `modify_stop` (and no other code: `gate_open` `:101`
checks the caller's code object) is placing that call.

**Sealed at run time** (`_seal` `:337`, checked at startup by `verify_sealed`
`:350`, called first in `main.py` lifespan): `FyersModel` can't be built
outside `connect_sdk` or subclassed (`_seal_sdk_class` `:281`), comes sealed
however it is imported or reloaded (`_SealOnImport` `:309`), and `requests` /
`aiohttp` refuse any non-GET call to a FYERS order URL outside the gate
(`_seal_http` `:251`). Tried from outside in `tests/test_sdk_sealed.py`.

**Rule 1: replace only on FYERS' word.** `orders.cancel_and_confirm` `:1370`:
cancel, then poll the order book and trade book for that order id for up to
`ORDER_CANCEL_CONFIRM_SECONDS` (default 10 s). Used before anything replaces a
working order:

| Path | Where | If FYERS doesn't show it ended |
|---|---|---|
| Scan exit, square-off, loss limit, quote outage, manual close: the stop before the close | `clear_standing_exit` `paper_trading.py:1157` | no close; the stop is marked `cancel_unconfirmed` (not a live stop: red banner + Telegram; listed for Resolve; symbol blocked) |
| Partial exit's unfilled rest, before its stop goes in | `_finish_partial_exit` `paper_trading.py:1340` | it stays the standing exit; no stop beside it |
| Manual close / stop with a held ("did not fill") close | `_manual` `api/routes/orders.py:208-232` | 409 with the reason; nothing sent. Working at FYERS: 409. Not listed and no order id: 409 (can't be cancelled) |
| Orphan close (startup, kill sweep) | `_close_orphan` `order_recovery.py:671` | left alone, alert |
| Live test order, its stop before the sell | `_cycle` `live_test_order.py:156` | no sell; the share is handed over with its stop in doubt |

Filled during the cancel: no close, the exit is recorded, alert. Partly filled
then cancelled: only the rest is closed.

**Rule 2: a rejected close gets its stop back** for what FYERS holds:
`_close_live` `paper_trading.py:1294` (`_replace_protective_sl(...,
quantity=)`), `restore_stop_after_rejection` `order_recovery.py:330` (live
test `live_test_order.py:174`, orphan close `order_recovery.py:694`), all
through `orders.send_stop`. A lost answer gets no stop.

**Rule 4: stops never exceed what is held** (REVIEW_16). Every stop-loss is
placed through `orders.send_stop` (`send` with the room check) and changed only
by `orders.modify_stop`: working exit-side stops plus it must fit inside the
what `orders.judge_held` says is held: the day's snapshot of what the account
carried in (`orders.ensure_snapshot`, `carried_in_snapshots`, journal `CARRIED`)
plus today's net fills from the trade book; FYERS' positions row is a cross-check
(`orders.cross_check`: 2 cycles apart = alert, the smaller used; trade book down =
the smaller of the row and the last held the books gave). No snapshot yet: the row
as before. A live account takes no new entry until it has one (`_load_books`). Else `no_room`
(alert, log, nothing sent). Each decision runs under `orders.stop_lock` (REVIEW_17:
Postgres advisory lock, in-process fallback, re-entrant, after `_position_lock`),
kept until FYERS' order book shows the new stop. A
guard test fails if a stop-loss goes through `send` itself. Tests:
`tests/test_stop_room.py`.

**Rule 3: stops only tighten,** in `orders.modify_stop` `:1402`: each
attempt is saved (`trigger_attempted`, `trigger_unknown`, migration 056) and
journaled with its price (`MODIFY <id> <price>`) before it is sent; a lost
answer blocks further changes until FYERS shows the trigger, which our record
is then synced to (`_trail_live_stop` `paper_trading.py:1047`). A new trigger
must be tighter than the recorded one, every attempted one and FYERS' shown
one. Tests: `tests/test_review7_rules.py`.

## 7. REVIEW_8: "never arrived" stops, stops placed by hand, the live test's modify

**A stop-loss beside an order resolved as "never arrived".** Such an order has no
FYERS id and isn't in FYERS' books, so Rule 1 can't confirm it gone. `_manual`
(`api/routes/orders.py`) lets a STOP (never a CLOSE) go beside it only when
`order_recovery.never_arrived_problems` finds all of: (1) the user resolved it;
(2) `NEVER_ARRIVED_WAIT_MINUTES` (default 5) since it was sent; (3) a fresh FYERS
read shows the whole position held and no working order of any kind in the
symbol; (4) the second typed confirmation (`BOTH COULD FILL <SYMBOL>`, warning
"If the lost order turns up later, both could fill."); (5) the stop-loss goes
for exactly the held quantity, through `orders.send_stop`. Else 409 with the reason.
The order then stops holding the close slot but is watched for good
(`order_intents.lost_watch`, migration 057): `_watch_lost` raises a CRITICAL
alert if it ever appears, and cancels the new stop through `cancel_and_confirm`
if both are working. Tests: `tests/test_review8_never_arrived.py`.

**A stop the user placed by hand in FYERS** (working, a stop type, the exit side,
for all of the position, not tagged by this app: `order_recovery.manual_stops`)
clears the red banner, shows as "SL live at FYERS (placed manually)"
(`stop_loss_manual`) and is never modified or cancelled. While it works the app
sends no close (a close beside it could sell twice: CRITICAL alert instead), no
second stop, and no stop put back after a rejection.

**The live test order** tightens its stop by one tick through
`orders.modify_stop` and confirms FYERS shows the new trigger
(`live_test_order._cycle`); if that fails the original stop is kept, the failure
is reported, and the cycle goes on.

## 8. The wait, and "in doubt" (REVIEW_9)

**The never-arrived wait** runs from the moment the order entered SENDING, on the
database's clock: `_mark` writes `sent_after = NOW() - created_at` in the same
statement that writes SENDING (migration 058; set once), and
`IntentStore.send_clock` reads `NOW() - (created_at + sent_after)` back from the
database. The app's clock plays no part, nor does the gap between recording an
order and sending it, nor a restart. If the app's clock and the database's differ
by more than `CLOCK_SKEW_SECONDS` (5), `never_arrived_problems` refuses and
alerts CRITICAL; an order whose send moment isn't recorded is refused too.

**One test of "in doubt":** `orders.in_doubt(order)` (UNKNOWN, or ACCEPTED with
an unconfirmed cancel), `orders.awaiting_resolve(order)` (CREATED/SENDING or in
doubt) and `orders.IN_DOUBT_SQL` for queries. Used by: the banner
(`unprotected_positions`), Resolve (route and `resolve_by_user`), the unresolved
list, `live_stops` (the live stop status and the dashboard), `orders.send`
(nothing goes beside an in-doubt order in the symbol), `orders.modify_stop`,
`_is_linked`, `settle_position_exits`, the manual stop/close route's busy check
and the recovery pass. `tests/test_in_doubt_guard.py` fails if any code outside
`orders.py` compares with UNKNOWN, reads `cancel_unconfirmed` or names either in
SQL.

**When the database can't be read** the "in doubt" question falls back on the
journal (`orders.symbol_in_doubt` -> `journal_in_doubt`), never on a guess. The
journal now records, per order, `SEND <tag> <time> <account> <symbol>`, `CLEAR`
(the answer is known: accepted, refused, ended, resolved) and `DOUBT` (a cancel
was never confirmed). A SEND with no later CLEAR (or a DOUBT after it) is in
doubt. Only if the journal POSITIVELY shows nothing in doubt for that account and
symbol (today's orders) may a stop-loss or close go. A missing journal, one with
no BEGIN, an unreadable one, or one damaged at or before the symbol's latest
entry (or with no entry for it at all, or with a torn last line) sends NOTHING,
with a CRITICAL alert; no stop at the broker is touched. A new ENTRY is never
sent while the database can't be read. Older journals' SEND lines (no account or
symbol) count for every symbol. `tests/test_in_doubt_journal.py`.

## 9. REVIEW_10: no clock in the journal fallback; the kill switch's audit; what is real protection

**The journal fallback reads no clock.** `journal_in_doubt` used to ignore SENDs
dated before today's midnight by the app's clock; a clock set back made a live
SEND look like yesterday's and a second stop went out. Now: "later than" is the
line order; "today" is the journal file in use (it is archived by
`rotate_journal`, under a date-and-time name that is never reused, only once
every order in it is finished, so each day starts a new file); and a line dated
earlier than the line above it is damage (checksummed lines are appended under
one lock, so time can't go backwards unless the clock did), which the fallback
refuses on exactly as it does for a bad checksum. The date-based exclusion is
gone, so there is nothing for the DB's trading date to name: a day order that
was never answered stays in doubt in the journal until the journal says
otherwise. Tests: `tests/test_in_doubt_journal.py::TestAClockThatJumps`
(back a day, back across midnight, forward a day, across a restart) and
`TestTheJournalAlone::test_the_wall_clock_is_never_read`.

**The kill switch's audit record** (migration 059). `audit_log.scope` is `ALL` or
`ACCOUNT`; a global event leaves `account_id` NULL. The switch is set in memory
(and persisted) before any audit, so a failed audit write can't unset it; it now
sends a critical alert (`kill-switch-audit`) and `audit_kill_switch_event` returns
False. `tests/test_kill_switch_audit.py`.

**What protects, and what only helps.**
- The static guards (`test_order_path_guard.py`, `test_in_doubt_guard.py`) read
  source. They are **best effort**: Codex's REVIEW_10 spelled around the in-doubt
  guard 10 ways out of 22 (computed attribute names, aliased imports,
  `operator.eq`, `match`, split SQL strings). They catch the plain, accidental
  spelling, which is what a careless edit produces. They are not the protection
  and are not extended to chase every spelling.
- **The run-time SDK seal is the protection** for order endpoints: nothing
  outside `orders.py` can build or subclass the SDK, reach an order method, or
  POST to a FYERS order URL unless `send`/`cancel`/`modify_stop` hold the gate.
  `tests/test_runtime_seal_probes.py` tries 22 ways at run time, with the network
  trapped at name lookup and connect (requests, Session.send, HTTPAdapter.send,
  urllib3, urllib, http.client, httpx, aiohttp's public and private calls, the SDK
  built, subclassed, reloaded, re-imported, built without `__init__`, class swapped,
  the gate opened by hand). **The first run found 6 holes** (everything under
  `requests.Session.request`: Session.send, HTTPAdapter.send, urllib3, urllib,
  http.client, httpx); they are closed by `_seal_http_below` (http.client's
  `putrequest`, urllib3's `HTTPConnectionPool.urlopen`, httpx's `send`), and
  `verify_sealed` checks them at startup.
- **What no run-time seal can stop** (all of it is code someone writes, and the
  source guard forbids it outside orders.py): a raw `socket`, `ctypes`, a
  subprocess running curl, or digging the gate or the saved originals out of
  closures, frames or the garbage collector.
- **"In doubt" has no SDK seal to stand behind it**; its run-time backstop is that
  `orders.send` and `orders.modify_stop` decide for themselves (the database, or
  the journal when it is down) whatever the caller thought, so a caller that
  spelled "in doubt" its own way and got it wrong still can't put a second order
  beside one (`test_in_doubt_everywhere.py`, `test_in_doubt_journal.py`).

## 10. REVIEW_11: rotation, httpcore, and where the seal stops

**Rotation** (this replaces what section 9 says about it). The journal is
archived only by the scheduler's `journal_rotation` job at 16:00 IST, after the
close (order recovery no longer does it, so never in trading hours), and only if
the database can be asked, no order at all is unfinished, every order named in
the file is final, and the file is not today's (so a day's journal is archived at
the next day's job). The swap holds the same `flock` journal writes take: a SEND
waits and lands in the new journal. The lock is **not** held while the database
is asked (a send in the same process would block the event loop on it); anything
written in that gap is carried into the new journal as well as staying in the
archive. The new journal is written complete and then renamed over the old one,
so there is no moment without one. The database-down fallback reads, in order,
every archive of the latest rotation day (`<name>.<date>.r<sequence>`, the day
read from the names, not a clock) and then the active journal; an archive that
can't be read, doesn't begin properly or ends damaged refuses.
`tests/test_journal_rotation.py`, `tests/test_review11_regressions.py`.

**httpcore** (under httpx, and usable alone) is sealed on every class that takes
a request, and `verify_sealed` checks it at startup.

**Out of scope for the run-time seal: deliberate defeat.** Keeping a reference to
a method from before the seal and putting it back (for example
`http.client.HTTPConnection.putrequest`), or any monkeypatch that undoes the
seal, is in the same class as digging through closures or the garbage collector.
No seal inside one Python process can stop code written to defeat it, and
`verify_sealed` checks at startup, not on each request. The seal is there to stop
mistakes. What holds app code to this is the source guard
(`test_order_path_guard.py`): outside `orders.py` it may not import
`http.client`, `urllib3`, `httpcore`, `socket` or `subprocess`, reach into the
internals of `http`, `urllib3`, `httpx`, `httpcore`, `requests` or `aiohttp`, or
assign to anything of theirs. Like every source guard it is best effort.
