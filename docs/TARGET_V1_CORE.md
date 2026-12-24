# V1 core acceptance target

Base commit `f5ace6b5` on `fix/live-test-findings`. The revised lock is `target-v1-core-locked-2`. The original `target-v1-core-locked` remains at `abb7687`. The tests describe the desired behavior. All broker operations use fakes. No FYERS account is required.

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

The default seed is 1. The script checks the tag and acceptance tree before testing, refuses nonlocal or non-test database URLs, then runs acceptance, the entire suite including acceptance, the guards and the migration round-trip. It continues after test failures to show every result. Missing prerequisites that skip a dedicated group fail that check.

The full suite must eventually go green too. Earlier assertions in `test_startup_sequence.py`, `test_order_paths_e2e.py` and `test_order_safety.py` expect disabled scheduling or liquidation. Those expectations conflict with decisions 1 and 2 and will need review during implementation. This target leaves them intact.
