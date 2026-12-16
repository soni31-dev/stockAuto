# REVIEW 9 — Final review before live trading

## Verdict: NOT SAFE

Do not enable live trading. The revised “never arrived” checks and several race tests pass, but the wait can be bypassed by app clock changes or by creating an intent well before its journaled send. More critically, an accepted stop with `cancel_unconfirmed` is not treated like `UNKNOWN`: the API refuses Resolve, the banner does not identify the unresolved order, another stop can be sent, and the stop can be modified. These paths can leave competing orders live. All broker interactions in these tests use `FakeBroker`; no real FYERS order endpoint, production server, or production database was accessed.

## Findings

| # | Severity | Area | File:line | Failing test / evidence | Suggested fix |
|---|---|---|---|---|---|
| 1 | CRITICAL | Never-arrived wait uses intent creation time and app wall clock | `backend/services/orders.py:471-472`; `backend/services/order_recovery.py:643-649` | `test_wait_starts_at_journaled_send_not_intent_creation` gets HTTP 200 and sends a stop before five minutes have elapsed from the journaled send. `test_app_clock_jump_does_not_satisfy_the_persisted_wait` gets HTTP 200 after advancing the app clock. | Persist the send-attempt timestamp in durable state and calculate elapsed time from a trusted monotonic/server-side source that cannot be advanced by an application clock jump. Require the current timestamp and full clean broker read at the final serialized send boundary. |
| 2 | CRITICAL | Cancel-unconfirmed stop does not block a replacement stop | `backend/services/orders.py:1217-1222` | `test_cancel_unconfirmed_blocks_replacement_orders` sends a second stop while the first stop remains working and marked `cancel_unconfirmed`. | Treat accepted `cancel_unconfirmed` stops as unresolved/live in every order-creation guard; require positive terminal broker evidence before any replacement. |
| 3 | CRITICAL | Cancel-unconfirmed stop remains modifiable | `backend/services/orders.py:1456-1460` | `test_cancel_unconfirmed_stop_cannot_be_modified` shows `orders.modify_stop` sends a modification for the in-doubt stop. | Reject modifications for `cancel_unconfirmed` intents before calling the broker, as for `UNKNOWN`. |
| 4 | HIGH | Resolve route excludes cancel-unconfirmed intents | `backend/api/routes/orders.py:95-97` | `test_resolve_endpoint_accepts_cancel_unconfirmed_like_unknown` returns 404. | Include accepted-but-cancel-unconfirmed intents in the same safe Resolve workflow as `UNKNOWN`, preserving the no-order behavior of Resolve. |
| 5 | HIGH | Unprotected-position status omits cancel-unconfirmed | `backend/services/order_recovery.py:202-206` | `test_banner_marks_cancel_unconfirmed_as_unresolved` finds the position warning does not identify an unresolved order; the intent is also absent from the unresolved list. | Include this state in unresolved-order queries and show the explicit warning/banner until positive broker evidence resolves it. |
| 6 | HIGH | Late order can remain alongside the new stop if its cancellation is unconfirmed | `backend/services/order_recovery.py:703-710` | `test_lost_close_turning_up_while_the_stop_is_sent_is_cleaned_up` verifies the app calls `cancel_and_confirm`, raises a CRITICAL alert, and records doubt. When the broker does not confirm cancellation, both orders can remain working. | Keep the position quarantined and prohibit further order actions until terminal state is positively confirmed; add operational escalation that clearly identifies both live orders. A cancellation request/acknowledgement is not proof the duplicate exposure is gone. |
| 7 | LOW | Existing live test-cycle expectation is stale | `tests/test_review6.py` (`TestLiveTestOrder::test_the_whole_cycle`) | The test expects the prior step list and fails because the live test now includes “stop-loss tightened by one tick.” No production behavior failure was found in the dedicated modify tests. | Update the expected step list when authorized; this review did not alter this older test because the requested existing-test edits were limited to the four named cases. |

## Requested “never arrived” test updates

Updated the setup in the four named tests in `tests/test_order_safety.py`, without changing their other assertions. Each now checks that a typed request before the wait returns 409 without sending, that any working same-symbol order blocks the request with 409, and that a clean broker book after the wait permits exactly one stop for the held quantity. Focused run:

