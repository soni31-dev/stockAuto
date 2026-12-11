# Stock Automation Full System Audit

Audit date: 2026-12-11. Scope is the checked-out repository at audit time. No FYERS order endpoint was called, no production host was contacted intentionally, and no application source was edited. The repo contains a `config/.env`; its contents were not read or copied. A broad initial pytest run auto-loaded that file through the existing `tests/conftest.py`; attempted DB connections were denied by the sandbox before connecting. Later test runs pinned DB variables to localhost and excluded the direct DB integration module.

## 1. Executive summary

The codebase has substantial unit coverage and all 127 importable backend modules import successfully, but end-to-end trading safety is not established. The pinned requirements install cleanly in a temporary Python 3.14.3 virtualenv. The existing suite has 3,038 passing tests, 20 failures and 2 skips when run broadly; the failures include stale auth expectations and the settings test is sensitive to test environment variables. Direct database tests cannot run without a local test PostgreSQL service, and the app was not booted because no isolated database was available. Three new regression contracts fail: the scan evaluates the still-forming candle, uses a 50 point floor rather than the stated 70, and can close an account's live position through another account's FYERS client. Keep PAPER mode only; do not enable live trading. The authenticated live toggle is not role restricted. A production-readiness claim is not supportable from this audit.

## 2. System Map

### Runtime modules and file roles

Backend Python modules (127 non-`__init__` files; all imported once without failure):

- `backend/main.py`, `backend/database.py`: FastAPI lifespan/router assembly and async SQLAlchemy engine/session factory.
- `backend/api/auth.py`, `backend/api/dependencies.py`, `backend/api/middleware/rate_limit.py`: JWT verification, request dependencies, rate limiting.
- `backend/api/routes/{account_auth,account_config,accounts,audit,auth,backtest,config,deployment,events,orb_ranges,paper_trading,positions,system,trades,watchlist}.py`: account/auth/config/audit/backtest/event/ORB/paper trading/positions/system/trade/watchlist endpoints.
- `backend/core/{adaptive_blocklist,backtest_engine,backtest_metrics,breakeven_manager,capital_deployment,confidence_engine,config,crash_recovery,daily_drawdown,dimension_integration_engine,event_gate,error_handler,exit_manager,fii_dii_adjustment,fii_dii_bias,kill_switch,large_order_detector,live_executor,live_preflight,market_calendar,market_regime,mtf_confirmation,obi_engine,obi_gradient_scorer,obi_service,one_r_profit,orb_breakout_detector,orb_detector,orb_risk_calculator,pattern_detector,pattern_filter,performance_tracker,regime_pattern_score,risk_manager,sector_flow,sector_limits,security,smart_time_stop,stock_selector,symbol_cooldown,time_filter,timeframe_scanner,trade_quality_config,trading_orchestrator,volume_delta_engine,volume_profile}.py`: strategy, scoring, market filters, risk, recovery, order coordination, calendars and backtesting; `core/execution/{exit_window,timeframe_coordinator}.py`: exit windows and timeframe coordination; `core/indicators/{adx_engine,atr_engine,ema_engine,ema_gradient,macd_engine,macd_histogram_scorer,rsi_engine,rsi_gradient_scorer,sr_vwap_combined_scorer,volume_profile_scorer,vwap_engine,vwap_pullback_scorer}.py`: technical indicators and indicator scoring.
- `backend/models/{account,account_config,audit_log,audit_trail,backtest_candle,backtest_job,backtest_trade,base,deployment_phase,event_calendar,fii_dii_bias,fii_dii_data,market_regime,paper_position,position,stock_selection,system_config,watchlist}.py`: ORM models and model-specific persistence helpers.
- `backend/schemas/{account,account_config,backtest,event_calendar}.py`: Pydantic request/response schemas.
- `backend/services/{account_auth_manager,audit_logger,broker_api,broker_manager,candle_reconstructor,config_resolver,depth_websocket_manager,event_adjustment_service,fii_dii_scraper,fyers_auto_login,fyers_client,historical_data_loader,notification,orb_range_service,order_websocket_manager,order_ws_orchestrator,paper_trading,stock_universe,websocket_manager,zerodha_client}.py`: broker/auth/data/alert/websocket/paper services.
- `backend/utils/{alert_dispatcher,audit,encryption,logging,seed_config}.py`: alert fanout, audit utilities, credential encryption, logging, seeded system defaults.
- `backend/__init__.py`, `backend/api/__init__.py`, `backend/api/middleware/__init__.py`, `backend/api/routes/__init__.py`, `backend/core/__init__.py`, `backend/core/execution/__init__.py`, `backend/core/indicators/__init__.py`, `backend/models/__init__.py`, `backend/schemas/__init__.py`, `backend/services/__init__.py`, `backend/utils/__init__.py`: package initialization.
- `database/schemas/*.sql` and `database/schemas/migrations/*.sql`: base schemas and ordered migrations; `database/seeds/*.sql`: DB defaults; `database/migrations/add_totp_fields.sql`: TOTP migration.
- Root Python/test config: `requirements.txt`, `requirements-dev.txt`, `pytest.ini`, `tests/conftest.py`; setup scripts under `scripts/`; deployment scripts and unit files under `deployment/` and `config/systemd/`; `frontend/` contains the React/Vite dashboard, hooks, pages, components and Playwright E2E test; `docs/` and `_bmad-output/` are specs, plans, implementation records and sprint status; `README.md`, `CLAUDE.md`, `frontend/README.md` document the project.

