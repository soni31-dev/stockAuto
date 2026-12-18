# REVIEW 8 — Stop cancellation confirmation and live readiness

## Verdict: NOT SAFE TO MERGE

Rule 1 is now exercised with a broker book that first confirms the old stop is cancelled, then lags only the new close. The three new cancellation-race tests pass: a stop filled during cancellation sends no close; a partially filled stop closes only the remaining quantity; and an unconfirmed cancellation sends no close, remains in doubt, and raises the no-stop warning and alert. No application code was changed, no real FYERS order endpoint was called, and no production host or database was accessed.

The full backend suite is not green: the same four tests fail in all three randomized runs. They expect a new protective stop after an order has been explicitly resolved as “never arrived,” although the app still has no positive FYERS evidence that the prior order is gone. That refusal is conservative against a late order reversing the position, but it leaves the position without a stop and the dashboard action unavailable. The team needs to resolve this behavior and its tests before merge/live use.

## Rule 1 fixture and test changes

Updated only fixture/setup code in `tests/test_review6.py::lost_close` and the two direct lost-close setups in `tests/test_order_safety.py`. Each setup now snapshots the broker’s pre-close order IDs, allows the old stop to appear cancelled in the broker book, and hides only the later close order to simulate lag. Assertions in those tests were not changed.

Added three dedicated tests in `tests/test_review7_rules.py`:

- `test_review8_stop_filled_during_cancel_is_not_replaced`
- `test_review8_partial_stop_fill_closes_only_broker_remainder`
- `test_review8_unconfirmed_stop_cancel_is_unknown_and_alerted`

The existing Rule 1 tests also cover a cancel acknowledgement without terminal book evidence, an absent stop, configured confirmation waiting, and the rule applying to scheduled square-off, loss-limit, and quote-outage closes.

## Findings

| # | Severity | Area | File:line | Failing test / behavior | Suggested fix |
|---|---|---|---|---|---|
| 1 | HIGH | Re-protecting an open position after an order is resolved as not arrived | `backend/api/routes/orders.py:187-219`; `backend/services/order_recovery.py:322-326` | Four tests fail consistently: `TestClose.test_close_that_never_arrived_is_neither_sent_again_nor_given_a_stop`, `TestEntry.test_unknown_stop_loss_is_never_placed_twice`, `TestRestartMidOrder.test_while_the_stop_loss_was_being_sent`, and `TestLivePartialExit.test_never_arrived`. After Resolve, an order with no known FYERS ID cannot be positively confirmed terminal; the manual stop endpoint returns 409 and the position remains unprotected. | Define and document the operator recovery policy for this state. Preserve the no-reversal guard; provide a supported, audited way to restore protection only when it cannot coexist with a possibly live sell order. Update the conflicting expected behavior only after that policy is chosen. |

The four failures are not caused by the pre-close fixture bug: the fixtures now let the original stop reach a positively cancelled state before attempting the close. The failing cases concern later recovery of orders that have no broker order ID or whose “never arrived” status is only the operator’s decision. The implementation’s refusal avoids placing another sell-side order while an old one could still appear, but leaves a real operational gap.

## Verification

All tests used the local `stock_automation_live_review_test` database and fake/mock brokers. `config/.env.test` was used by the test harness; production `.env`, production database, and `stockauto.duckdns.org` were not accessed.

| Check | Result |
|---|---|
| Focused order-safety/review suites | 416 passed, 4 failed. All three new Rule 1 tests passed. |
| Full backend suite, random seed 1 | 4,040 passed, 4 failed, 2 skipped; 4,046 collected. |
| Full backend suite, random seed 2026 | 4,040 passed, 4 failed, 2 skipped; same four failures. |
| Full backend suite, random seed 731947 | 4,040 passed, 4 failed, 2 skipped; same four failures. |
| Migration round-trip | `tests/test_migration_roundtrip.py`: 6 passed, including the seeded 049-to-latest round-trip. |
| Frontend production build | Passed: TypeScript and Vite build. |
| Browser smoke tests | 72 passed. Smoke-generated tracked screenshots were restored. |
| Diff check | `git diff --check` passed. |

The two skipped backend tests are the existing environment-dependent FERNET-key and `.env` setup tests. Smoke-test logs included expected mock quote-outage and dummy Telegram-failure messages; no credentials were printed.

## Review disposition

The Rule 1 fixture corrections and added race tests are ready. The branch is **NOT SAFE TO MERGE** while the four deterministic backend failures remain and the policy for re-protecting these quarantined positions is unresolved. No assertion was changed to hide that conflict.
