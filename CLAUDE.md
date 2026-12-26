# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Algorithmic intraday trading system for Indian stock markets (NSE/BSE). FastAPI backend with React/TypeScript frontend, PostgreSQL database, and multi-broker support (FYERS primary, Zerodha failover). All market logic runs in IST (UTC+5:30).

## Commands

### Backend
```bash
# Run dev server (from repo root)
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

### Frontend
```bash
cd frontend
npm run dev       # Dev server on port 3000 (proxies /api and /ws to :8000)
npm run build     # tsc -b + Vite build
npm run lint      # ESLint
```

### Tests
```bash
pytest tests/ -v                        # All tests
pytest tests/test_risk_manager.py -v    # Single file
pytest tests/test_risk_manager.py::TestPositionSizing::test_caps_at_limit -v  # Single test
pytest -m "not broker_api"              # Skip live broker API tests
pytest --cov=backend --cov-report=html  # With coverage
```

- `asyncio_mode = auto` in `pytest.ini` — async tests need no `@pytest.mark.asyncio` (older tests still carry it; harmless). Keep pytest settings inside the `[pytest]` section — they were once below `[coverage:*]` and silently ignored.
- The suite never reads `config/.env`: `tests/conftest.py` forces `config/.env.test` (dummy values, local `*_test` DB) and aborts if settings look like production. `database`-marked tests skip unless a local test DB exists; build one with `scripts/create_test_db.sh` and point at it with `TEST_DATABASE_URL`. New DB tests need `@pytest.mark.database`.
- Markers: `unit`, `integration`, `e2e`, `slow`, `database`, `redis`, `broker_api`.
- One test run per test database at a time: a run with database tests (and the smoke server) holds an advisory lock on it and a second one stops with a message. Give parallel runs their own `TEST_DATABASE_URL`.

### E2E (Playwright)
```bash
cd frontend && npx playwright test e2e/full-system.spec.ts
```
⚠️ `frontend/playwright.config.ts` sets `baseURL` to the **production** host (`stockauto.duckdns.org`), not localhost. Override with `--config` or `PLAYWRIGHT_BASE_URL` before running against a dev server.

For local browser checks use the smoke suite instead. It builds the dashboard and runs it against the real API on a test database with FYERS mocked, fails on any console error or failed request, and writes `tests/screenshots/`:
```bash
cd frontend && TEST_DATABASE_URL=postgresql://user@127.0.0.1:5432/x_test E2E_PYTHON=../venv/bin/python npm run test:smoke
```

### Python Linting
```bash
black backend/ ; flake8 backend/ ; mypy backend/ ; isort backend/
```

## Architecture

### Request/startup flow (`backend/main.py`)
The lifespan manager performs an ordered startup, guarded by an `fcntl` lock on `/tmp/stock_automation_startup.lock` so only one uvicorn worker runs it:
1. Auto-authenticate every `Account` where `is_active` — failures are per-account and non-fatal.
2. Seed `system_config` defaults if the table is empty (`backend/utils/seed_config.py`).
3. Crash recovery — reconcile DB positions against the broker (`core/crash_recovery.py`).
4. Build the `TradingOrchestrator`, restore kill-switch state from DB, and wire callbacks.

Routes mount under `/api/v1`; `/health` and `/ws` are at root level.

### The trading pipeline
`core/trading_orchestrator.py` is an APScheduler-driven loop, but it **does not contain the scan itself**. It delegates via injected callbacks that `main.py` wires to functions in `backend/api/routes/paper_trading.py`:

| Orchestrator hook | Implementation |
|---|---|
| `set_run_live_scan` | `_execute_paper_scan` |
| `set_auto_square_off` | `_execute_auto_squareoff` |
| `set_run_stock_selection` | `_execute_stock_selection` |
| `set_run_regime_check` | `_execute_regime_check` |
| `set_run_fii_dii` | `_execute_fii_dii_scrape` |

So when tracing "what happens on a scan," start at `_execute_paper_scan` in the route module, not in `core/`.

Daily schedule (IST): 9:10 stock selection → 9:15 WS subscribe → regime check every 15 min → full scan on each candle close → continuous exit monitoring → 15:00 new-entry cutoff (hardcoded in `_execute_paper_scan`, independent of the configurable time filter) → 15:20 auto square-off → 19:00 FII/DII scrape.

Per-candidate path: pattern detection → regime filter → 6-dimension scoring → `plan_trade` (size + after-charges filter, per account) → (live only) preflight → order.

### Confidence scoring
`core/dimension_integration_engine.py` is the **sole trade-gating engine**: a 100-point score from Order Flow (30%), EMA (20%), RSI (15%), MACD (15%), S/R+VWAP (10%), FII/DII (10%). Weights are overridable from `system_config`. Gating: ≥70 HIGH, 60–69 MODERATE, <60 NO_TRADE. `core/confidence_engine.py` is a legacy shim that delegates here — do not add scoring logic to it. Individual dimension scorers live in `core/indicators/`.

### Paper vs live trading
Two parallel worlds share the same scan pipeline:
- **Paper:** `models/paper_position.py` (`PaperPosition`), simulated fills, entry window 09:30–15:00.
- **Live:** `models/position.py` (`Position`), real FYERS orders. Every live trade must clear `core/live_preflight.py` (7 short-circuiting checks: `live_trading_enabled` flag, higher confidence floor, per-trade value cap, daily realised-loss cap, kill switch, broker auth, narrower 09:30–14:45 window) before reaching `core/live_executor.py`, which places a market entry + protective SL-MKT pair and writes the `Position` row. If the SL leg fails, the executor emergency-closes the entry.

Live trading needs both `ALLOW_LIVE_TRADING=true` in the server's `.env` (the master switch, also checked in `orders.send` for every entry) and `live_trading_enabled=true` in `system_config` (admin toggle; turning it on first sends a Telegram message and is refused if that fails). `core/kill_switch.py` stops new entries for every account and never closes positions; its state is persisted to `system_config` so a halt survives restarts. Every order is appended to the order journal (`var/order_journal.txt`, append-only, archived to `var/archive/`, never deleted) before it is sent; Resolve is the user's decision only and never sends an order. Only `services/orders.py` creates or holds the FYERS SDK (`connect_sdk`); everything else gets a read-only client (`ReadOnlyFyers`: quotes, history, depth, books, positions, funds, profile), and `orders.send` / `cancel` / `modify_stop` are the only code that can reach an order endpoint (sealed at run time, checked at startup by `verify_sealed`; see `tests/ORDER_PATH_MAP.md`). An order that may still be working is replaced only once FYERS shows it cancelled, rejected or filled (`orders.cancel_and_confirm`; a cancel's "ok" proves nothing); a close FYERS rejects gets its stop back; stops only tighten (`orders.modify_stop`). An order resolved as "never arrived" can't be confirmed gone, so a stop-loss (never a close) may go beside it only after `NEVER_ARRIVED_WAIT_MINUTES` (default 5), a clean FYERS read (full position held, no working order in the symbol) and a second typed confirmation; the wait runs from the moment the order entered SENDING, on the database's clock (`sent_after`, migration 058; refused if the app's clock is more than 5 s off), and the lost order is then watched for good (`order_recovery._watch_lost`). Whether an order is in doubt (UNKNOWN, or cancel not confirmed) is decided only by `orders.in_doubt` / `IN_DOUBT_SQL`; a guard test fails if other code spells it out. If the database can't be read, `orders.symbol_in_doubt` asks the journal (`SEND`/`CLEAR`/`DOUBT` per order): a stop or close goes only if the journal positively shows nothing in doubt for that account and symbol; a missing, unreadable or damaged journal sends nothing; entries are never sent. The journal is rotated only by the 16:00 IST job (never in trading hours, only with every order final), and the fallback reads the latest rotation day's archives plus the active file. The journal is read with no clock: order is the line order, and a line dated earlier than the one above it is damage. The kill switch's audit row (`audit_log.scope` ALL/ACCOUNT, migration 059) is written with no account for a global event; a failed write alerts and never unsets the switch. The static guards are best effort; the run-time SDK seal (`tests/test_runtime_seal_probes.py`) is the protection. We send a stop-loss as SL-M (type 3, no limit), but FYERS may hold it as a stop-limit (type 4) with its limit about 1.5% below the trigger (seen in the first live test), which a gap through trigger and limit never fills. So every 20 s `services/stop_watchdog.py` (called from the loss monitor, live accounts only) reads each live position's stop from FYERS' order book (`orders.stop_row`), records its type and limit on the position (`sl_order_type`/`sl_limit_price`, migration 060; FYERS recomputes the limit when the trigger moves, so it is never cached), and treats SL-M, or a stop-limit with the same trigger and quantity and its limit on the protective side, as working (`orders.stop_protects`). If a still-unfilled stop-limit's limit is gone through, on a price fetched in that same cycle (never an old one, never during a quote outage), it alerts and closes the rest through `close_live_positions` (`STOP_SKIPPED`: cancel-and-confirm first, the broker's own quantity, at most 3 tries). The same monitor checks each working stop against what WE expect: the side opposite the position, our recorded trigger (`positions.sl_price`, give or take the exchange's tick) and, for a stop-limit, a protective limit; anything else is NOT PROTECTING (CRITICAL alert and the NO STOP-LOSS banner; a wrong-side stop, which would add to the position, is cancelled and held like an oversized one). No stop-loss is placed or changed unless the working exit-side stops plus it fit inside what FYERS shows held (`orders.send_stop`, which every placing path uses, and `orders.modify_stop`; refused with status `no_room`, an alert and a log line; a guard test in `tests/test_stop_room.py` fails if a stop-loss is sent through `send` itself). "Held" is worked out without waiting for FYERS' positions, which can trail its trade book after a fill or a partial exit: today's SNAPSHOT of what each live account carried in (`orders.ensure_snapshot`: FYERS' positions less today's trade-book net, per symbol, rows of different products added; one row per account and IST day in `carried_in_snapshots`, migration 062, and one `CARRIED <account> <date> <late> <SYMBOL=qty,...|-> <time>` line in the order journal, which is read back, first line of the day wins, when the database can't be; a database row from before the journal in use began is not trusted) plus today's net fills from the trade book (`orders.judge_held`, `orders.held_from_fyers`). The monitor takes the snapshot from 09:15 IST (or the first cycle after a restart, then as positions less fills, `late`) and retries every cycle; a live account has NO new entry until it exists (`_load_books`); a stop for an open position meanwhile is judged by the positions row as before. The positions row is a cross-check only (`orders.cross_check`, every sweep cycle): if it differs from the snapshot plus fills in 2 cycles in a row, a CRITICAL alert goes out and the SMALLER of the two is used until they agree again (a missing row is no disagreement). With the trade book unreadable: the smaller of the positions row and the last held the books gave (the row alone if there was none; no row, nothing is placed). Neither: nothing is placed. An unreadable order book refuses. Each placement or change runs under the symbol's stop lock (`orders.stop_lock`: a Postgres advisory lock, with this process's own lock when the database can't be reached; re-entrant; taken after `_position_lock`, never before), kept until FYERS' order book shows the new stop, so two callers can't both pass the room check. The entry's stop first waits up to about 3 s for the fill to show (`wait_until_held`); if it is refused because the entry is only partly filled (still working at FYERS), the unfilled remainder is cancelled through `cancel_and_confirm` and ONE stop is placed for exactly what FYERS shows filled (the full quantity if the rest filled during the cancel; nothing filled: no stop, no position; cancel not shown ended: symbol held, CRITICAL alert, no stop); if it is refused otherwise and no stop is working, the entry is emergency-exited as after a rejection; if one is working, nothing is closed (it could sell twice). A working stop SMALLER than the position, seen in two cycles, leaves the rest on the no-stop-loss banner with a CRITICAL alert. Too much stop is judged per symbol over ALL working stops (`_sweep_stops`): ours that don't fit are cancelled at once through `orders.cancel_and_confirm` (a cancel can't open a position, so it is never held back, kill switch included; the position's own stop is kept first; the user's stops count but are never cancelled, and alert only if they alone exceed the position) and the symbol is held in the `symbol_holds` table (migration 061). A position's own stop that is too large is cancelled at once when today's fills in the trade book make it so; where only the snapshot or the positions say so (no fill in the symbol today, or the trade book can't be read), it takes two cycles. A position whose oversized stop FYERS shows CANCELLED (nothing filled) and which is still held gets ONE new stop at the same trigger for the part that no other working stop covers (held less the user's stops, which are never touched). If what is held can't be told (the trade book is down and the positions row is missing or unreadable), and more than one stop of OURS is working on a side, all of ours but the attached one are cancelled and a CRITICAL alert is sent (unprotected and visible beats possibly reversed; with none attached, the ONE stop whose quantity equals what our records show still open, `quantity` less `partial_exit_qty`, is kept if exactly one matches, else all of ours; this holds the symbol, which blocks closes in it until FYERS shows its stops cover what is held). The hold is written to the database and to the order journal (`HOLD <account> <symbol> <state>`; a release is two lines, `RELEASE_PENDING` before the database row is deleted and `RELEASE_CONFIRMED` after: a HOLD with only a PENDING after it is STILL HELD at every gate, even with the database up and its row gone (`known_hold`, `symbol_in_doubt`); only the sweep/startup writing the CONFIRMED, once the row is gone, ends it; a failed database step keeps the hold and alerts, and startup/the sweep writes the CONFIRMED when the row is gone; all checksummed and fsynced like a SEND) before the cancel; the gates read it from the database on every check (`symbol_in_doubt`, `is_blocked`, `_close_live_position`), so it is in force after a restart before any order path runs, and if the database can't be read the fallback treats a journalled HOLD with no later RELEASE_CONFIRMED as blocking (closes and stops included); journal rotation carries every unreleased hold (and every database hold, and every PENDING without its CONFIRMED) into the new file. Entries and closes are never sent in a held symbol. States: `NO_STOP` (cancel confirmed: the NO STOP-LOSS banner and a CRITICAL alert; a stop-loss no larger than the held quantity may be placed, and the admin "Place stop-loss" is sized from FYERS' quantity, not our records), `REVERSED` (the stop FILLED during the cancel: CRITICAL "CHECK FYERS NOW", nothing at all is sent), `OVERSIZED` (cancel not confirmed: in doubt as any unconfirmed cancel; at most 3 cancel tries). A hold never lapses by date. Every cycle, for every live account with a hold, it is released only on FYERS' word: today's NO_STOP/OVERSIZED hold when its working stops cover exactly what is held; a hold from an earlier day, or a REVERSED one, only when FYERS shows no position and no working order in the symbol (positions and order book both read); anything unreadable keeps it, a kept hold from an earlier day is alerted CRITICAL, and all holds are listed on the dashboard banner (`/orders/unprotected` `holds`, journal-only ones included; `sweep_holds` brings a journal-only hold into the database). An admin can lift a hold from that banner (`GET`/`POST /orders/holds/release`, typed `RELEASE HOLD <SYMBOL>`): FYERS' positions, order book and holdings are shown, it is refused unless FYERS positively shows no position and no working order in the symbol, and it never sends an order; it writes the journal `RELEASE_PENDING` first, then deletes the database row, then `RELEASE_CONFIRMED`, then an `order_decisions` audit row (the automatic release takes the same steps). A wrong trigger or limit must be seen in two cycles in a row before it alerts; a wrong side is acted on at once, even if FYERS' positions answer has no row for the symbol. The monitor also starts from FYERS' order book, not only from our positions (`_sweep_stops`): one of ours (tagged `SA…`, or an id our records know) on a symbol where FYERS' positions are readable and show no position AND the trade book is readable and shows no unexited fill, or that would ADD to the position, is a stray and is cancelled AT ONCE, the symbol held and a CRITICAL alert sent (anything less than both books: alert only); a position carried in keeps its stop, as the snapshot includes it; one the user placed by hand is never cancelled (alert only); an unreadable order book does nothing and alerts. Nothing is ever resized in place. A positions read right after a fill can lag FYERS' order book, so the live test order's flat check asks again (`live_test_order._check_flat`) and counts only positive evidence as flat: the symbol's row at net 0, or no row plus a trade book showing this order's buy and sell filled equally; a row still showing shares, or a missing row with no proof, fails with the raw data. A stop-loss the user placed by hand in FYERS is detected (`manual_stops`), clears the banner and is never modified or cancelled by the app. `core/capital_deployment.py` ramps capital 20%→40%→70%→100% across phases, each requiring profitability plus manual dashboard approval.

### Money and risk limits
`trading_settings` (one PAPER and one LIVE row per account, edited on the Trading Settings page) is the only source of capital, sizing, loss-limit, reward and confidence limits. Don't add constants or `system_config` rows for these. `core/trade_gate.py:plan_trade` sizes and accepts/rejects every entry on its after-charges outcome; `services/loss_limit.py` (every 20 s) squares off and stops an account for the day. Missing or invalid settings mean no new trades, with an alert, while open positions stay managed. `pnl` is gross; `charges`/`net_pnl` are filled automatically when a position closes — reports use net. Anything that closes positions must hold `_position_lock`.

### Configuration hierarchy
Two levels, resolved by `services/config_resolver.py`:
- `system_config` table — shared analysis/pattern/indicator params (150+ rows, seeded from `database/seeds/`).
- `account_config` table — per-account overrides, limited to the explicit `PER_ACCOUNT_PARAMETERS` allowlist in `config_resolver.py` (capital, risk %, loss limits, SL multipliers, square-off times). Adding a per-account knob means adding it to that list.

Process-level config (DB creds, Fernet key, broker keys) lives in `config/.env` (template: `config/.env.template`), read via `backend/core/config.py`.

### Multi-account & brokers
`services/account_auth_manager.py` manages up to 5 independent FYERS accounts — each authenticates on its own, one failure never blocks the others; it caches a `FyersAuthManager` per account ID. `services/broker_manager.py` is the FYERS→Zerodha failover wrapper over the `BrokerAPI` interface in `services/broker_api.py`. FYERS supports TOTP auto-login (`fyers_auto_login.py`) or OAuth2. Credentials are Fernet-encrypted at rest (`utils/encryption.py`). Account ID threads through nearly every API operation.

### Database
PostgreSQL 15+ with asyncpg via SQLAlchemy 2.0 async ORM. `backend/database.py` exposes `get_async_session()` (lazy engine, pool_size 10).

**Migrations are hand-applied raw SQL, not Alembic.** Although `alembic` is in `requirements.txt`, there is no `alembic.ini` or migration env. The real flow:
- `database/schemas/*.sql` — initial table definitions.
- `database/schemas/migrations/NNN_*.sql` — numbered incremental changes, applied in order with `psql -U trading_user -d stock_automation -f <file>`. All are idempotent (`IF NOT EXISTS`). See that directory's `README.md`.
- `database/seeds/*.sql` — config defaults, one file per feature.

A schema change therefore means: new numbered migration file + matching SQLAlchemy model + (if it adds config) a seed file and an entry in `utils/seed_config.py`.

### Frontend (`frontend/`)
React 19 + TypeScript + Vite + Tailwind v4 + shadcn/Base UI. `@/` aliases `frontend/src/`. JWT in localStorage via `AuthContext`, routes wrapped in `ProtectedRoute`. Axios talks to relative `/api` paths; the Vite dev server proxies `/api` and `/ws` to `:8000`. Pages in `src/pages/` map roughly 1:1 to backend route modules.

## Conventions

- **Async everywhere.** Route handlers, DB sessions, broker calls. New endpoints are `async def`.
- **IST is explicit.** Modules define their own `IST = timezone(timedelta(hours=5, minutes=30))`; market constants (`MARKET_OPEN` 9:15, `MARKET_CLOSE` 15:30, `NEW_TRADE_CUTOFF` 15:00, `AUTO_SQUAREOFF_TIME` 15:20) live in `trading_orchestrator.py`. Never compare naive datetimes against market times.
- **Non-fatal degradation at startup.** Startup sub-steps catch and log rather than aborting boot — keep that pattern; a broken scraper must not prevent the API from serving.
- **Core engines are pure-ish.** Files in `core/` take config/data in and return frozen dataclasses; DB and broker I/O lives in `services/` and route modules. Follow this when adding engines — it's what makes them unit-testable without a DB.
- **Rate limiting:** 100 req/min per IP (`api/middleware/rate_limit.py`). CORS restricted to `localhost:3000`.

## Engineering rules (root fixes only)

- For every bug or review finding, first identify the design choice that made it possible, and change that, not the symptom. State the root cause in the commit message.
- Prefer removing a feature or code path over adding guards around it.
- FYERS is the source of truth for orders, positions and stops. The app verifies and alerts; it does not maintain its own competing version of broker state.
- Each safety rule lives in exactly one function that all paths must go through, backed by a DB constraint where possible.
- No timing workarounds (wait N cycles, retry until consistent) as fixes.
- Verify real broker behaviour with a live test before designing around an assumption.
- Reviews must also answer: is there a simpler design that makes this class of bug impossible?

## Deployment

Pushing to `main` triggers a GitHub Action that SSHes to production and runs `/opt/stock_automation/deployment/auto-deploy.sh`. **There is no staging gate** — verify locally first, and only push when the change is intended to go live. Production runs systemd + Nginx + Certbot.
