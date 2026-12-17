# REVIEW_11 — final live-readiness review at `fe035b1`

Reviewed `fix/audit-findings` commit `fe035b1e48bd97b955da3060fe8ed89587b3f211`, on branch `codex/review-11`. No application code was changed. The only added code is two trapped-network/fake-broker regression tests in `tests/test_review11_regressions.py`.

## Verdict: NOT SAFE FOR LIVE

Two blockers remain. The runtime seal can be bypassed through an installed HTTP transport, and a normal concurrent send can be archived by a stale journal-rotation snapshot; one later database outage then lets a prepared duplicate close through. The requested safety checks and regression commands otherwise passed.

## Blockers

| # | Finding | Evidence and reproduction | Required fix |
|---|---|---|---|
| 1 | **A direct `httpcore` request reaches FYERS outside the order gate.** `httpcore` is installed in the test environment as an HTTP transport dependency. The runtime seal wraps `requests`, `aiohttp`, `http.client`, `urllib3`, and `httpx`, but not `httpcore` (`backend/services/orders.py:251–335`). The static guard's HTTP import list omits `httpcore`; it also does not reject raw `socket` or `subprocess` use (`tests/test_order_path_guard.py:237–264, 280–297`). | New test `test_httpcore_direct_order_request_is_refused` traps socket calls and invokes `httpcore.request("POST", "https://api-t1.fyers.in/api/v3/orders/sync", ...)`. It fails with `reached == [('api-t1.fyers.in', 443)]`. A second trapped probe saved the original `HTTPConnection.putrequest` before importing `orders`, restored it after sealing, then issued a direct POST; it reached `socket.create_connection`. `verify_sealed()` checks at startup only; the guard is not revalidated for each request. | Seal the direct `httpcore` transport path and add an adversarial test for it. Extend the source guard to reject unapproved transport imports and raw socket/process network paths, including dynamic URL construction. Also test restoring pre-seal method references after startup. |
| 2 | **Journal rotation can archive an unfinished order created after its DB snapshot.** `rotate_journal()` reads `contents` before checking `store.any_unfinished()`, then archives using that old snapshot (`backend/services/orders.py:1326–1357`). A concurrent send can commit after the unfinished query's snapshot and append its SEND before rotation gets the file lock. Rotation archives that SEND; the replacement active journal has no record. On DB failure, `symbol_in_doubt()` consults only the active journal (`:1408–1429`); a prepared close is allowed to continue through the DB-error branch (`:1480–1516`). | New test `test_rotation_does_not_archive_a_concurrent_unfinished_close` interleaves a newly prepared close after the unfinished query snapshot. The fake broker accepts it, but its book is unreadable, so its intent is UNKNOWN. Rotation archives its SEND; the active journal returns no doubt. The test injects one DB outage and submits another prepared close. It fails because the fake broker receives a second order (`len(broker.sent) == 2`). No FYERS request is made. | Serialize the fresh journal read, unfinished-order check, and archive while holding the journal lock; re-read the journal under that lock. Ensure sends cannot be archived between the DB snapshot and their durable SEND entry. Add this interleaving as a passing regression test after the fix. |

## Review details

### REVIEW_10 tests

`tests/test_review10_live.py` and `tests/test_review6.py::TestLiveTestOrder::test_the_whole_cycle` pass unchanged in the full-suite runs. The expected live-test step list includes “stop-loss tightened by one tick” after “stop-loss working.”

### Kill-switch audit and migration 059

The changed assertion in `test_kill_switch.py::test_global_stop_logged_with_all` is a legitimate correction: global events now use `account_id=None` with `scope="ALL"`, which matches the UUID column and schema. `KillSwitchManager.stop_all()` sets the in-memory switch before persisting (`backend/core/kill_switch.py:66–91`); the API audits after the stop operation. `audit_kill_switch_event()` maps global/account scope, and a failed write triggers the critical-alert path (`:171–207`). The six DB-backed tests in `test_kill_switch_audit.py` passed, covering global stop/resume, per-account stop, the scope constraint, and failed-write alert/order refusal.

Migration 059 adds a constrained `scope` column with `ACCOUNT` as the default, preserving existing rows; downgrade archives each row's scope before dropping the column, and re-upgrade restores it (`database/schemas/migrations/059_audit_scope.sql`, `database/schemas/migrations/down/059_audit_scope.sql`). The migration round-trip tests passed against a local seeded database.

### Journal behavior

The no-clock fallback correctly replays SEND/CLEAR/DOUBT in line order and treats backwards timestamps as damage (`backend/services/orders.py:1040–1100, 1205–1246`). The active file defines the journal's current scope; old-format SEND lines without a symbol conservatively count for every account/symbol. BEGIN timestamps account for the first entry's timestamp (`:1141–1164`). Archive naming uses the journal's begin date plus a time suffix and adds a numeric suffix on collisions (`:1342–1357`).

The rotation race in blocker 2 violates the intended “rotate only after every order is finished” rule under ordinary concurrent work. Separately, an unfinished order can keep the active journal from rotating for days. That is fail-closed for order visibility but can grow the journal and block same-symbol work until the order is resolved.

### Runtime seal probes and static guard

All 22 probes in `tests/test_runtime_seal_probes.py` pass unchanged, including requests session/adapter routes, urllib3, urllib, http.client, httpx, aiohttp, SDK construction/subclass/reload paths, and manual gate opening. The added `httpcore` and restored-`putrequest` probes expose the blocker above. A `websockets.connect` attempt was trapped at DNS before any HTTP exchange; its WebSocket handshake uses GET and does not create an FYERS order.

The guard rejects `ctypes` and closure/frame/GC introspection, but it does not ban raw `socket` or `subprocess` imports in backend code. This omission compounds blocker 1: the current guard does not close the lower-level route demonstrated by the trapped `httpcore` request.

## Regression results

- Full backend suite, temporary local PostgreSQL, ten randomized seeds (`1, 2, 3, 4, 5, 6, 7, 8, 9, 10`): **each run 4,200 passed, 2 skipped, 11 warnings**. The skips are the existing `.env`-file configuration test and encryption test requiring `FERNET_KEY`.
- The migration round-trip tests ran in every suite run. They seed production-like data, upgrade from 049 through 059, downgrade to 049, verify the original snapshot, and upgrade again.
- Frontend build: `npm run build` — **passed** (`tsc -b && vite build`).
- Frontend smoke: `npm run test:smoke` with the temporary DB — **72 passed**.
- New adversarial regressions: `pytest -q tests/test_review11_regressions.py` — **2 failed as expected**, reproducing both blockers above. These were added after the ten full-suite runs; the full-suite totals above describe the existing suite before these two red regression tests were added.
- No FYERS live endpoints were called. Runtime probes trapped socket/DNS attempts, and order tests used fake brokers.

## Known issues (not blockers)

- **An unfinished order can keep the active journal unrotated indefinitely.** Likelihood: low to moderate when an UNKNOWN or quarantined order remains unresolved across days. Effect: journal growth and fail-closed same-symbol blocking, not a duplicate. Mitigation: reconcile/resolve the order and monitor journal size before trading resumes.
- **A backwards or repeatedly reset clock can delay journal rotation.** Likelihood: low. The active journal remains the source of truth and archive names avoid overwriting, so this does not by itself hide an order. Mitigation: keep host time synchronized and review the active journal after clock corrections.