The 127-module import audit is exhaustive for importable `backend/**/*.py` modules; a textual/doc and frontend review was not performed for every generated BMAD artifact or every frontend file. The requested literal whole-repository line-by-line review is therefore incomplete and is not represented as complete.

### Pipeline and scheduled flow

`APScheduler` in `backend/core/trading_orchestrator.py:TradingOrchestrator.start_scheduler` uses `Asia/Kolkata`. Jobs call orchestrator methods, whose callbacks are wired in `backend/main.py` lifespan:

1. `daily_auth` → `TradingOrchestrator.run_daily_auth` → lifespan `_daily_reauth` → `AccountAuthManager.authenticate_account` → broker-specific FYERS auth/token refresh. Errors are logged; this callback only logs an aggregate and does not dispatch an alert.
2. `stock_selection` → `run_stock_selection` → `backend/api/routes/paper_trading.py:_execute_stock_selection` → selector/universe and daily watchlist persistence.
3. `regime_check` → `run_regime_check` (guarded by market clock) → `_execute_regime_check` → market regime calculation/storage.
4. `live_scan` → `run_live_scan` → `_execute_paper_scan`: gets authenticated FYERS client; checks trading date and cutoff; loads universe/config; updates open paper positions; fetches `5`, `15`, `60` candles via `_fetch_candles`; detects candle patterns; applies filters, dimensions, MTF, risk/limits; records `PaperPosition` or calls `execute_live_trade` when live preflight is enabled.
5. Paper position monitoring (SL/target/partial/trailing/time rules) runs in `_execute_paper_scan` every five minutes; `TradingOrchestrator._monitor_exits` separately polls but its per-position body is a `pass`.
6. `auto_squareoff` → `run_auto_squareoff` callback → `_execute_auto_squareoff`, which closes paper rows and live rows at about 15:20. Paper close uses a quote when available, else `current_price` or `entry_price`; live close dispatches an order.
7. `_execute_paper_scan` writes scan status/results and paper positions; paper summary is computed on dashboard/API request by `paper_trading_summary` and `paper_trading_by_day`, not by a separately scheduled summary job.
8. `fii_dii_scrape` → `run_fii_dii_scrape` → `_execute_fii_dii_scrape` → `FIIDIIDataScraper`, persistence, bias update and alerts.
9. Alerts use `backend/services/notification.py` and `backend/utils/alert_dispatcher.py`; dashboard endpoints are the FastAPI routers, with websocket endpoints in `main.py` and `positions.py`.

| Job ID | Trigger (IST) | Called function | Notes |
|---|---|---|---|
| `daily_auth` | daily 09:00 | `run_daily_auth` | no weekday restriction |
| `stock_selection` | daily 09:10 | `run_stock_selection` | no scheduler-level holiday/weekday restriction |
| `regime_check` | every 15 min, hours 09–15 | `run_regime_check` | callback is guarded by market time, not explicit calendar in orchestrator |
| `auto_squareoff` | daily 15:20 | `auto_square_off` | no scheduler-level holiday/weekday restriction |
| `live_scan` | every 5 min, hours 09–15 | `run_live_scan` | callback has market/date guards; configured APScheduler defaults mean max_instances=1/coalesce=True/misfire_grace_time=1, not explicitly specified |
| `fii_dii_scrape` | daily 19:00 | `run_fii_dii_scrape` | no weekday restriction |

### Tables

Columns are defined in the named model or SQL schema; this map lists the table and the primary write/read paths. SQL migrations add fields over time; use the current migration chain for exact deployed shape.

