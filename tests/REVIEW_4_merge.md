# Merge review 4: final adversarial review of `fix/audit-findings`

**Verdict: NOT SAFE TO MERGE**

The fixes for all blockers recorded in `tests/REVIEW_3_final.md` are present and pass focused regression tests: migrations now round-trip, quote outages block entry and trigger timed square-off, and dashboards do not reuse stale marks. The migrations were rehearsed on a disposable PostgreSQL database with two accounts and 2,353 paper trades, with content fingerprints preserved across 049 → latest → 049 → latest. The remaining blockers are three duplicate-order paths around broker-book lag, restart, and DB failure, plus partial-exit charges that disagree with the filter in both modes. The full backend run includes five failing adversarial cases for those defects.

No application code was changed. Tests use a fake broker; no live FYERS order endpoint, production host, or production database was accessed.

## Review 3 blockers: rechecked

| Prior blocker | Result | Regression coverage |
|---|---|---|
| Migrations 050–052 had no downgrade and no production-like round-trip rehearsal. | **FIXED.** Migrations 050–053 now have down scripts, and the downgrade archives data/ownership values so upgrades can restore them. The test seeded two accounts, system configuration, 2,353 paper positions, and 40 live positions; it compared per-table row content before and after both directions. All six migration tests passed. | `tests/test_migration_roundtrip.py::test_up_down_up`, `::test_trades_made_while_rolled_back`, `::test_one_step_at_a_time`, `::test_failing_downgrade_changes_nothing`, `::test_every_new_migration_has_a_downgrade` |
| Missing live quotes alerted but could leave exposure open indefinitely. | **FIXED.** The per-account/mode outage timestamp is stored in DB, stays active through restart, blocks entries immediately, preserves broker SLs while waiting, and triggers square-off after the configured timeout. | `tests/test_quote_outage.py::TestOutage::test_long_outage_squares_off_and_stops_for_the_day`, `::test_outage_spanning_a_restart`, `::test_starting_up_in_an_outage_waits_the_full_time`, `tests/test_quote_outage.py::TestLiveBroker::test_stop_losses_stay_until_the_square_off` |
| Stale prices could be shown as current P&L. | **FIXED.** Missing marks make P&L unknown in the API and both dashboards. | `tests/test_quote_outage.py::TestDashboard::test_pnl_is_unknown_not_stale`, `::test_stored_price_is_never_used_as_if_fresh`, `tests/e2e-smoke/smoke.spec.ts` quote-down scenarios |

For migration rehearsal, `tests/test_migration_roundtrip.py` ran the actual SQL files and `scripts/downgrade_db.sh` on local PostgreSQL 15. The seeded state included 2,353 paper rows, two accounts, 40 live rows, pre-existing configuration, and post-upgrade settings/audit/halt/order state. The test checks schema and row-content fingerprints after downgrade, then checks exact restoration after re-upgrade. **All 6 migration tests passed.** This is a production-shaped synthetic fixture, not a copy of the production database.

## Remaining blockers

