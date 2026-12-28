# V1 core acceptance target

The published **`target-v1-core-locked-3`** at `fbb1487` retains the 61 previous cases and adds 66 cases for the [design review at d5d532e](https://github.com/soni31-dev/stockAuto/blob/d5d532efd7d8f71b904c8ade804c81a4cd779c39/tests/REVIEW_V1_CORE.md), execution architecture and Amit's two revised decisions. **`target-v1-core-locked-4`** extends that tree with 18 Loop 1 cases. Both tags are checked. All broker interactions use fakes. The standalone native-stop experiment is outside the application and is never invoked.

Two rules supersede the review's conclusions. An authorized admin may run the one-share test while the dashboard live toggle is off. Historical exits must use the full range of each bar held. The next-open rule concerns a signal from a completed candle. It must not introduce an extra bar of delay.

## Loop 1 on `redesign/v1-core` at `8136aa18`

The admin must type `BUY 1 <symbol>` using the short symbol. One share is the maximum. The server permission and both kill switches still apply. The exception never enables automatic trading. The cases below extend the worker and admin tests in lock 3.

A completed signal enters at the next open. While the trade is open, a high or low equal to a trigger counts as a hit. Fill at the trigger, or at the opening price for a gap through that trigger. If a candle reaches both levels, stop first. Apply the same rules on the entry candle and for shorts.

| [Loop 1 additions](../tests/acceptance/v1_core/test_loop1.py) | Result |
|---|---|
| `test_exact_confirmation_required` | Eight controls pass. With the dashboard switch either way, reject missing, empty, wrong-size and wrong-symbol confirmations. |
| `test_admin_order_size_is_fixed` | Pass. Adding `qty=20` and `quantity=20` cannot enlarge the validated request or the fake broker's buy. |
| `test_live_off_still_routes_scan_to_paper` | Pass. A qualifying strategy signal opens on paper and sends nothing to FYERS. |
| `test_gap_or_exact_touch[target_gap]` | Both controls pass. A gap beyond the target fills at ₹105 long or ₹95 short. |
| `test_gap_or_exact_touch[target_touch,stop_touch,both_touch]` | Six failures. In each direction an exact high or low touch is missed. The trade remains open until square-off. |

The 53 lock-3 failures below also reproduce on this tip. The combined result is **59 failed, 86 passed**. Every lock-2 case passes. Of the 84 cases added since lock 2, 25 are passing controls.

## Lock 3 results on redesign

The tables name each new test, including its variants, and describe the result on `redesign/v1-core` at `412655fd`. **53 new cases fail and 13 new controls pass.** All 61 previous cases pass. The failures below are release requirements.

### One supervised worker and durable switches

| [Execution tests](../tests/acceptance/v1_core/test_execution.py) | Expected behavior and result |
|---|---|
| `test_one_supervised_execution_service` | Deploy one restartable execution service. Only the two-process HTTP service exists. |
| `test_second_process_cannot_execute` | A second interpreter with the same test database and a copy of the owner's broker book must be unable to mutate it. It reached modify, cancel and send once each. |
| `test_http_only_queues[test,close,scan]` | Valid requests must be accepted for worker execution. All three reach order functions in the web process, including the background scan. |
| `test_http_only_queues[test_off]` | The admin request must still be accepted with live off. HTTP currently refuses it. |
| `test_web_startup_cannot_send_recovery_orders` | HTTP startup must leave the recovered entry to the execution worker. It sends a stop itself. |
| `test_one_share_exception_requires_admin` | Both controls pass. A viewer gets 403 with either toggle state. |

The deployment check reads the project's systemd units under `deployment/` and identifies a separate worker or execution command. The HTTP tests accept a 202 or an explicit queued acknowledgement and check both order-function calls and broker effects. For the existing job-startup tests, `restart` uses `main.worker_lifespan` when provided and otherwise the current combined lifespan. The web startup case always invokes the actual HTTP lifespan. The two-process case uses a separate interpreter with test settings and a fake broker, without starting a production service.

| [Switch tests](../tests/acceptance/v1_core/test_switch_failures.py) | Expected behavior and result |
|---|---|
| `test_kill_write_failure_is_reported[global,account]` | A failed switch write must return a failure to the caller. Both handlers return success. |
| `test_live_off_before_submission_wins` | Live-off commits before the first broker call. A strategy buy and stop still go out. |
| `test_kill_before_paper_claim_wins` | An acknowledged kill before a paper signal claim must prevent the insert. The scan opens the trade. |
| `test_one_startup_failure_cannot_disable_protection[database,scheduler]` | After one failed connection or scheduler start, another startup must leave exactly one scheduler with scan, loss monitor and square-off jobs. Both trials leave zero. The retained restart cases also exercise recovery and the watchdog. |

### Broker-confirmed ownership

Sum executed buys and sells attributable to our actual order tags for the account and symbol. Positions, intents, order acknowledgements, a similar-looking tag or an equal net quantity cannot establish ownership. Keep uncertain entries unresolved and visible. Never claim the user's shares to satisfy a stop or close.

| [Ownership tests](../tests/acceptance/v1_core/test_tagged_fills.py) | Expected behavior and result |
|---|---|
| `test_strategy_cannot_offset_manual_short` | Leave seven short shares alone. The strategy buys 100, emergency-sells 93 and leaves zero. |
| `test_pending_buy_cannot_borrow_manual_shares` | A pending buy filled zero. The app still records ten manual shares and places a stop. |
| `test_lost_entry_never_adopts_or_sells_manual_holding` | A lost request never reached FYERS. Recovery adopts seven manually bought shares, then square-off sells them. |
| `test_open_record_and_orderbook_are_not_fill_proof[absent,untagged,foreign,unavailable]` | Without matching trade evidence, keep the existing stop and send nothing. All four variants cancel and sell. When proof returns, normal protection must resume. |
| `test_filled_order_without_trade_cannot_establish_ownership` | Defer adoption until the tagged trade appears. The order row alone currently suffices. |
| `test_only_net_tagged_fills_can_be_closed` | Two fills of six and four, less five already sold, leave five owned. A stale row sells ten and takes five of eight manual shares. |
| `test_stale_close_cannot_sell_reopened_manual_position` | Two sessions read the same open row. After the first close, the stale reader sells seven newly bought manual shares. |
| `test_manual_stop_is_read_only_at_order_boundary[cancel,modify]` | A stale command must leave manual stops untouched. Direct cancellation reaches FYERS. The modify control passes. |

### One fill transition and the one-share admin exception

| [Fill tests](../tests/acceptance/v1_core/test_fill_transition.py) | Expected behavior and result |
|---|---|
| `test_position_uses_confirmed_fill_price` | A ₹101 fill with a ₹98 stop risks ₹3. The record uses the ₹100 reference and ₹2 risk. |
| `test_post_fill_settings_failure_cannot_change_profile` | Preserve the authorized 3R, trailing-off and partial-on settings. A failed post-fill read changes them to 2R and trailing on. |
| `test_executor_preserves_saved_partial` | A non-scan entry ignores the saved partial-on setting. |
| `test_recovered_partial_restores_breakeven` | Sell 50 of 100 at 1R and recover twice. The remaining 50 need one ₹100 stop. Live restores ₹98. |
| `test_one_transition_for_paper_live_and_recovery` | A runtime trace must find one function that changes quantity, stop and partial state in all three paths. No such function runs. The observer accepts an updated argument or a returned state. |

| [Admin tests](../tests/acceptance/v1_core/test_admin_order.py) | Expected behavior and result |
|---|---|
| `test_admin_one_share_with_live_off` | Permit the one-share admin round trip, leave the switch off and reject even one-share strategy entries before and after. The admin buy is refused. |
| `test_admin_cannot_bypass_safety_switches` | Six controls pass. Server permission, global kill and account kill still apply with the toggle in either state. |
| `test_admin_sell_uses_shared_close` | The test sell bypasses the ordinary live position close. |
| `test_admin_sell_never_opens_short` | A manual sale during stop cancellation leaves zero to sell. The test sells again and opens a short. |
| `test_interrupted_test_buy_recovers_fill` | Interrupt after the confirmed ₹100 buy. Recovery sends a zero trigger instead of protecting one share at ₹98. |

### One scan and historical execution

| [Scan tests](../tests/acceptance/v1_core/test_scan_inputs.py) | Expected behavior and result |
|---|---|
| `test_same_scan_with_explicit_inputs` | The same scan must receive candles, blocklist, weights and settings before sizing. The real LIVE and replay planner call stacks have no such common function. Named inputs can be grouped in a mapping or dataclass. |
| `test_unreadable_weights_do_not_replace_saved_rsi` | With all weight on zero RSI, paper opens zero. Failing the weight read once opens three. |
| `test_failed_scan_input_blocks_entries` | Paper still trades after blocklist history or trade-quality configuration fails. The account settings control passes. |
| `test_live_scan_fails_closed` | Live still submits orders after weight or blocklist failure. The settings control blocks entry and trades when the read recovers. |
| `test_replay_refuses_unreadable_inputs` | Replay trades after failed weight or quality reads and omits the blocklist read entirely. |
| `test_replay_uses_prior_pattern_losses` | Four prior losses each for Marubozu 15M and 1H block all paper entries. Replay still takes 99, 98 and 97 shares on the same day. |

[Candle tests](../tests/acceptance/v1_core/test_candle_execution.py) inject one signal on the completed 10:55 candle. The real planner and execution code run with a ₹100 entry, ₹2 risk, 2R target and trailing and partial exits off. Every case runs long and short.

- `test_entry_next_open` passes both ways. The 11:00 open differs from the signal close, entry-bar close and subsequent open.
- `test_candle_exit[stop,target,both,entry_bar]` fails in both directions. The engine misses intrabar touches and holds until square-off. If both levels trade, the stop wins, including on the entry bar.
- `test_candle_exit[gap]` fails in both directions. A gap through the stop fills at the open, ₹97 long or ₹103 short. The engine reports ₹98 or ₹102.

## Earlier target and original baseline

The following sections record the previous 61 cases and their original failures on `f5ace6b5` on `fix/live-test-findings`. These baseline descriptions predate the redesign. Locks `target-v1-core-locked` and `target-v1-core-locked-2` remain unchanged.

| Decision | Failing cases on the base | Passing controls |
|---|---:|---:|
| Entry switches and protection | 16 | 4 |
| Ownership | 10 | 1 |
| Exit decisions | 12 | 3 |
| Strategy and settings | 11 | 2 |
| Backtest parity | 2 | 0 |
| **Total** | **51** | **10** |

Each row below names a test in [tests/acceptance/v1_core](../tests/acceptance/v1_core). A passing control protects something that already works. Parameterized cases give the counts above.

## 1. Stop new entries while existing trades stay managed

[Protection tests](../tests/acceptance/v1_core/test_protection.py) treat global kill as applying to both modes, account kill as applying to that account, and live off as disabling new live entries. Paper trading can continue with live off. No switch is a request to liquidate.

| Test | What must happen and what fails today |
|---|---|
| `test_migration_provisions_switch` | A migration must supply the global switch row. An update to the absent row currently changes nothing. |
| `test_kill_and_resume_survive_restart` | Global and account kill must each survive a fresh application lifespan and switch instance. Resume must also persist. Both currently lose the stop on restart. |
| `test_restart_starts_protection` | Seed the saved state independently of the write path. Startup must reconcile with FYERS, run the scheduler, call the watchdog through the loss monitor and close both positions through the scheduled 15:20 job. The off control passes. With kill on, recovery runs but the scheduler never starts. |
| `test_manual_scan_cannot_bypass_kill` | Replay a candidate known to qualify. Direct scans still open paper trades under global and account kill. |
| `test_switch_rejects_fresh_live_entry` | A new order reaching the final service gate must respect both switches. Kill works. The dashboard live flag is missed. |
| `test_account_kill_does_not_liquidate` | Account kill should leave the trade and stop intact. It currently cancels protection and sells. |
| `test_switch_keeps_managing_both_modes` | Open matching trades before flipping each switch. A stop hit, target, partial and trail must still work. Global kill skips the scan. Live off skips live management. All eight combinations fail. |
| `test_protective_close_with_entries_disabled` | With kill on and live off, both the loss-limit breach and square-off still close both modes when invoked. Both controls pass. |

The `live_enabled` fixture turns on the dashboard switch in the test database and verifies it before opening live positions. The rejection test turns it off only for the live-off case, so the kill case must block entries on its own. The mixed-ownership square-off test enables it before buying the ten app-owned shares.

The startup tests pause automatic clock ticks and invoke registered jobs directly. A separate control runs the same startup with kill off to distinguish disabled scheduling from a broken fixture.

## 2. Leave outside positions and orders alone

[Ownership tests](../tests/acceptance/v1_core/test_ownership.py) use FYERS rows without an app tag or corresponding local record. The fake records attempts as well as final quantities. The dashboard checks use the existing positions and alert-history responses.

| Test | What must happen and what fails today |
|---|---|
| `test_manual_position_is_read_only` | For long and short exposure, preserve the holding, alert and show its account, side and quantity. Startup currently submits an offsetting order. During ongoing monitoring the position is visible but the alert is missing. |
| `test_outside_order_is_visible_without_a_position` | A working limit or stop on a flat symbol needs an alert and a dashboard listing by order ID, at startup and later. Both signals are missing in all four cases. |
| `test_manual_stop_survives_startup_and_watchdog` | Leave the manual stop intact, even when price crosses it. Its alert must identify the order. The current code leaves it alone but omits that identification. |
| `test_account_kill_leaves_external_position` | A manual holding discovered after startup must survive an account kill. The current sweep sells it. |
| `test_squareoff_only_exits_recorded_shares` | Where the app bought ten shares and the user bought four more, close only ten. This control passes. |

## 3. Use the same exit decision for paper and live

[Exit tests](../tests/acceptance/v1_core/test_exits.py) and the [paired fixture](../tests/acceptance/v1_core/conftest.py) open 100 shares at ₹100 in both modes through the actual placement path with an initial stop of ₹98. One unit of risk (1R) is ₹2. Broker execution and paper bookkeeping may differ. The decision must be shared.

| Test | What must happen and what fails today |
|---|---|
| `test_exit_settings_round_trip` | Save and read separate profiles through Trading Settings. The target uses `target_r`, trailing uses `trailing_enabled` and partial exits use the existing `partial_exit_1r`. Only the partial flag survives today. |
| `test_saved_target_replaces_two_r` | A 3R trade stays open at ₹104 and exits at ₹106. A 1.5R trade exits at ₹103. Both currently follow 2R. |
| `test_saved_trailing_switch` | With partial exits off, the same candle must leave the stop at ₹98 when trailing is off and tighten to ₹99.50 when on. Only the enabled control passes. |
| `test_partial_and_trail_on_same_candle` | Both modes must halve once and agree on the remaining stop. Today paper trails immediately to ₹101 while live stops at ₹100. |
| `test_one_shared_stop_decision` | Observe the same core decision function returning a stop-loss reason for both positions. Today two inline branches produce the results independently. |

### Entries outside the scan

A rejected sell in the one-share test leaves a protected position for normal management. The tests exercise that handoff and a separate ten-share entry through the live executor. Both use the account’s LIVE profile, with the same ₹100 entry and ₹2 initial risk.

| Test | What must happen and what fails today |
|---|---|
| `test_non_scan_entry_uses_live_target` | Both entry paths must close at ₹103 for 1.5R and stay open through ₹104 for a 3R target of ₹106. Both currently follow 2R. |
| `test_non_scan_entry_respects_trailing_switch` | Count only changes after the test order's one-tick check and stop restoration. At ₹103, trailing off must preserve the existing trigger. Both paths move it to ₹99.50. The enabled controls pass. |

## 4. Keep only strategy inputs that affect real decisions

[Strategy tests](../tests/acceptance/v1_core/test_strategy.py) use identical seeded candles and change one input at a time.

| V1 choice | Evidence and test |
|---|---|
| Remove the bullish/bearish veto | `core/market_regime.py` produces TRENDING, RANGING, VOLATILE or NEUTRAL. The directional branches in `api/routes/paper_trading.py` 2488–2499 cannot be reached from that classifier. `test_no_directional_regime_veto` injects stale labels. Today they change the number scored from 8 to 5 or 3. This leaves genuine regime scoring alone. |
| Keep the working event blackout | `test_high_impact_calendar_still_blocks_entries` proves a HIGH event in `event_calendar` blocks qualifying entries. This passes. Remove the duplicate lookup against `upcoming_events` at 2282–2299. `test_no_dead_scan_sources[upcoming_events]` still sees the query. |
| Remove the ORB signal | The opening-range service can store data, but the running scheduler never calls its capture method. The dashboard route reads ranges. The paper-only branch at 2717 depends on a prepopulated range. `test_no_dead_scan_sources[orb_ranges]` still sees this dependency inside the old entry window. |
| Remove retired settings | `test_retired_controls_absent_from_settings_api` and `test_retired_controls_absent_from_settings_ui` check the configuration feed and editor sources. The API still exposes ORB parameters and ConfigPanel still declares the category. |
| Use saved scoring weights | The six-dimension engine accepts weights, but the scan creates it with defaults at 1853. `test_saved_weights_change_the_entry_decision` moves all weight from zero RSI to perfect EMA. Today the score distribution and decision stay the same. |

### Remove the smart time-stop entirely

- `test_no_smart_time_stop_calls` checks production Python call sites, including disabled branches. The paper scan still calls the evaluator.
- `test_fading_momentum_is_not_an_exit` holds price near entry and supplies a negative MACD histogram as RSI falls. The current scan closes with `SMART_TIME_STOP`. Supplying the indicator isolates the rule from the scan's missing MACD period arguments, which otherwise raise a caught error.
- `test_no_smart_time_stop_db_defaults` and `test_no_smart_time_stop_fallback` check the migrated database and Python defaults. Three database parameters and a fallback configuration remain.
- `test_no_smart_time_stop_in_config_api` checks the feed that populates Safety Filters. It still exposes all three settings. `test_no_smart_time_stop_in_settings_ui` also checks for hardwired controls. That control passes because the editor generates fields from the API.

## 5. Make the backtest match a paper replay

[Backtest tests](../tests/acceptance/v1_core/test_backtest.py) feed the same 75 five-minute candles and account limits to the real paper day and historical engine. The tests supply the complete parsed account profile as `BacktestConfig.settings` because the existing risk percentage cannot express the net gates.

- `test_backtest_respects_live_charge_gate` raises the minimum net profit to ₹155. Paper rejects candidates after fees. The backtester never calls the live `plan_trade` function. The test observes its real return values, including calls through imported aliases.
- `test_backtest_matches_paper_day` requires a nonempty paper day, the same ordered trade details, sizes from the live planner, charges, exit reasons and total net P&L. The first historical fill is 300 shares at ₹100 versus 99 at ₹100.80 on paper. The historical result omits charges and net P&L.

## Running the locked target

Use the repository test environment with PostgreSQL utilities on PATH and a disposable, initialized local database. The round-trip tests require a local superuser and rebuild `migration_roundtrip_test` and `migration_template_test` on that cluster. Use a dedicated cluster.

```sh
export TEST_DATABASE_URL=postgresql://localhost/stock_automation_target_v1_test
scripts/check_target.sh 1
```

The default seed is 1. The script verifies that only `test_loop1.py` was added to the published lock-3 tests and compares the entire acceptance tree with lock 4. It refuses nonlocal or non-test database URLs, then runs acceptance, the entire suite including acceptance, the guards and the migration round-trip. It continues after test failures to show every result. Missing prerequisites that skip a dedicated group fail that check.

The full suite must eventually go green too. Earlier assertions in `test_startup_sequence.py`, `test_order_paths_e2e.py` and `test_order_safety.py` expect disabled scheduling or liquidation. Those expectations conflict with decisions 1 and 2 and will need review during implementation. This target leaves them intact.