| Table | Columns source / main fields | Writers | Readers |
|---|---|---|---|
| `accounts` | `models/account.py`: identity, broker, encrypted credentials, capital, active/status/timestamps | accounts/auth APIs, auth manager | auth manager, account APIs, startup |
| `account_config` | `models/account_config.py`: account, parameter key/value/type | account config API | config resolver, trading services |
| `credentials` | `schemas/credentials.sql`: encrypted broker key/secret | legacy credential setup | legacy broker/auth paths |
| `system_config` | `models/system_config.py`, `schemas/system_config.sql`: parameter name/value/type/category/default/description | seed utility, config APIs, kill-switch, live toggle | nearly all engines and route config loaders |
| `positions` | `models/position.py`, `schemas/positions.sql`: account/symbol/direction/qty/prices/SL/order IDs/status/P&L/timestamps | live executor/closer/crash recovery | positions/trades APIs, recovery, scan/squareoff |
| `paper_positions` | migration 037/model: account/symbol/timeframe/direction/qty/prices/SL/target/status/P&L/exit/pattern/confidence | `_execute_paper_scan`, paper manager, auto-squareoff | paper trading APIs, risk/drawdown/cooldown |
| `daily_watchlist` | schema + model: symbol/date/rank/selection metrics | stock selector/job | scan, watchlist API |
| `stock_selection_log` | schema + model: selection run/result/metrics | stock selector | logs/audit views |
| `orb_ranges` | schema + ORB service: symbol/date/high/low/range/state/account | ORB detector/service | ORB API and breakout logic |
| `event_calendar` | schema + model: event/date/time/type/risk/confidence/size/trading flags | events API/seeds | event gate/adjuster/dashboard |
| `fii_dii_data` | schema + model: date and FII/DII buy/sell/net/fetched time | scraper | bias engine/dashboard |
| `fii_dii_bias_log` | schema + model: date/bias/score/streak/source | bias calculation | confidence adjustment/dashboard |
| `fii_sector_flow` | migration 041: sector/date/net flow | sector-flow ingestion | sector flow scorer |
| `market_regime_log` | schema + model: timestamp/index/regime/metrics | regime classifier | scanner/dashboard/filter |
| `audit_log` | migration 048/model: event/actor/account/symbol/details/timestamp | audit utility/routes/trading | audit API |
| `audit_trail` | migration 036/model: immutable audit events | audit logger | audit API |
| `backtest_jobs` | migration 009/model: job config/status/progress/results | backtest API/engine | backtest API/dashboard |
| `backtest_candles` | migration 034/model: job/symbol/timeframe/OHLCV/time | historical loader | backtest engine |
| `backtest_trades` | migration 035/model: job/trade setup/fills/P&L | backtest engine | metrics/API/dashboard |
| `deployment_phases` | migration 038/model: account/phase/capital/approval/status | deployment API | deployment API/dashboard/live preflight |

### API and dashboard endpoints

FastAPI prefixes are `/api/v1` except `/health`, `/auth/fyers/callback`, and websockets. Route inventory (`backend/api/routes/*.py`): auth `POST /auth/token`; system `GET /system/status`, `POST /system/kill-switch`, `GET /system/alerts`, trading router under `/trading`; positions `GET /positions`, `GET /positions/{id}/confidence`, websocket positions router; trades `GET /trades`, `/trades/export`, `/trades/{id}`; config `GET/PUT /config`, `POST /config/reset`; accounts CRUD plus reconnect/funds/kill/resume; account auth connect/callback/disconnect/status/connect-all; account config GET/PATCH; audit GET/export; backtest run/list/get/delete/start/results; events CRUD/upcoming; ORB ranges GET; paper trading positions/by-day/summary/success-criteria/closed/scan-status, `POST /toggle-live`, `/toggle-universe`, `/run-scan`; watchlist, FII/DII, regime, notification config and trading schedule GET; deployment status/advance/revert. `main.py` also exposes `/health`, FYERS callback and `/ws`.

The dashboard source comprises `frontend/src/App.tsx`, `pages/*.tsx`, `components/**`, `hooks/**`, `contexts/AuthContext.tsx`, `lib/{api,constants,dimensions,types,utils}.ts`; `frontend/e2e/full-system.spec.ts` is browser E2E coverage.

### Environment/config defaults

`backend/core/config.py:Settings` reads `config/.env` and environment variables. Defaults: `FYERS_APP_ID=""`, `FYERS_SECRET_KEY=""`, `FYERS_REDIRECT_URL=http://localhost:8000/api/auth/fyers/callback`; Zerodha API key/secret empty and redirect `http://localhost:8000/api/auth/zerodha/callback`; DB host `localhost`, port `5432`, name `stock_automation`, user `trading_user`, password empty; Fernet key empty; environment `development`; Telegram token/chat ID empty; Discord webhook `None`; JWT secret empty (randomly generated in non-production), algorithm `HS256`, expiry 24h; admin username `admin`, password hash empty; max workers 6; ops limit 8. Production validation requires DB password, Fernet key, JWT secret and admin password hash.

Further trading defaults are seeded by `backend/utils/seed_config.py` and SQL seed files; notable defaults: square-off `15:20`, watchlist/scan configs in SQL, capital and trade-quality controls are DB-backed. `config/.env.template` describes deployment variables. `pytest.ini` configures strict markers, verbose output and asyncio auto; note coverage config incorrectly sets `source = src` while application package is `backend`.

### Implemented patterns

