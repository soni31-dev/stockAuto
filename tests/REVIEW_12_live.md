# REVIEW 12 — final live-trading review

Reviewed commit `ad86daa` (`ad86daaf9510734043b0792fa0fd1bf0fa330488`) on `codex/review-12`. Scope was the REVIEW_11 fixes and regression checks. No application code was changed and no live FYERS order endpoint was called.

## Findings

### Journal rotation and database-down fallback

The new 16:00 IST job is the only rotation path. It first snapshots the active file, confirms through the database that no intents remain active, and then takes the same file lock as journal writers. It hard-links the old file into the archive, fsyncs the archive directory, writes and fsyncs a complete replacement journal to a temporary file, atomically replaces the active path, and fsyncs the parent directory (`backend/services/orders.py:1444–1491`). The scheduler uses `Asia/Kolkata`, serializes this job, coalesces missed runs, and gives it a one-hour grace period (`backend/core/trading_orchestrator.py:254–263`).

The rotation race is safe under the reviewed implementation. A SEND written during the database check becomes a byte-for-byte suffix copied into the replacement journal while the lock is held. A writer arriving during the swap waits and appends to the replacement. A crash after the hard link but before replacement leaves the original active inode in place; `_day_archives()` excludes that same inode so the fallback reads it once. A crash after replacement leaves the archived original and a complete active file. The active file is never replaced by a partial copy: the temporary file is fsynced before `os.replace`. Repeated SEND/CLEAR entries from a copied suffix collapse by tag when the journal is replayed, rather than creating another order. Rotation failure or an unavailable database leaves the active journal untouched.

The active journal can span dates if the service is down or rotation cannot safely run. The database unfinished-order check covers intents from all dates; after rotation, the fallback reads the active journal and archives from the most recent rotation date, using archive sequence and file line order rather than wall-clock “today.” A stale or damaged archive is not accepted when the parser detects damage at the end or at/before the queried symbol’s latest relevant event. An untrusted state therefore refuses the database-down fallback instead of asserting that the symbol is clear.

The added rotation tests cover a SEND during the DB check, a SEND contending with the swap, interruption after archive link and before replace, archived SEND followed by CLEAR, damaged/unreadable/no-BEGIN archives, and refusal to rotate while the DB is unavailable (`tests/test_journal_rotation.py`). The full migration round-trip test passed in each seeded run.

### HTTP runtime seal and static guard

The runtime seal now wraps `httpcore` request entry points for synchronous and asynchronous pools/connections (including HTTP/2 when present); proxy pools inherit the wrapped pool methods. Startup calls `verify_sealed()`, which seals and verifies requests, `http.client`, `httpcore`, and the FYERS SDK (`backend/main.py:30–31`, `backend/services/orders.py:305–357`, `:488–503`). The static guard prevents application imports of `http.client`, `urllib3`, `httpcore`, `socket`, and `subprocess`, and rejects access to or mutation of sealed library internals (`tests/test_order_path_guard.py:347–425`).

The runtime probes cover direct httpcore request, pool, connection, proxy and async paths, plus the startup check. They passed unchanged. Ordinary backend HTTP use remains available: current code uses `requests` and `aiohttp` for application/API work, market-data/auth requests, and alerts; GET/HEAD/OPTIONS FYERS requests are not treated as order calls. I found no legitimate health, scheduler, Telegram, or FYERS data path that the seal blocks. The review follows the current threat model: deliberate removal of the seal, restoring saved pre-seal functions, raw sockets, ctypes, subprocess, and frame/closure/GC inspection are accepted limits; the static guard forbids the applicable low-level routes in app code.

## Known issues

| Area | Issue | Likelihood and impact | Mitigation |
|---|---|---|---|
| Journal fallback | `journal_in_doubt()` tolerates an interior damaged line when it occurs after the latest recorded event for the requested symbol. `_day_archives()` also reads only archives from the newest rotation date, so damage in an older archived file is not inspected on a later day. I reproduced the interior-damage case: a valid SEND/CLEAR for the queried symbol followed by a corrupt line and a valid event for another symbol returned `None`. | Low likelihood; requires journal corruption plus a database outage for this fallback behavior to matter. Under the stated rule this is a Known Issue, not a blocker. | For a stricter fail-closed policy, reject any damaged line in every archive retained for fallback, and keep a durable compacted summary for older archives before pruning them. Until then, retain archives and alert/reconcile manually if journal damage is reported. |

## Regression evidence

All commands ran against the temporary local PostgreSQL database `stock_automation_review11_test` on port 55433. No production database or server was accessed.

- Focused regressions, journal rotation, HTTP runtime probes, and source guard:
  `TEST_DATABASE_URL=postgresql://amit@127.0.0.1:55433/stock_automation_review11_test /private/tmp/stockauto-review10-venv/bin/python -m pytest -q tests/test_review11_regressions.py tests/test_journal_rotation.py tests/test_runtime_seal_probes.py tests/test_order_path_guard.py`
  Result: **70 passed, 1 warning**. `test_review11_regressions.py` passed unchanged.
- Full backend suite, ten randomized runs with seeds 1 through 10:
  `TEST_DATABASE_URL=postgresql://amit@127.0.0.1:55433/stock_automation_review11_test /private/tmp/stockauto-review10-venv/bin/python -m pytest -q --tb=no --randomly-seed=<1..10>`
  Each run: **4,237 passed, 2 skipped, 11 warnings**. The skips are the optional local `.env` and `FERNET_KEY` tests. `tests/test_migration_roundtrip.py` passed each time.
- Frontend production build: `npm run build` — passed (`tsc -b && vite build`).
- Frontend smoke suite: `TEST_DATABASE_URL=postgresql://amit@127.0.0.1:55433/stock_automation_review11_test E2E_PYTHON=/private/tmp/stockauto-review10-venv/bin/python npm run test:smoke` — **72 passed**.

## Verdict

**SAFE FOR LIVE** under the stated threat model and severity rule. I found no blocker that can occur during normal trading or from one failure. The journal-corruption/database-outage case above is recorded as a Known Issue and does not change the verdict.