```text
tests/test_order_safety.py::TestEntry::test_unknown_stop_loss_is_never_placed_twice PASSED
tests/test_order_safety.py::TestClose::test_close_that_never_arrived_is_neither_sent_again_nor_given_a_stop PASSED
tests/test_order_safety.py::TestLivePartialExit::test_never_arrived PASSED
tests/test_order_safety.py::TestRestartMidOrder::test_while_the_stop_loss_was_being_sent PASSED
4 passed
```

Added `tests/test_review9_live.py` with checks for delayed/lost-order races, concurrent admin confirmations, restart during the wait, partial held quantity, app clock jumps, send-attempt versus intent-creation timing, and `cancel_unconfirmed` behavior. The concurrent-confirmation test permits only one stop. Restart and partial-quantity tests pass. The late-order test confirms the app attempts `cancel_and_confirm` and alerts CRITICAL; a broker that refuses to confirm that cancellation can still leave both orders working, so this remains a live blocker.

## Manual stops and live test-order modification

The REVIEW_8 regression tests for manually placed FYERS stops and the live test-order modify path pass: manual stops are detected and displayed, clear the missing-stop banner, and are not modified or cancelled by the app. The live test tightens the accepted stop by one tick through `orders.modify_stop`; a failed modification leaves the recorded/original stop unchanged. `tests/test_review6.py::TestLiveTestOrder::test_the_whole_cycle` has only a stale expected-step-list failure, described above.

## `cancel_unconfirmed` parity with `UNKNOWN`

It does not currently behave like `UNKNOWN`. The four new tests independently reproduce failures for banner/unresolved listing, Resolve, replacement order prevention, and modification prevention. These are direct order-safety blockers, regardless of whether other close flows correctly mark the intent in doubt.

## REVIEW_1 through REVIEW_8 regression review

The available prior review suites and safety tests were included in the full backend runs. Migration tests and the prior close-safety, duplicate-order, quote-outage, account-isolation, and manual-stop checks passed in the repeated runs. The earlier REVIEW_8 finding about re-protecting a position after an operator marks an order “never arrived” is now addressed by the four requested fixture/test updates: they demonstrate the permitted flow only after elapsed wait and a fresh clean broker book. The new wait-bypass and cancel-unconfirmed findings in this report prevent a live-ready verdict. The older live test-cycle step assertion remains stale and is not counted as an application safety defect.

## Verification

All tests used the local PostgreSQL database `stock_automation_live_review_test` on the temporary local cluster and mocked FYERS. The full suite was run with ten random seeds:

| Random seed | Result |
|---:|---|
| 1 | 4,108 passed, 7 failed, 2 skipped |
| 2026 | 4,108 passed, 7 failed, 2 skipped |
| 731947 | 4,108 passed, 7 failed, 2 skipped |
| 42 | 4,108 passed, 7 failed, 2 skipped |
| 99 | 4,108 passed, 7 failed, 2 skipped |
| 123 | 4,108 passed, 7 failed, 2 skipped |
| 777 | 4,108 passed, 7 failed, 2 skipped |
| 2025 | 4,108 passed, 7 failed, 2 skipped |
| 99999 | 4,108 passed, 7 failed, 2 skipped |
| 8675309 | 4,108 passed, 7 failed, 2 skipped |

The same seven failures occurred in each run: six failures from the new wait/cancel-unconfirmed tests and the stale REVIEW_6 step-list assertion. The two skipped tests are existing environment-dependent tests (Fernet key and `.env` setup).

| Check | Result |
|---|---|
| Migration round-trip | `tests/test_migration_roundtrip.py`: 6 passed; seeded round-trip 049 → latest (057) → 049 → 057. |
| Frontend production build | `npm run build`: passed (TypeScript and Vite). |
| Browser smoke tests | `npm run test:smoke`: 72 passed. Generated tracked screenshots were restored. |
| Diff hygiene | `git diff --check`: passed before report creation; rerun after report. |

## Disposition

**NOT SAFE FOR LIVE.** Blockers are the wait bypasses and the four `cancel_unconfirmed` parity failures. Do not enable live trading until these paths are fixed and the full randomized suite passes. The unresolved late-order cancellation case also requires a safe, positively confirmed terminal state before the system can claim duplicate exposure has been removed.