19 unique names are implemented: Hammer, Shooting Star, Doji, Marubozu, Hanging Man; Bullish Engulfing, Bearish Engulfing, Piercing Pattern, Dark Cloud Cover; Morning Star, Evening Star, Three White Soldiers, Three Black Crows; Double Top, Double Bottom, Head & Shoulders, Triangle Breakout; Fake Breakout; Inside Bar Breakout. There are no duplicate names in this detector. The “38+” description is not supported by the `PatternDetector`: it provides 19 named pattern families. Existing tests are split among `test_pattern_detector.py`, `test_dual_pattern_detector.py`, `test_triple_pattern_detector.py`, `test_chart_pattern_detector.py`, `test_fake_breakout_detector.py`, and `test_pattern_trade_setup.py`; those were not expanded into a newly generated positive/negative case for every name in this audit.

## 3. Baseline results

- Clean temp venv: PASS. `requirements-dev.txt` (which includes `requirements.txt`) installed all pinned dependencies on Python 3.14.3.
- Existing full suite: 3,038 passed, 20 failed, 2 skipped, 5 errors (the 5 errors were direct DB tests; network permission denied). The initial invocation discovered repo `config/.env` via `tests/conftest.py`, then `tests/test_database.py` connected using its host. The sandbox blocked outbound connection before success. Never repeat against that implicit configuration.
- Isolated rerun: `tests/test_database.py` excluded, environment pinned to `127.0.0.1`/`stock_automation_audit`; 3,037 passed, 20 failed, 2 skipped. The DB-dependent shared-config API test remains among failures; no local PostgreSQL was present. One test also failed because its expected Settings default conflicts with the explicitly overridden DB host.
- Import audit: PASS, 127 backend modules imported, 0 failures. `backend.main` was import-tested; app lifespan was not started because no test PostgreSQL exists.
- Lint: `flake8 backend tests --count --statistics` reports 3,665 issues. Dominated by 3,474 E501 lines >79 chars; also 102 F401, 16 F841, 5 F821 and smaller classes. Serious category: undefined names F821 (inspect individually before fixing); the count includes app and existing tests.
- Type check: `mypy backend --ignore-missing-imports --no-error-summary` fails with many errors (144 diagnostic lines in captured output). Serious examples include undefined `OrderResponse` in `risk_manager.py`, unsafe nullable websocket client dereferences, incompatible risk-manager call parameters in `trading_orchestrator.py`, and `None` dereference risks. Dynamic `**dict[str, object]` constructor diagnostics are also widespread.
- Coverage run: explicit `--cov=backend --cov-report=term-missing`, DB integration file excluded, unsafe shared-config/settings-default tests deselected. Result: 3,037 passed, 21 failed (18 existing failures plus the 3 intentional regression tests), 2 skipped, 2 deselected; overall backend statement coverage 78% (12,697 statements, 2,730 missed). `pytest.ini` source points at `src`, so explicit `--cov=backend` was necessary.
- App boot + scheduler registration: not completed; no isolated PostgreSQL was available, and lifespan attempts startup auth and recovery. Scheduler source has six registered jobs; I did not invoke a real lifespan.

## 4. Bug table

