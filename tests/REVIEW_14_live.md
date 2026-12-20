# REVIEW_14 — live pre-merge review

**Verdict: NOT SAFE**

Reviewed `codex/review-14` at `a0b7c74` against the REVIEW_13 blockers and the admin hold-release addition. The watchdog, ordinary hold recovery, and admin release checks pass in the covered cases. Two single-failure paths still fail open or leave the dangerous stop active, so this branch is not safe to merge for live use.

## Blockers

| # | Severity | File:line | Finding | Reproduction / failing regression test | Suggested fix |
|---|---|---|---|---|---|
| 1 | BLOCKER | [backend/services/orders.py](/Users/amit/Documents/stock_Automation-codex/backend/services/orders.py:1107), [backend/api/routes/orders.py](/Users/amit/Documents/stock_Automation-codex/backend/api/routes/orders.py:199) | Admin release appends `RELEASE` to the journal before deleting the DB hold. If that one DB operation fails, the request errors after the journal says the hold is gone. With the DB still unavailable, a fresh process sees neither a journal hold nor a DB hold, and `symbol_in_doubt()` can allow an order in that symbol. The DB row may still exist, but it is unavailable to this process. | Add/run `test_release_db_failure_keeps_hold_blocking_after_restart`: cause the DB delete to fail after the `RELEASE` journal write, clear process hold cache, make DB reads fail, then assert `orders.send()` sends nothing. Current journal state instead reports the hold released. | Keep the journal conservatively held through the DB operation. For example, journal a pending-release state treated as held, delete the DB row, then append a durable final `RELEASE`; a failed DB operation must leave a journal state that blocks. Audit only after the durable release. |
| 2 | BLOCKER | [backend/services/stop_watchdog.py](/Users/amit/Documents/stock_Automation-codex/backend/services/stop_watchdog.py:127), [backend/services/stop_watchdog.py](/Users/amit/Documents/stock_Automation-codex/backend/services/stop_watchdog.py:428) | A wrong-side working stop is only queued for cancellation when the broker positions response contains that symbol. `_wrong_side_held()` returns `None` when the row is absent, so `to_cancel` gets no item and no hold is created. A single lagging/partial positions response therefore leaves the wrong-side stop working and the symbol without a durable hold, despite the order book positively showing the dangerous stop. This does not meet the immediate cancel-and-hold rule. | Add/run `test_wrong_side_stop_with_missing_broker_position_row_is_cancelled_and_held`: keep the wrong-side stop visible, omit that symbol from the positions response, and assert cancellation is confirmed and all order paths remain blocked. Current implementation neither queues cancellation nor creates the hold. | On detecting the wrong-side order, set a durable blocking hold even when current net quantity is unavailable, and run cancel-and-confirm. Keep the hold until positive FYERS evidence settles the symbol; do not allow a replacement stop or close based on an unknown quantity. |

## Checks that passed

- `stop_protects()` accepts SL-M and protective-side SL-L, and checks side, quantity, and trigger tolerance. A same wrong trigger/limit needs two consecutive cycles; wrong side is immediate when the positions row is present. The live broker quantity comparison and the existing two-cycle quantity monitor are exercised by `tests/test_stop_limit.py`.
- Automatic stale-hold settlement retains a hold for unreadable positions/order book, absent symbol rows, nonzero broker quantity, or any working order. It releases only on positive flat/no-working-order evidence. `HOLD` journal fallback blocks close/stop paths after restart with DB unavailable, and rotation carries unreleased holds. These checks pass in `tests/test_stop_limit.py` and `tests/test_hold_journal.py`.
- The admin release route is admin-only, requires the exact typed phrase, re-reads FYERS, refuses a visible position, working order, or unreadable position/order book, and does not send an order. A second release returns 404; a journal-only hold can be released when the DB is available. The normal-path audit and ordering checks pass in `TestTheAdminReleaseOfAHold`.
- Migration round-trip `049 → 061 → 049 → 061` passed. `tests/test_migration_roundtrip.py` seeded two accounts, system config, 2,353 paper positions, and 40 live positions, and checks data fingerprints across downgrade/upgrade.

## Regression results

- Full backend suite, seeds `1` through `10`, against the local temporary PostgreSQL database: **each run: 4,382 passed, 2 skipped, 11 warnings**. Skips were the existing `.env` setup test and the encryption test requiring `FERNET_KEY`.
- Frontend: `npm run build` — passed (`tsc -b` and Vite production build).
- Scratch-copy smoke suite: `TEST_DATABASE_URL=postgresql://amit@127.0.0.1:55433/stock_automation_review11_test E2E_PYTHON=/private/tmp/stockauto-review10-venv/bin/python npm run test:smoke` — **72 passed**. It ran from `/private/tmp/stockauto-review14-smoke`; the original `tests/screenshots` had no diff.
- No production service or database was accessed. The FYERS integration used the repository's mocked test setup.

## Known issues

No additional multi-failure issues found in this review. The two skipped tests above are environment-dependent and unrelated to the reviewed hold/watchdog changes.
