# REVIEW 10 — Final live readiness review

## Verdict: NOT SAFE

Commit `2066bcc` fixes the REVIEW_9 wait and in-doubt-state failures: all REVIEW_9 tests pass unchanged, including the single-line update to the REVIEW_6 live-test step list. The journal scope also remains correct under concurrent sends across eight account/symbol pairs. Two new blockers remain. A backwards app-clock step can make a still-live SEND look like yesterday to the database-down fallback, allowing a second stop order. A global kill-switch event is not written to the audit table because the code stores the sentinel `ALL` in a UUID column. The guard test itself also misses several indirect spellings, although none is used by current backend code.

All FYERS interactions in tests used fakes. No live FYERS order endpoint, production server, or production database was accessed. Test schema and data were confined to a temporary local PostgreSQL database.

## Findings

| # | Severity | Area | File:line | Reproduction / failing test | Suggested fix |
|---|---|---|---|---|---|
| 1 | CRITICAL | DB-down journal fallback and app clock rollback | `backend/services/orders.py:1101-1106`, `1122-1145` | `test_clock_rollback_cannot_hide_a_live_send_from_db_down_fallback`: send an order while the app clock is stepped back one IST date; the fake broker accepts it but hides the response. Restore the clock, take the DB down, then send a prepared second stop for the same account and symbol. `journal_in_doubt()` filters the first SEND as yesterday and the second stop is accepted; two stops remain working. | Timestamp SEND records from the database clock (or remove the date-based exclusion when time validity is uncertain). A missing, stale, or clock-skewed timestamp must be treated as in doubt. Add a regression case proving a clock step across midnight cannot permit a duplicate. |
| 2 | HIGH | Global kill-switch audit record is dropped | `backend/core/kill_switch.py:84-90`, `171-192`; `backend/utils/audit.py:35-52` | `test_global_kill_switch_action_is_persisted_in_audit_log` fails: `stop_all()` sets `account_id="ALL"`, then `audit_trade_decision` binds it to the UUID `audit_log.account_id` column. The helper catches/logs the database error; no event is stored. The smoke test also logged the invalid UUID error while all 72 UI assertions passed. | Store global events with a nullable account UUID and a separate global scope, or use an actual valid account UUID for each event. Do not report success while silently dropping the audit row. |
| 3 | MEDIUM | In-doubt guard test has indirect-spelling blind spots | `tests/test_in_doubt_guard.py:25-46` | Ran 22 adversarial source probes against `violations()`: 12 were flagged and 10 bypassed it. Examples include `getattr(x, 'cancel_' + 'unconfirmed')`, an aliased `UNKNOWN` import, `operator.eq(x.status, 'UNKNOWN')`, a `match` case, and split SQL literals. A repository-wide scan found no current backend in-doubt decision outside `orders.in_doubt`, `orders.awaiting_resolve`, `orders.symbol_in_doubt`, and `orders.IN_DOUBT_SQL`; `test_nothing_outside_orders_py_decides_in_doubt_itself` passes. | Strengthen the guard to resolve imports/aliases and constant expressions, or use a lint rule that prevents indirect reads of these fields. This is a future regression gap, not an observed current duplicate-order path. |

## Requested checks

### REVIEW_6 test update and REVIEW_9 regression tests

Changed only the expected step list in `tests/test_review6.py`: inserted `stop-loss tightened by one tick` after `stop-loss working`. The diff is exactly that one added line. `TestLiveTestOrder::test_the_whole_cycle` passes.

All REVIEW_9 tests pass unchanged. The four never-arrived cases, clock-skew/wait checks, `cancel_unconfirmed` parity checks, manual-stop handling, and one-tick live test modification all passed in the full runs. The tests confirm the wait is measured from the database-recorded SENDING time, app/database skew is refused, an old `created_at` does not shorten the wait, a missing send offset is refused, and the wait survives restart. Migration round-trip verification covers 049 → 058 → 049 → 058 with realistic seeded records.

### In-doubt decision path and guard sabotage checks

Current order recovery, dashboard, and modification paths call the centralized `orders.in_doubt()` / `orders.awaiting_resolve()` predicates or use `IN_DOUBT_SQL`. No current backend path that decides whether an order may still be working was found outside the central helpers. The normal repository scan test passes. The separate 22-probe exercise exposed the 10 guard blind spots listed above.