| # | Severity | Area | File:line | What's wrong | Reproduce (test) | Suggested fix |
|---|---|---|---|---|---|---|
| 1 | CRITICAL | Account isolation / live square-off | `backend/api/routes/paper_trading.py:2110-2112` | If no FYERS client matches an open live position's account, code falls back to the first available account client, then submits that account's close order for the other account's position. The same fallback exists for live position monitoring around lines 1134-1137 and kill-switch exit in `backend/main.py:190`. | `test_live_position_closure_never_falls_back_to_another_account_client` (currently fails) | Never fall back across accounts. Log, alert, leave row flagged unresolved and require matching authenticated client; test mismatched account IDs.
| 2 | HIGH | Closed candle / lookahead | `backend/api/routes/paper_trading.py:1398-1405` | The offset loop starts at `len(tf_candles)-1`, so it detects patterns on FYERS' still-forming candle. The later volume check uses `[-2]`, but the pattern itself can be formed by `[-1]`. This can generate repainting signals. | `test_scan_only_evaluates_completed_candles` (currently fails) | Treat `[-2]` as the newest signal candle and shift all dependent dual/triple indices consistently; test at candle boundary.
| 3 | HIGH | Confidence gate | `backend/api/routes/paper_trading.py:1286`, `1612` | Paper scan's confidence floor is hardcoded to 50; app proceeds at 50 despite the stated minimum 70. | `test_paper_scan_uses_the_configured_70_point_trade_floor` (currently fails) | Use the configured threshold consistently and test 69/70/71. If production goal differs, revise the contract and UI explicitly.
| 4 | HIGH | Live order authorization | `backend/api/routes/paper_trading.py:385-403` | Any authenticated user can toggle `live_trading_enabled`; there is no admin/role gate. This endpoint enables real orders on subsequent scans. | Existing endpoint auth tests verify logged-out access only; add an authenticated non-admin denial test | Require an admin/explicit operator permission and stronger confirmation for live enablement; audit actor and test role boundaries.
| 5 | HIGH | DB test isolation | `tests/conftest.py:14-26`, `tests/test_database.py:15-20` | Autouse fixture loads `config/.env`; the direct DB tests use DB_HOST/DB_NAME from process environment, not a dedicated test URL or transaction rollback. A normal suite run can target a non-test DB. | Existing `test_database_connection` and autouse fixture; sandbox blocked this attempt | Require an explicit `TEST_DATABASE_URL` with a database-name guard; skip DB tests absent it; isolate/rollback and never source production config in tests.
| 6 | MEDIUM | Datetime | `backend/core/capital_deployment.py:90,147,184` | Uses `date.today()` despite separately using IST-aware timestamps; a UTC server shortly after midnight can put phase dates on the prior IST day. | Add timezone-boundary test | Derive dates from `datetime.now(ZoneInfo('Asia/Kolkata')).date()`.
| 7 | MEDIUM | Market calendar / scheduler | `backend/core/trading_orchestrator.py:162-194` | Jobs are scheduled every calendar day. The scan itself checks trading days but selection/auth/squareoff/FII scheduler triggers do not have weekday/calendar constraints; holiday work and unexpected callbacks remain possible. | Add holiday/weekend scheduler callback tests | Use a shared exchange calendar gate for market-specific jobs and state recovery.
| 8 | MEDIUM | Price tick rounding | `backend/core/pattern_detector.py` and `backend/api/routes/paper_trading.py` order construction | Pattern entry/SL calculations and paper/live order pricing are not uniformly quantized to ₹0.05 at the strategy boundary. Live requests pass float stop prices into `_build_sl_order`. | Add directional tick rounding tests across long and short | Quantize prices with `Decimal` to the instrument tick before validation/order submission.
| 9 | MEDIUM | Restart/idempotency | `backend/api/routes/paper_trading.py:1756-1817` | Paper scan records new rows without an evident unique signal key; a restart/retry or overlapping scan can open duplicate same-symbol signals. APScheduler default max_instances=1 only protects a single process. | Add duplicate signal/restart test | Persist a deterministic idempotency key with unique constraint and coordinate across workers.
| 10 | LOW | Paper P&L | `backend/api/routes/paper_trading.py:2073-2079` | Paper square-off P&L is gross and omits broker charges/slippage. It is labelled as P&L without an explicit net/gross distinction. | Add charge model test | Report gross and net separately using configurable brokerage/taxes/slippage.

## 5. Trading-specific checklist

