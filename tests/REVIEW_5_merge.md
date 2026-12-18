# Review 5: `fix/audit-findings`

Reviewed through `5159f1e` (`test: close the gaps found by breaking the safety code on purpose`), based on the requested post-`05953c7` changes. The worktree is on `codex/review-merge-2`. No application code was changed. All broker interactions in tests used `FakeBroker`; no live FYERS order endpoint or production service/database was contacted.

## Verdict

**NOT SAFE TO MERGE.** A database outage after a prepared order is saved but while its attempt marker is being written can make a broker accepted close look as if it was never sent after restart. With a delayed broker book, restart recovery marks it `NOT_PLACED`; the next ordinary close retry submits a second full-size sell. The new adversarial test reproduced two working 10-share sells against a 10-share long position.

## Findings

| # | Severity | File:line | Finding | Failing test | Suggested fix |
|---|---|---|---|---|---|
| 1 | **CRITICAL** | [`backend/services/orders.py:336`](/Users/amit/Documents/stock_Automation-codex/backend/services/orders.py:336), [`backend/services/order_recovery.py:207`](/Users/amit/Documents/stock_Automation-codex/backend/services/order_recovery.py:207) | For an already-prepared order, `orders.send()` logs and ignores failure to persist `attempts`, then dispatches anyway. If the response is ambiguous and persisting `UNKNOWN` also fails, the durable row remains `PENDING, attempts=0`. After restart, process-local `_sent` is gone; when the broker order/trade books temporarily omit the accepted order, `settle_exit()` treats it as never sent and writes `NOT_PLACED`. The next close (including loss-limit or scheduled square-off) sends a new tag and a second full-size close while the first is still working. The same `prepared=True` path is used for protective stops and emergency exits. | `tests/test_order_safety.py::TestRestartMidOrder::test_db_outage_after_prepare_cannot_make_sent_close_look_unsent` (fails: two working sells, O1 and O3, each qty 10) | Do not send a prepared order unless a durable “attempting” transition succeeds, or otherwise make the state conservatively recover as possibly sent. Never infer “not sent” from a zero counter when dispatch could have happened; persist dispatch intent before the broker call and keep it blocking across process restarts and delayed books. |

## Requested checks

### Prior five failures

The original close-ack restart regression and late order-book visibility test remain unchanged and pass. The two original charge tests were modified to persist the newly added per-order exit data (`earlier_exits`/`exit_fills`); both updated PAPER and LIVE cases pass. The old “unjournaled close” test was changed to assert fail-closed behavior when saving the intent itself fails; that updated test passes with zero closes sent. Its prior exact assertion required exactly one working close, so the original test body was not run unchanged. Thus the requested five unchanged checks are **not all unchanged**: two pass as-is, while three were edited/replaced. The uncovered failure above is a different window: intent save succeeds, then the attempt/status writes fail.

The new charges sweep compared recorded charges to filter charges for every share quantity from 1 through 10,000, in LONG and SHORT directions and with partial exit enabled and disabled. All combinations passed. This complements the real execution tests for both modes and all four direction/partial-exit combinations.

### Duplicate and oversized order probes

The latest order-safety tests exercise entries, closes, stop orders, emergency exits, square-off/restart recovery, unresolved-order handling, manual Resolve, stale order/trade books, network timeouts, and database failures. The direct order-call AST guard still finds FYERS `place_order` going through `backend/services/orders.py` (and the unused `exit_positions` wrapper). The ordinary restart-after-close-ack test passes. Manual Resolve tests and browser flows pass; the Resolve route records the user's finding and does not resend the uncertain order.

The additional failure-injection test covers the gap missed by those cases: database failure after `prepare()` but during `attempted()` and status marking, a timed-out accepted close, stale readable broker books, restart, and the real subsequent `close()` path. It observes two simultaneously working sell orders of 10 shares each against a 10-share long. This is the merge blocker. The same shared `orders.send(..., prepared=True)` path means protective-stop and emergency-exit legs need the same treatment.

### Quote outage handling

The focused quote-outage tests passed. A single dark symbol is stopped and squared off on its own after the configured timeout; other positions remain open, their broker stops remain, and the account is not globally halted. A sufficiently broad outage uses the feed-wide fallback (default threshold is half of today's selected watchlist), squares off all affected positions after the timeout, and halts the account for the day. Tests cover the threshold boundary, restart persistence, temporary gaps, stale-price suppression, stopped symbols, and recovery. The smoke suite also passed the dashboard's quote-outage cases.

### Charges and migrations

The expanded 1–10,000-share charge comparison passed for PAPER and LIVE accounting, both partial-exit settings, and both directions. Small/odd quantities and the brokerage-cap range are included.

The migration round-trip suite passed **6/6**. On an isolated local database it seeded 2,353 paper positions, 40 live positions split across two accounts, and configuration rows; upgraded 049→053, downgraded to 049, upgraded again, and checked table fingerprints/counts. One-step downgrades and preservation of trades created during rollback also passed. No seeded rows were lost in the tested cycle.

## Test and build results

| Check | Result |
|---|---|
| Focused order-safety, quote-outage, and partial-exit suite before adding the new regression | **211 passed** |
| New DB-outage/restart regression | **Failed as expected**: two live working closes, each 10 shares |
| Charge equality sweep, quantities 1–10,000 × direction × partial-exit mode × PAPER/LIVE | **Passed** |
| Full backend suite with temporary local PostgreSQL | First run: **3,632 passed, 1 failed, 2 skipped**, 11 warnings; 69.18s. Final rerun: **3,629 passed, 4 failed, 2 skipped**, 12 warnings; 68.67s. The duplicate-close regression failed in both runs. Three unrelated rate-limit tests returned HTTP 429 only in the final full-suite run; rerunning those three tests alone passed **3/3**. Skips are pre-existing `.env` setup and missing `FERNET_KEY` prerequisites. |
| Migration round-trip 049→053→049→053 | **6 passed** |
| Frontend production build (`npm run build`) | **Passed** (`tsc -b`, Vite build) |
| Browser smoke suite against local API, temporary PostgreSQL, and mock FYERS | **63 passed** in 2.4 minutes |

The corrected reproduction (two genuine sell orders) failed in the final full-suite run. No application source changed between either full-suite run. The intermittent 429s appear to depend on request volume/order in the test process; they were not reproducible in isolation.

## Required fix before merge

Close the prepared-order journaling window and add durable regression coverage for DB failure at each step (`prepare`, attempt marker, broker call, order-book reconciliation, terminal status write), including restart and delayed-book behavior for close and stop-loss intents. Re-run the full backend suite and this test before considering merge.

**NOT SAFE TO MERGE**
