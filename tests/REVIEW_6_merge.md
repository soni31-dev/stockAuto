# Review 6 — `fix/audit-findings` at `807cd65`

**Verdict: NOT SAFE TO MERGE.** The active-close uniqueness constraint and the forward-only order state machine close several earlier races, and all existing tests pass across three randomized runs. However, the fallback journal can lose evidence that a close was sent, which permits a duplicate close after recovery, and the admin Resolve flow can release an order slot while an old broker order is merely absent from a lagging book. Both can reverse a position. The dashboard also fails to identify the unprotected position while a close is unresolved.

No production server/database was accessed and no live FYERS endpoints were called. Tests used the temporary local PostgreSQL database and fake FYERS broker.

## Scope and change review

Reviewed `807cd65` and its changes after review commit `1ace7b0`. The required test `test_db_outage_after_prepare_cannot_make_sent_close_look_unsent` is **byte-identical** to the function at `1ace7b0` (verified by extracting and comparing the function source from both commits).

The edits to older tests are legitimate and do not weaken the safety assertions:

- `PENDING`/`PLACED`/`DONE` were renamed to `SENDING`/`ACCEPTED`/`FILLED`, matching the new persisted state names. Assertions still check the sent order, status, and recovery behavior.
- The DB-down-after-prepare case now expects zero close orders if the send intent cannot be durably recorded. This is fail-closed: it preserves the position/stop instead of issuing an untracked close.
- Partial-exit charge tests now include actual `earlier_exits` / `exit_fills` data used by the revised charge calculation. They still compare filter estimates to recorded charges; the added size sweep checks quantities 1–10,000.
- Tests now treat an absent broker position as unknown, while a listed zero-quantity position is evidence of closure. This narrows false closure rather than weakening coverage.
- The missing-stop behavior after an unconfirmed close is a defensible duplicate-order safeguard, but the UI must clearly expose the resulting risk; currently it does not (see finding 6).

## Findings

| # | Severity | Area | File:line | Finding / reproduction | Suggested fix |
|---|---|---|---|---|---|
| 1 | CRITICAL | Close journal / recovery | `backend/services/orders.py:396-398, 416-424`; `backend/services/order_recovery.py:82-88` | A journal file is the only durable indication that an order may have been sent when DB writes fail. If it is missing after restart, `never_sent()` treats a `CREATED` intent as unsent. `test_lost_journal_record_cannot_reopen_a_close_slot` reproduces: accepted close is hidden from broker books, journal is lost, recovery cancels intent/restores protection, and a second full-size close is sent. Missing, torn/partial and invalid-UTF8 journals are separately covered by `test_damaged_journal_never_says_an_order_was_not_sent`; all three fail (invalid UTF-8 raises rather than failing closed). | Make fallback evidence durable and integrity checked, and treat missing, malformed, or unreadable evidence as UNKNOWN. Do not release the unique close slot until broker evidence conclusively settles the order. Consider durable per-intent records with checksums and a recovery policy that cannot infer “not sent” from absence. |
| 2 | CRITICAL | Journal replay race | `backend/services/orders.py:401-414` | Replay reads the journal, then rewrites it using a second read and replace. An append between the second read and `replace()` is discarded. `test_replay_does_not_overwrite_a_record_appended_during_replace` injects exactly this race and loses T2. A lost close tag can later be treated as unsent (finding 1). | Serialize append/replay across processes and use a replay protocol that cannot overwrite concurrent appends. Preserve and fsync the replacement and directory before considering records consumed. |
| 3 | HIGH | Journal durability | `backend/services/orders.py:386-394` | File contents are flushed and fsynced before broker dispatch, but the containing directory is not fsynced after first file creation. A crash can lose the new directory entry despite file-data fsync. `test_new_journal_entry_and_directory_are_durable_before_send` fails because it observes no directory fsync. Disk-full write errors do fail closed in `test_nowhere_to_record_it_means_not_sent` (passes), but partial/corrupt evidence after an earlier send remains unsafe (finding 1). | Fsync the parent directory after creating/replacing the journal, and make the failure policy conservative when persistence cannot be verified. |
| 4 | CRITICAL | Resolve / stale broker books | `backend/api/routes/orders.py:46-63`; `backend/services/orders.py:50-61` | Resolve accepts an operator’s “not arrived” decision based on an empty readable book, marks the intent RESOLVED, and releases the active-close slot. A late FYERS answer/order can then appear. `test_late_broker_visibility_after_resolve_cannot_allow_another_close` reproduces two working full-quantity sells. State transitions are forward-only, but allowing `UNKNOWN→RESOLVED` based on one snapshot removes the protection too early. | Do not release the active close on a negative snapshot. Require an authoritative broker cancellation/rejection or a quarantine/cooldown that continues tracking the original client tag and prevents another close until late visibility can no longer create an order. Resolve must not make a possibly sent order disappear from recovery. |
| 5 | HIGH | Unprotected position visibility | `backend/services/order_recovery.py:104-115`; `frontend/src/components/shared/UnresolvedOrders.tsx:44-64` | On an unresolved close, the stop is deliberately not restored; the server alert includes “NO STOP-LOSS” and Resolve. The dashboard panel says only that the order may exist and no new trades will be taken. `test_unconfirmed_close_panel_warns_no_stop_loss` fails: the UI does not show the unprotected position clearly. Other close triggers are blocked by the unresolved active slot, but that does not protect against market loss while waiting. | Return an explicit protection state with unresolved-close data and show a prominent “position has no stop-loss” warning and symbol/quantity in the dashboard. Keep the server alert and test it. |