| Check | Result | Evidence |
|---|---|---|
| Scheduler timezone explicitly Asia/Kolkata | OK | `trading_orchestrator.py:159` |
| All `datetime.now()` calls are IST-aware | BUG | Several modules correctly use UTC for transport; `capital_deployment.py` uses naive `date.today()`; other callback timestamps are IST fixed-offset. Full repo call-site exhaustiveness not achieved. |
| Market hours, pre-open and square-off | PARTIAL | `09:15–15:30`, new-entry cutoff 15:00, squareoff 15:20; scanner has guards. Scheduler triggers jobs across days; pre-open scan callback can be invoked but guard returns. |
| NSE holidays/weekends | PARTIAL | `_execute_paper_scan` uses `is_trading_day`; scheduler and some jobs are not calendar-gated. |
| Job overlap/double-run controls | PARTIAL | APScheduler 3.x defaults max_instances=1/coalesce=True, but not explicit; multi-process startup lock only startup, not scheduler singleton. No DB idempotency shown. |
| Mid-day restart / duplicate orders | BUG / unproven | startup performs crash recovery for live positions; paper open rows are managed from DB, but scan idempotency/duplicate prevention not evident. |
| Current candle excluded | BUG | Pattern loop includes last element; regression test added and fails. |
| Lookahead bias | BUG | Current-candle pattern detection; MTF computes from fetched 1H history including latest item without verifying completion. |
| 5m/15m/1H candle alignment | NOT PROVEN | FYERS resolution mapping exists; no tested exchange-session boundary audit conducted. Hourly 9:15 anchoring not verified. |
| Gaps, zero volume, empty responses | PARTIAL | Empty histories mostly skip; volume filter only runs at length ≥12, no explicit error distinction for API errors vs no data in scan funnel. |
| FYERS rate limits/retries/errors | PARTIAL | Auth uses tenacity retries; quote/history paths need explicit review. Scan-level exceptions often continue with debug/warning logs. |
| Symbol format | PARTIAL | Universe uses `NSE:...-EQ`; input data passed through; exhaustive call-site validation not done. |
| Pattern textbook logic/threshold reachability | PARTIAL | 19 unique pattern families and existing unit tests; no independent textbook review of all rules was completed. |
| Confidence 0–100 and >=70 | BUG | 6-dimension engine clamps upper bound; main paper scan threshold is hardcoded 50. Several filters lower scores; output distribution not collected. |
| MTF logic | PARTIAL | Helper's any-of EMA or 1H confidence is straightforward; route catches exceptions and proceeds, which fails open if MTF computation errors. |
| Position sizing, quantity, limits | PARTIAL | Extensive risk manager and route limits exist; full account-specific path was not audited. Orchestrator call signature has mypy mismatch. |
| Long/short SL/target | PARTIAL | Direction-specific exits exist; strategy-wide quantization and all edge cases not validated.
| Tick size 0.05 | BUG / unproven | No uniform tick quantization observed at order boundary. |
| Max daily/open/per-stock limits | PARTIAL | Multiple controls exist in route/config; complete enforcement-chain proof not performed. |
| Duplicate signal idempotency | BUG / unproven | No dedupe key/unique constraint evident in scan insert path. |
| Paper/live separation | PARTIAL | Live only when preflight config enabled; DB error leaves `live_cfg=None` (paper default). Distinct helper exists. But live toggle is available to any authenticated user and multi-account fallback is unsafe. |
| Square-off all positions/P&L | BUG | Paper positions are individually caught and commit proceeds; live unmatched account can use wrong client; gross P&L excludes costs. |
| Multi-account isolation | BUG | Account client fallback can cross account; paper scan's paper row insert uses account ID `1` (around line 1817), so paper trades are not scoped to the originating account. |
| Float/money math | PARTIAL | DB numeric fields and some `Decimal` logic exist; route converts prices/P&L to float and rounds. |
| DB transactions | PARTIAL | SQLAlchemy sessions and explicit commits are common; multi-step scan/paper/live transactions need failure-injection validation. |
| SQL injection | OK in inspected dynamic filters | Dynamic date clauses use fixed fragments and bind parameters; no user value interpolated into identifiers. Not a full repository proof. |
| Daily token refresh/loud failure | PARTIAL | 09:00 auth job exists; errors logged but no reliable alert dispatch was found in that callback. |
| Scheduled exception logging | PARTIAL | Job callbacks catch/log; broad catches sometimes downgrade to debug and continue. |
| Telegram/Discord failure isolation | PARTIAL | Dispatcher/notification modules exist; not failure-injected in this audit. |
| Dashboard auth / secret exposure | PARTIAL | Most routes depend on JWT; `/health` is public by design. Live toggle is authenticated but not role restricted. No secret endpoint leak confirmed in scoped review. |

Pattern coverage count: 19 (not 38+); duplicate detector names: none. Named patterns are listed in System Map. Existing dedicated tests cover detector groups, but audit did not prove positive and negative synthetic cases for every name, especially complex chart/fake-breakout cases.

## 6. Zero-trades funnel & root cause

No historical candles or DB dump was available and the scan's local funnel was not instrumented to per-pattern/per-timeframe stage counts. Therefore no honest observed numerical distribution can be reported. The closest reproducible static funnel is:

```text
Stocks in universe:            expanded F&O/Nifty universe (80 mode) minus 6 banned symbols; exact list length not established here
Stocks in watchlist:           daily selector callback; DB unavailable
Candles fetched successfully:  unknown; fetch returns skip on short 5m history, API errors not separately counted
Patterns detected (raw):       unknown; 19 detector families; raw count not persisted
Signals after MTF filter:      unknown; MTF rejects only when it returns false; exceptions fail open
Signals with confidence >= 70: unknown; code uses `final_score < paper_threshold`, threshold is 50, so scores 50–69 qualify
Signals approved by risk:      unknown; counts/reasons exist in scan result only, not stored as a structured funnel
Orders placed (paper):         scan_result counter; no DB-backed funnel/audit series
```

The 70 cutoff is not the condition currently applied: line 1286 sets 50, then line 1612 rejects only scores below that threshold. Therefore 70 cannot be cited as the cause of zero trades. The code has no instrumentation to identify a stage dropping all signals. Plausible loss points include too few candles, no patterns in only the last three positions, hardcoded banned patterns/timeframe, 1.5x volume filter, 4H/1H directional checks, filters, minimum position value of ₹30,000, and risk/position limits. A recorded-data simulated day and score histogram remain unverified; the requested minute-by-minute E2E was not safe to run without an isolated DB and deterministic FYERS mock seam.

## 7. Test coverage

- Existing pytest collection: 3,065 tests on first run; 3,059 on the isolated run excluding DB tests (the newly added contracts were added after those runs).
- Existing suite status is recorded under Baseline. Pattern-specific test files exist for single/dual/triple/chart/fake patterns, risk, confidence, MTF, paper execution and scheduler/orchestrator behavior.
- Three new tests in `tests/test_audit_invariants.py` are regression contracts and are expected to fail on current source; they are not application fixes.
- Per-module coverage from that run (files with 100% are stated explicitly below):