### DB-down journal and send scope

The new `test_concurrent_journals_keep_each_accounts_symbol_scope` interleaves eight prepared sends spanning eight account/symbol pairs. Every durable SEND records the correct account and symbol, all sends complete, and the journal reports no false in-doubt state afterward.

Existing journal tests passed for DB outage during order checks, unreadable or missing journal, torn/corrupt lines, disk-full write failure, durable file and directory fsync before a broker call, old SEND lines without a symbol, and recovery after journal loss. A rollback to the pre-2066 parser sees the new six-field SEND and CLEAR/DOUBT records as damaged/unrecognized; that parser then cannot vouch that an order was never sent, so it fails closed. Journal rotation checks that no unfinished order remains before archive/rename and fsyncs both directories. Previous-IST-day entries are intentionally ignored under the assumption that FYERS intraday DAY orders expire at the session boundary; the newly reproduced clock rollback violates that assumption because an order can be journaled under the wrong day.

The new rollback regression disproves the journal’s current safety under an app clock change: the DB-down fallback can miss a live order and send a second stop. This is the critical live blocker.

### Earlier reviews and data migration

All available REVIEW_1–REVIEW_9 test coverage passed except the two new failures in this report. The requested REVIEW_9 tests pass unchanged; account isolation, close safety, duplicate-order protection, quote-outage handling, partial exits, stop modification, and kill-switch order blocking remain covered by the passing regression tests. REVIEW_1 and REVIEW_3 report files are not present in this checkout, so those historical reports could not be independently re-read.

`tests/test_migration_roundtrip.py` passed all 6 tests, including 049 → 058 → 049 → 058. It seeds two accounts, over two thousand paper positions, live positions, and configuration rows; the schema/data snapshots remain identical across downgrade and re-upgrade. I also cloned the local test database, seeded a pre-058 SENDING order with `updated_at` seven minutes after `created_at`, ran the actual migration SQL, and verified `sent_after` backfilled to 420 seconds. Migration 058 sets `sent_after` once on transition to SENDING, and the wait uses the database clock. Existing send-time and restart tests pass.

## Verification

The final backend run used the temporary local PostgreSQL cluster and included the two new failing tests. Each random seed collected 4,163 tests and produced the same result:

| Random seed | Result |
|---:|---|
| 1 | 4,159 passed, 2 failed, 2 skipped |
| 42 | 4,159 passed, 2 failed, 2 skipped |
| 99 | 4,159 passed, 2 failed, 2 skipped |
| 123 | 4,159 passed, 2 failed, 2 skipped |
| 777 | 4,159 passed, 2 failed, 2 skipped |
| 2025 | 4,159 passed, 2 failed, 2 skipped |
| 2026 | 4,159 passed, 2 failed, 2 skipped |
| 731947 | 4,159 passed, 2 failed, 2 skipped |
| 99999 | 4,159 passed, 2 failed, 2 skipped |
| 8675309 | 4,159 passed, 2 failed, 2 skipped |

The same two failures occurred every time: `test_clock_rollback_cannot_hide_a_live_send_from_db_down_fallback` and `test_global_kill_switch_action_is_persisted_in_audit_log`. The two skips are existing environment-only checks for `.env` and `FERNET_KEY`.

| Check | Result |
|---|---|
| Focused REVIEW_8/9, in-doubt, and journal tests | 116 passed before the two final adversarial tests were added. |
| New concurrent journal scope test | Passed in all ten final full-suite runs. |
| Migration round-trip | 6 passed; 049 → 058 → 049 → 058 with seeded data. |
| Frontend build | `npm run build`: passed (TypeScript and Vite). |
| Browser smoke suite | `npm run test:smoke`: 72 passed. Smoke logs exposed the dropped global kill-switch audit record. |
| `test_review6.py` diff | Exactly one inserted expected step; no other change in that file. |
| `git diff --check` | Passed before this report was added; rerun at handoff. |

## Disposition

**NOT SAFE.** The journal’s app-clock date filter can allow a duplicate protective stop when the database is unavailable. The global kill switch also fails to leave an audit record. Fix both application paths, then rerun the ten-seed suite and the smoke suite before enabling live trading.
