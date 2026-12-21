# REVIEW_16 — Live readiness re-review

## Verdict: NOT SAFE

One blocker remains: the stray-stop sweep can retain multiple working stops whose aggregate quantity exceeds the position. If they trigger, the excess quantity can reverse the account. The PENDING release fix and the tested regression checks pass.

## Blockers

| Severity | Area | File:line | Finding / evidence | Required fix |
|---|---|---|---|---|
| BLOCKER | Stray stop quantity | [backend/services/stop_watchdog.py](/Users/amit/Documents/stock_Automation-codex/backend/services/stop_watchdog.py:252) | For a filled net long, every unattached sell stop is retained (`row.side == -tsign`) without comparing its remaining quantity to the trade-book exposure or to other working stops. `traded_net_by_symbol()` computes signed quantity ([orders.py](/Users/amit/Documents/stock_Automation-codex/backend/services/orders.py:2287)), but the sweep uses only its sign. Reproduction: `tests/test_stop_limit.py::TestStrayStops::test_a_stop_right_after_entry_with_positions_lagging_is_kept` sets a long position of 10 with its attached stop for 10, adds another tagged sell stop for 10, then removes the positions row. Both stops remain working. If both trigger, the broker can sell 20 against 10 shares and leave a short position. This is a normal executable state; no additional failure is required. | Reconcile aggregate remaining working stop quantity against positively evidenced held quantity, including attached and unattached stops. Cancel and confirm excess stops, place/retain a symbol hold if reconciliation is uncertain, and add a regression asserting total executable stop quantity cannot exceed exposure during position lag. |

## Checks requested

### PENDING without CONFIRMED

The fix is effective for the tested DB-up/row-gone case. `known_hold()` now falls back to `_pending_hold()` after a successful DB read returns no row, and `symbol_in_doubt()` uses the same pending-release fallback. The new pending-release tests exercise the order gates and recovery sweep. A PENDING release remains held until `RELEASE_CONFIRMED` is recorded.

### Stray stop classification

The sweep now reads the order book and trade book. It keeps a correctly sided stop when trade-book executions show an open signed position even if the positions endpoint is lagging. It cancels a tagged stop immediately when the trade book proves no entry or a fully exited position. If the trade book cannot be read, the ordinary unknown-position path alerts and does not cancel. The aggregate-quantity gap above means that “correctly sided” is currently too broad: a duplicate or oversized stop can remain executable.

## Known issues

- When the trade book is unreadable but the positions or DB direction indicates that a tagged stop would add to the position, the implementation cancels it (`stop_watchdog.py` around lines 234–244; covered by `test_unreadable_trade_book_still_cancels_a_stop_that_would_add`). This differs from the unqualified “unreadable trade book = no cancel + alert” rule. It requires a trade-book outage plus stale or contradictory position/DB direction to endanger an otherwise protective stop; treat as a known issue under the supplied two-failure severity rule. Prefer making unreadable trade-book state uniformly no-action + alert.
- A stray stop remains executable during the broker cancel/confirmation round trip. There is no extra two-cycle grace period; the sweep starts cancellation as soon as it classifies the stop. If cancellation cannot be confirmed, the position is held and alerted rather than treated as safely cancelled. The remaining exposure window is the ordinary cancel/fill race, which is handled by confirmation and the in-doubt/hold flow.

## Regression results

- Backend suite, 10 randomized seeds: each run passed **4,406 tests**, with **2 skipped** and **11 warnings**. The skips were the configuration test (no `.env` fixture) and encryption test (`FERNET_KEY` unset). No application secrets were read or printed.
- Migration round trip: the full suite's `tests/test_migration_roundtrip.py` passed. It creates a production-sized copy (2,353 paper positions and two accounts), then verifies 049 → latest → 049 → latest with schema and row-content fingerprints. Latest in this checkout is migration 061.
- Frontend build: `npm run build` passed (Vite transformed 2,179 modules).
- Scratch-copy frontend smoke suite: `npm run test:smoke` passed **72/72** tests. The scratch copy was under `/private/tmp`; tracked screenshots were unchanged.