| Module | Coverage | Module | Coverage |
|---|---:|---|---:|
| `backend/__init__.py` | 100% | `backend/api/__init__.py` | 100% |
| `backend/api/auth.py` | 100% | `backend/api/dependencies.py` | 100% |
| `backend/api/middleware/__init__.py` | 100% | `backend/api/middleware/rate_limit.py` | 83% |
| `backend/api/routes/__init__.py` | 100% | `backend/api/routes/account_auth.py` | 77% |
| `backend/api/routes/account_config.py` | 81% | `backend/api/routes/accounts.py` | 64% |
| `backend/api/routes/audit.py` | 67% | `backend/api/routes/auth.py` | 100% |
| `backend/api/routes/backtest.py` | 17% | `backend/api/routes/config.py` | 82% |
| `backend/api/routes/deployment.py` | 59% | `backend/api/routes/events.py` | 100% |
| `backend/api/routes/orb_ranges.py` | 100% | `backend/api/routes/paper_trading.py` | 6% |
| `backend/api/routes/positions.py` | 76% | `backend/api/routes/system.py` | 94% |
| `backend/api/routes/trades.py` | 88% | `backend/api/routes/watchlist.py` | 29% |
| `backend/core/__init__.py` | 100% | `backend/core/adaptive_blocklist.py` | 84% |
| `backend/core/backtest_engine.py` | 91% | `backend/core/backtest_metrics.py` | 100% |
| `backend/core/breakeven_manager.py` | 100% | `backend/core/capital_deployment.py` | 20% |
| `backend/core/confidence_engine.py` | 97% | `backend/core/config.py` | 100% |
| `backend/core/crash_recovery.py` | 88% | `backend/core/daily_drawdown.py` | 75% |
| `backend/core/dimension_integration_engine.py` | 97% | `backend/core/error_handler.py` | 94% |
| `backend/core/event_gate.py` | 40% | `backend/core/execution/__init__.py` | 100% |
| `backend/core/execution/exit_window.py` | 98% | `backend/core/execution/timeframe_coordinator.py` | 97% |
| `backend/core/exit_manager.py` | 97% | `backend/core/fii_dii_adjustment.py` | 99% |
| `backend/core/fii_dii_bias.py` | 98% | `backend/core/indicators/__init__.py` | 100% |
| `backend/core/indicators/adx_engine.py` | 99% | `backend/core/indicators/atr_engine.py` | 99% |
| `backend/core/indicators/ema_engine.py` | 95% | `backend/core/indicators/ema_gradient.py` | 99% |
| `backend/core/indicators/macd_engine.py` | 98% | `backend/core/indicators/macd_histogram_scorer.py` | 100% |
| `backend/core/indicators/rsi_engine.py` | 94% | `backend/core/indicators/rsi_gradient_scorer.py` | 99% |
| `backend/core/indicators/sr_vwap_combined_scorer.py` | 98% | `backend/core/indicators/volume_profile_scorer.py` | 96% |
| `backend/core/indicators/vwap_engine.py` | 99% | `backend/core/indicators/vwap_pullback_scorer.py` | 100% |
| `backend/core/kill_switch.py` | 76% | `backend/core/large_order_detector.py` | 99% |
| `backend/core/live_executor.py` | 88% | `backend/core/live_preflight.py` | 65% |
| `backend/core/market_calendar.py` | 84% | `backend/core/market_regime.py` | 86% |
| `backend/core/mtf_confirmation.py` | 97% | `backend/core/obi_engine.py` | 88% |
| `backend/core/obi_gradient_scorer.py` | 92% | `backend/core/obi_service.py` | 43% |
| `backend/core/one_r_profit.py` | 93% | `backend/core/orb_breakout_detector.py` | 97% |
| `backend/core/orb_detector.py` | 99% | `backend/core/orb_risk_calculator.py` | 100% |
| `backend/core/pattern_detector.py` | 94% | `backend/core/pattern_filter.py` | 99% |
| `backend/core/performance_tracker.py` | 95% | `backend/core/regime_pattern_score.py` | 92% |
| `backend/core/risk_manager.py` | 98% | `backend/core/sector_flow.py` | 76% |
| `backend/core/sector_limits.py` | 100% | `backend/core/security.py` | 90% |
| `backend/core/smart_time_stop.py` | 89% | `backend/core/stock_selector.py` | 99% |
| `backend/core/symbol_cooldown.py` | 64% | `backend/core/time_filter.py` | 100% |
| `backend/core/timeframe_scanner.py` | 97% | `backend/core/trade_quality_config.py` | 28% |
| `backend/core/trading_orchestrator.py` | 80% | `backend/core/volume_delta_engine.py` | 89% |
| `backend/core/volume_profile.py` | 79% | `backend/database.py` | 100% |
| `backend/main.py` | 34% | `backend/models/__init__.py` | 100% |
| `backend/models/account.py` | 100% | `backend/models/account_config.py` | 100% |
| `backend/models/audit_log.py` | 100% | `backend/models/audit_trail.py` | 100% |
| `backend/models/backtest_candle.py` | 100% | `backend/models/backtest_job.py` | 100% |
| `backend/models/backtest_trade.py` | 100% | `backend/models/base.py` | 100% |
| `backend/models/deployment_phase.py` | 100% | `backend/models/event_calendar.py` | 100% |
| `backend/models/fii_dii_bias.py` | 100% | `backend/models/fii_dii_data.py` | 100% |
| `backend/models/market_regime.py` | 100% | `backend/models/paper_position.py` | 100% |
| `backend/models/position.py` | 100% | `backend/models/stock_selection.py` | 100% |
| `backend/models/system_config.py` | 100% | `backend/models/watchlist.py` | 100% |
| `backend/schemas/__init__.py` | 100% | `backend/schemas/account.py` | 100% |
| `backend/schemas/account_config.py` | 100% | `backend/schemas/backtest.py` | 100% |
| `backend/schemas/event_calendar.py` | 97% | `backend/services/__init__.py` | 100% |
| `backend/services/account_auth_manager.py` | 59% | `backend/services/audit_logger.py` | 93% |
| `backend/services/broker_api.py` | 100% | `backend/services/broker_manager.py` | 94% |
| `backend/services/candle_reconstructor.py` | 97% | `backend/services/config_resolver.py` | 100% |
| `backend/services/depth_websocket_manager.py` | 71% | `backend/services/event_adjustment_service.py` | 90% |
| `backend/services/fii_dii_scraper.py` | 98% | `backend/services/fyers_auto_login.py` | 68% |
| `backend/services/fyers_client.py` | 70% | `backend/services/historical_data_loader.py` | 93% |
| `backend/services/notification.py` | 90% | `backend/services/orb_range_service.py` | 100% |
| `backend/services/order_websocket_manager.py` | 69% | `backend/services/order_ws_orchestrator.py` | 100% |
| `backend/services/paper_trading.py` | 37% | `backend/services/stock_universe.py` | 69% |
| `backend/services/websocket_manager.py` | 79% | `backend/services/zerodha_client.py` | 88% |
| `backend/utils/__init__.py` | 100% | `backend/utils/alert_dispatcher.py` | 62% |
| `backend/utils/audit.py` | 100% | `backend/utils/encryption.py` | 100% |
| `backend/utils/logging.py` | 97% | `backend/utils/seed_config.py` | 17% |