### State machine, index, and concurrent close attempts

`orders.py:54-61` defines explicit forward transitions; `_mark()` locks the row and rejects invalid moves (`:170-193`). Migration 054’s partial unique indexes protect one active close per position and account/symbol while status is `CREATED`, `SENDING`, `ACCEPTED`, or `UNKNOWN`. Concurrency test `test_prepare_is_atomic_under_contention` passes (one insert succeeds, seven get `ActiveCloseExists`), as does `test_loss_quote_and_1520_closes_racing_leave_one_working_order` (one working full-size close across loss-limit, quote-outage, and 15:20 triggers).

These controls work while the intent remains active. The journal and Resolve failures above demonstrate that recovery can lose or terminalize an intent prematurely, defeating both protections. Thus they do not establish duplicate-order safety under lagging books, restart, or DB outage.

### Eight “not found was trusted” fixes

Reviewed the eight `TestNotFoundIsNotProof` cases in `tests/test_order_safety.py` (starting near line 1577): entry fill not listed; leftover stop not listed; stop whose entry is still in doubt; emergency exit in doubt; disappearing orphan; flat position with unknown close; all close reason variants against UNKNOWN; and send/API error that may have reached FYERS. These cases correctly treat absence as unknown and pass in all full-suite runs. Broker position read errors return `None`; an unlisted symbol is not inferred flat. I did not find another unconditional “not found means rejected/closed” path in order recovery. The two missed variants are the missing/corrupt local journal and the manual Resolve release described above: they convert absence/lost evidence into a terminal state.

### Unconfirmed close / stop-loss

The server alert is present and the close helper intentionally does not recreate a stop while a close may still be live. The active intent prevents another close from the automated close paths. However, the dashboard warning test fails, and the unresolved position can remain without any stop until the operator resolves it. This operational risk must be made visible before merge.

## Migrations

Migration 054 adds active-close uniqueness indexes. Ran `tests/test_migration_roundtrip.py` on the temporary PostgreSQL DB with realistic seeded rows: upgrade 049→054, downgrade 054→049, and upgrade 049→054 again. **6 passed**; seeded paper-position/account/config row counts remained unchanged. The migration round trip is included in each full-suite run and passed all three times. No migration safety blocker found in this scope.

## Verification results

### Backend suite

Three randomized runs with temporary local PostgreSQL:

| Seed | Result | Duration |
|---|---:|---:|
| 1 | 3,844 passed, 7 failed, 2 skipped | 96.46s |
| 2026 | 3,844 passed, 7 failed, 2 skipped | 96.09s |
| 731947 | 3,844 passed, 7 failed, 2 skipped | 96.36s |

The seven failures are the new adversarial findings tests, each reproduced in every seed:

1. `TestJournal::test_damaged_journal_never_says_an_order_was_not_sent[missing]`
2. `TestJournal::test_damaged_journal_never_says_an_order_was_not_sent[partial]`
3. `TestJournal::test_damaged_journal_never_says_an_order_was_not_sent[invalid_utf8]`
4. `TestJournal::test_replay_does_not_overwrite_a_record_appended_during_replace`
5. `TestJournal::test_new_journal_entry_and_directory_are_durable_before_send`
6. `TestResolveButton::test_late_broker_visibility_after_resolve_cannot_allow_another_close`
7. `TestResolveButton::test_lost_journal_record_cannot_reopen_a_close_slot`

The two skips are existing environment-dependent tests (missing `.env` setup and `FERNET_KEY`).

### Frontend and smoke

- `npm run build`: passed.
- `npm run test:smoke` against local test API/fake FYERS: **63 passed, 1 failed**. The failing test is new `test_unconfirmed_close_panel_warns_no_stop_loss`; it demonstrates the missing dashboard warning. Existing smoke checks passed.

### Safety/test notes

- No live FYERS order endpoint was called; order paths in tests use fake clients.
- The disk-full test confirms no broker dispatch if `_journal()` immediately raises.
- The journal currently does not use an atomic record format/checksum; replay’s temp-file replace can discard concurrent appends. Invalid UTF-8 is not caught by `never_sent()` because only `OSError` is handled.
- `resolve_orders()` does read/replay the journal during normal reconciliation, but damaged/lost evidence is not handled safely. Reading it is not sufficient recovery coverage.

## Required fixes before merge

1. Make the close journal crash-safe and conservative for absent, partial, corrupt, and unreadable state; make replay race-free and durable.
2. Keep a close quarantined after manual “not arrived” resolution unless the original order is conclusively known rejected/cancelled; preserve late-response tracking.
3. Make the dashboard explicitly identify unresolved closes with no active stop-loss.
4. Rerun the three randomized backend suites, migration round trip, frontend build, and smoke suite after those fixes; all new adversarial tests should pass unchanged.

**NOT SAFE TO MERGE**