| # | Severity | File:line | Finding | Failing adversarial test | Required fix |
|---:|---|---|---|---|---|
| 1 | **CRITICAL** | `backend/services/orders.py:275-278` | After an unknown broker response, three readable-but-stale order/trade-book reads return `ABSENT`; the same market order is then submitted again. The fake broker accepted both orders with the same tag when visibility lagged, producing duplicate exposure. A successful read of an eventually consistent book does not prove the first order never reached FYERS. | `tests/test_order_safety.py::TestSend::test_late_orderbook_visibility_does_not_duplicate_an_accepted_order` (fails: 2 submissions, expected 1) | Do not resend an order with an unknown outcome based only on temporary absence. Retry only after a broker-documented definitive rejection or an idempotent broker mechanism. Keep the intent blocked until reconciliation proves a safe next action. |
| 2 | **CRITICAL** | `backend/services/orders.py:71-73` | `IntentStore._OPEN` includes `PLACED` entries but excludes `PLACED` closes. If the process dies after FYERS acknowledges a pending close and `orders.send` records it as `PLACED`, but before `_close_live_position` links its ID to `Position.sl_order_id`, startup recovery does not see the close. The next square-off/loss-limit retry can submit another close while the first is still working. | `tests/test_order_safety.py::TestRestartMidOrder::test_restart_after_close_ack_recovers_working_close_before_retry` (fails: PLACED close absent from unresolved intents) | Reconcile accepted working close intents after restart and atomically link/settle them before any further close. Include their purpose/status in the recovery query. |
| 3 | **CRITICAL** | `backend/services/orders.py:230-242` | When DB journaling fails, ENTRY is rejected but CLOSE/STOP_LOSS is deliberately sent without a durable intent. If that exit is accepted but its response and broker books are unavailable, the next close/recovery call has no journal entry to block it and generates a fresh tag. The test produces two simultaneous working closes. The same shared path is used by loss-limit square-off, emergency exit, and startup orphan handling. | `tests/test_order_safety.py::TestClose::test_unjournaled_unknown_close_is_not_resent_while_database_is_down` (fails: 2 working close orders, expected 1) | Make the exit journaling/uniqueness decision safe across DB failure. A second attempt must first reconcile the original tag/order or otherwise prove the first did not reach the broker; do not silently issue a fresh-tag duplicate. |
| 4 | **HIGH** | `backend/core/charges.py:66-78`; `backend/api/routes/paper_trading.py:996-1013`; `backend/models/paper_position.py:55-58`; `backend/models/position.py:72-75` | The filter prices one entry order plus two exit orders, but realized-charge persistence treats the position as ordinary independent round trips. On a ₹10 lakh entry split into 5,000-share exits at ₹102 and ₹104, PAPER persists ₹455.08 vs the filter's ₹431.47 (₹23.61 more); LIVE persists ₹407.87 (₹23.60 less), because the live row stores a weighted-average exit and charge calculation sees only one exit order. PAPER can therefore pass a minimum-net-profit threshold that its booked net result misses; LIVE's net P&L/loss-limit accounting understates charges. | `tests/test_partial_exit.py::TestChargeFilter::test_realized_partial_exit_charges_match_the_three_order_filter[PAPER]` and `[LIVE]` (both fail with the amounts shown) | Persist costs from the actual entry and each actual exit order, preserving one entry fee and two exit fees across partial-exit rows/fields. Use that same order-level model for planning and realized P&L in both modes. |

## Safety checks that passed

### Quote outage and 15:20 square-off

The focused quote-outage tests passed. They cover new-entry blocking at once, quote recovery, outage timeout, DB-backed outage state across restart, no valuation from old stored prices, retaining broker SLs before timeout, flattening only residual broker quantity after timeout, no invented exit price if the fill cannot be read, and square-off at 15:20 while quotes are unavailable. The 20-second loss monitor and the scheduled square-off also ran concurrently without duplicate closes in the covered immediate-fill case.

### REVIEW_2 close-safety invariants

The six `tests/test_review2_adversarial.py` tests passed. The broker's signed net quantity continues to cap a close; already-flat positions are not closed again; an unconfirmed SL cancellation prevents a close; and cumulative partial fills are not added twice in the covered retry/restart cases. These passing cases do not cover the three new order-journaling/recovery gaps above.

### Partial-exit switch wiring

The switch defaults off, validates as a boolean, is stored independently for PAPER and LIVE, is copied into new positions, and controls the 1R exit branches. Existing paper end-to-end and live broker partial-fill tests passed. The newly added comparison of planned vs persisted charges fails for both modes, as detailed in blocker #4.

## Test/build results

| Command | Result |
|---|---|
| `TEST_DATABASE_URL=…/stock_automation_merge_test python -m pytest -q` | **3,548 passed, 5 failed, 2 skipped, 11 warnings** (3,555 total) in 64.35s. The five failures are precisely blockers #1–4 above; partial-exit charge mismatch is parameterized into two cases. The two skips are the pre-existing `.env` setup and missing `FERNET_KEY` tests. |
| `pytest tests/test_migration_roundtrip.py` on the isolated PostgreSQL cluster | **6 passed**. This includes several thousand existing paper rows, two accounts/config rows, data-preserving rollback, and upgrade again. |
| `pytest tests/test_quote_outage.py tests/test_order_safety.py tests/test_partial_exit.py` | **128 passed, 3 failed** before adding the two partial-charge comparisons. The three failures are blockers #1–3. |
| `npm ci` | **PASS**, lockfile install; npm reported 0 vulnerabilities. |
| `npm run build` | **PASS**, TypeScript and Vite production build (2,172 modules). |
| `npm run test:smoke` against local API/database with order-capable FYERS mock | **60 passed** in 2.4 minutes. No live order method was available in the mock. |

## Exact merge blockers

1. Order submission may duplicate an already accepted order while broker books lag.
2. A working close acknowledged just before a crash is invisible to recovery and may be sent again.
3. Exit orders sent while the DB cannot journal them can be repeated after an unknown result.
4. Partial-exit realized charges do not match filter assumptions or actual order count in either mode.

Do not merge until all four have fixes and the five adversarial cases pass in the full suite.