- Critical untested/low coverage: paper scan route (6%), backtest API (17%), capital deployment (20%), trade quality config (28%), app startup (34%), watchlist API (29%), event gate (40%), and OBI service (43%). In particular, full `_execute_paper_scan` with mock FYERS and DB; `_execute_auto_squareoff` with mismatched accounts; app lifespan boot with test DB; APScheduler execution under UTC; restart idempotency; and FYERS/Telegram failure injection were not demonstrated.
- Critical functions without demonstrated integration coverage: full `_execute_paper_scan` with mock FYERS and DB; `_execute_auto_squareoff` multi-account mismatch; app lifespan boot with test DB; APScheduler execution under UTC; error/timeout/expired-token/Telegram failure injection; restart idempotency.

## 8. Recommended fix order

1. Remove all cross-account client fallbacks in square-off, live monitoring and kill-switch paths; block and alert on missing matching account client.
2. Exclude the current candle consistently from pattern formation and all linked indicator/MTF calculations.
3. Replace the hardcoded 50 confidence floor with a single validated configuration value matching the 70-point product contract.
4. Add role authorization and audit requirements to live-mode activation; require explicit per-account preflight.
5. Make tests refuse implicit `config/.env` DB targets; require a named isolated test DB and transactional cleanup.
6. Add deterministic signal idempotency persisted in DB and cross-process scan coordination.
7. Make account ownership explicit for paper rows; remove hardcoded account ID 1 in multi-account paper mode.
8. Normalize all exchange-facing prices to ₹0.05 with Decimal and model charges/slippage in net paper P&L.
9. Make the scheduler's trading-day policy explicit and add single-instance behavior across multiple app workers.
10. Build a fully mocked end-to-end simulated-day suite and structured funnel metrics (universe → data → patterns/timeframe → filters → score histogram → risk reason → order).

### Test run safety note

The broad suite's DB fixture currently loads `config/.env`. The sandbox blocked its attempted connection, but this is a repository test-safety defect: do not run the suite with an implicit environment until `tests/conftest.py` is changed to require an explicit audit DB target. No source fix is included because the requested scope permits additions under `tests/` only.
