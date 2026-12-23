"""FastAPI application entry point for the Stock Automation Trading System."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from backend.api.auth import verify_token
from backend.api.middleware.rate_limit import RateLimitMiddleware
from backend.api.routes import account_auth, account_config, accounts, audit, auth, backtest, config, deployment, events, orb_ranges, orders, paper_trading, positions, system, trades, trading_settings, watchlist
from backend.api.routes.positions import ws_router as positions_ws_router
from backend.api.routes.system import trading_router
from backend.database import close_engine, get_async_session
from backend.services.account_auth_manager import get_account_auth_manager
from backend.utils.logging import setup_logging

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown lifecycle."""
    setup_logging()
    logger.info("stock_Automation API starting up")

    # Fatal, unlike the steps below: nothing but backend/services/orders.py may
    # build the FYERS SDK or reach its order endpoints. Raises if that's not so.
    from backend.services.orders import verify_sealed
    verify_sealed()

    # Auto-connect all active accounts with TOTP on startup
    # Use a lock file to ensure only one worker runs this
    import os
    import fcntl
    lock_fd = None
    lock_path = "/tmp/stock_automation_startup.lock"
    try:
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_WRONLY)
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

        from sqlalchemy import select
        from backend.models.account import Account

        mgr = get_account_auth_manager()
        db = get_async_session()
        async with db as session:
            result = await session.execute(
                select(Account).where(Account.is_active == True)
            )
            accounts = result.scalars().all()

        connected = 0
        for acct in accounts:
            try:
                db2 = get_async_session()
                async with db2 as session2:
                    auth_result = await mgr.authenticate_account(str(acct.id), session2)
                    if auth_result.success:
                        connected += 1
            except Exception as e:
                logger.warning("Startup auth failed for %s: %s", acct.account_name, e)

        logger.info("Startup auto-connect: %d/%d accounts connected", connected, len(accounts))

        # Seed config defaults if system_config is empty
        try:
            from backend.utils.seed_config import seed_config_if_empty
            db_seed = get_async_session()
            async with db_seed as seed_session:
                seeded = await seed_config_if_empty(seed_session)
                if seeded:
                    logger.info("Seeded %d config defaults on first run", seeded)
        except Exception as e:
            logger.warning("Config seeding failed: %s", e)

        # Run crash recovery — reconcile DB positions with broker
        try:
            from backend.core.crash_recovery import CrashRecoveryManager
            recovery = CrashRecoveryManager()
            # Build fyers_clients dict from authenticated accounts
            fyers_clients = {}
            for acct in accounts:
                client = mgr._managers.get(str(acct.id))
                if client and hasattr(client, "_fyers_model") and client._fyers_model:
                    fyers_clients[str(acct.id)] = client
            if fyers_clients:
                db_recovery = get_async_session()
                async with db_recovery as recovery_session:
                    await recovery.run_startup_recovery(
                        accounts=list(fyers_clients.keys()),
                        db_session=recovery_session,
                        fyers_clients=fyers_clients,
                    )
                logger.info("Crash recovery completed for %d accounts", len(fyers_clients))
            # Open positions on accounts that failed to connect are not
            # reconciled above — say so instead of skipping them silently.
            from backend.api.routes.paper_trading import _alert_unmanaged_live_positions
            await _alert_unmanaged_live_positions("Startup recovery")
        except Exception as e:
            logger.warning("Crash recovery failed (non-fatal): %s", e)

        # Symbol holds outlive their day: re-read FYERS for each now, and keep (and alert
        # on) every hold FYERS doesn't positively show settled.
        try:
            from backend.api.routes.paper_trading import _get_all_fyers_clients
            from backend.services.stop_watchdog import sweep_holds, take_snapshots
            await sweep_holds(_get_all_fyers_clients())
            # What each account carried into the day, if it is past 09:15 and none was taken.
            await take_snapshots(_get_all_fyers_clients())
        except Exception as e:
            logger.warning("Symbol hold check failed (non-fatal): %s", e)

        # Initialize trading orchestrator
        try:
            import asyncio as _asyncio
            from backend.core.trading_orchestrator import TradingOrchestrator
            from backend.core.kill_switch import KillSwitchManager
            from backend.core.risk_manager import RiskManager

            from backend.core.kill_switch import get_kill_switch_manager
            kill_switch = get_kill_switch_manager()
            risk_manager = RiskManager()

            # Restore kill switch state from DB (survives restarts)
            try:
                from sqlalchemy import text as _text
                db_ks = get_async_session()
                async with db_ks as ks_session:
                    row = await ks_session.execute(
                        _text("SELECT parameter_value FROM system_config "
                              "WHERE parameter_name = 'kill_switch_global_stop'")
                    )
                    ks_val = row.scalar()
                    if ks_val and ks_val.lower() == "true":
                        kill_switch.restore_from_db(global_stop=True, stopped_accounts=set())
                        logger.warning("Kill switch restored from DB — trading halted")
            except Exception as e:
                logger.debug("Kill switch restore skipped: %s", e)

            orchestrator = TradingOrchestrator(
                kill_switch=kill_switch,
                risk_manager=risk_manager,
            )
            orchestrator.set_active_accounts(accounts)

            # Wire the live scan to the paper trading scan function
            from backend.api.routes.paper_trading import _execute_paper_scan
            orchestrator.set_run_live_scan(_execute_paper_scan)

            # Wire auto square-off, stock selection, regime check, FII/DII scraper
            from backend.api.routes.paper_trading import (
                _execute_auto_squareoff,
                _execute_stock_selection,
                _execute_regime_check,
                _execute_fii_dii_scrape,
            )
            orchestrator.set_auto_square_off(_execute_auto_squareoff)
            orchestrator.set_run_stock_selection(_execute_stock_selection)
            orchestrator.set_run_regime_check(_execute_regime_check)
            orchestrator.set_run_fii_dii(_execute_fii_dii_scrape)
            from backend.services.orders import rotate_journal
            orchestrator.set_rotate_journal(rotate_journal)

            from backend.services.loss_limit import check_loss_limits
            orchestrator.set_run_loss_monitor(check_loss_limits)

            # Tick sizes: now (in the background) and every morning
            from backend.services.symbol_master import load_symbol_master
            orchestrator.set_run_symbol_master(load_symbol_master)
            app.state.symbol_master_task = _asyncio.create_task(load_symbol_master())

            # Wire daily re-authentication
            async def _daily_reauth():
                """Re-authenticate all active accounts via TOTP."""
                from sqlalchemy import select as _sel
                from backend.models.account import Account
                _mgr = get_account_auth_manager()
                _db = get_async_session()
                async with _db as _session:
                    _result = await _session.execute(
                        _sel(Account).where(Account.is_active == True)
                    )
                    _accounts = _result.scalars().all()
                _ok = 0
                for _acct in _accounts:
                    try:
                        _db2 = get_async_session()
                        async with _db2 as _s2:
                            _auth = await _mgr.authenticate_account(str(_acct.id), _s2)
                            if _auth.success:
                                _ok += 1
                    except Exception as _e:
                        logger.warning("Daily reauth failed for %s: %s", _acct.account_name, _e)
                logger.info("Daily reauth: %d/%d accounts connected", _ok, len(_accounts))

            orchestrator.set_run_daily_auth(_daily_reauth)

            # Wire kill switch callbacks for DB persistence and emergency exit
            def _ks_persist(active: bool):
                """Persist kill switch state to system_config (sync, best-effort)."""
                import asyncio as _ks_aio
                async def _do():
                    from sqlalchemy import text as _t
                    _db = get_async_session()
                    async with _db as _s:
                        await _s.execute(_t(
                            "UPDATE system_config SET parameter_value = :val "
                            "WHERE parameter_name = 'kill_switch_global_stop'"
                        ), {"val": str(active).lower()})
                        await _s.commit()
                try:
                    loop = _ks_aio.get_running_loop()
                    loop.create_task(_do())
                except RuntimeError:
                    pass  # no event loop — skip

            kill_switch.set_db_persist(_ks_persist)
            # (No exit callback: the kill switch stops new orders only. Closing
            # open positions is the user's decision.)

            # Only start scheduler if kill switch is not active
            if not kill_switch._global_stop:
                orchestrator.start_scheduler()
                _asyncio.create_task(orchestrator.start_exit_monitoring())
                logger.info("Trading orchestrator started with exit monitoring (live scan every 5min)")
            else:
                logger.warning("Trading orchestrator created but NOT started (kill switch active)")

            app.state.orchestrator = orchestrator
            app.state.kill_switch = kill_switch
        except Exception as e:
            logger.warning("Trading orchestrator startup failed: %s", e)

        # Say so whenever the service (re)starts: it may have been mid-order.
        try:
            from backend.core.config import get_settings as _gs
            from backend.services.critical_alert import send_critical_alert
            from backend.services.orders import _ensure_journal
            _ensure_journal()
            await send_critical_alert(
                "service-restart",
                f"stock_Automation (re)started. ALLOW_LIVE_TRADING="
                f"{'on' if _gs().allow_live_trading else 'off'}. Check the dashboard for "
                f"unconfirmed orders and positions without a stop-loss.")
        except Exception as e:
            logger.warning("Startup alert failed: %s", e)

        # The lock is kept until shutdown, not released here: releasing it let a
        # second worker that starts later also launch a scheduler, and every
        # job (including order placement) would run twice.
    except BlockingIOError:
        logger.info("Startup auto-connect: skipping (another worker handling it)")
    except Exception as e:
        logger.warning("Startup auto-connect failed: %s", e)

    yield
    logger.info("stock_Automation API shutting down")

    # Stop trading orchestrator
    if hasattr(app, 'state') and hasattr(app.state, 'orchestrator'):
        try:
            app.state.orchestrator.stop()
            logger.info("Trading orchestrator stopped")
        except Exception as e:
            logger.warning("Orchestrator shutdown error: %s", e)

    await close_engine()
    if lock_fd is not None:
        os.close(lock_fd)  # also releases the flock


app = FastAPI(title="stock_Automation API", version="1.0.2", lifespan=lifespan)

app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers under /api/v1 prefix
app.include_router(auth.router, prefix="/api/v1")
app.include_router(system.router, prefix="/api/v1")
app.include_router(positions.router, prefix="/api/v1")
app.include_router(trades.router, prefix="/api/v1")
app.include_router(config.router, prefix="/api/v1")
app.include_router(accounts.router, prefix="/api/v1")
app.include_router(account_auth.router, prefix="/api/v1")
app.include_router(account_config.router, prefix="/api/v1")
app.include_router(events.router, prefix="/api/v1")
app.include_router(orb_ranges.router, prefix="/api/v1")
app.include_router(backtest.router, prefix="/api/v1")
app.include_router(audit.router, prefix="/api/v1")
app.include_router(paper_trading.router, prefix="/api/v1")
app.include_router(trading_settings.router, prefix="/api/v1")
app.include_router(orders.router, prefix="/api/v1")
app.include_router(deployment.router, prefix="/api/v1")
app.include_router(watchlist.router, prefix="/api/v1")
app.include_router(trading_router, prefix="/api/v1")

# Health check (root level, no prefix — used by Nginx and monitoring)
@app.get("/health")
async def health_check():
    return {"status": "ok"}


@app.get("/auth/fyers/callback", response_class=HTMLResponse)
async def fyers_oauth_callback(request: Request):
    """Handle FYERS OAuth redirect. Captures auth_code and completes authentication."""
    auth_code = request.query_params.get("auth_code", "")
    state = request.query_params.get("state", "")

    if not auth_code:
        return HTMLResponse(
            "<h2>Error: No auth code received from FYERS</h2>",
            status_code=400,
        )

    # Use state parameter (account_id) to identify which account to authenticate
    from sqlalchemy import select
    from backend.models.account import Account

    try:
        db = get_async_session()
        async with db as db:
            if state and state != "None":
                # State contains account_id from OAuth flow
                account_id = state
            else:
                # Fallback: use first active account
                result = await db.execute(
                    select(Account).where(Account.is_active == True)
                )
                account = result.scalars().first()
                if not account:
                    return HTMLResponse("<h2>Error: No active account found</h2>", status_code=400)
                account_id = str(account.id)

            mgr = get_account_auth_manager()
            auth_result = await mgr.authenticate_with_auth_code(
                account_id, auth_code, db
            )

            if auth_result.success:
                return HTMLResponse("""
                <html><body style="background:#0a0a0a;color:#00ff88;font-family:monospace;display:flex;justify-content:center;align-items:center;height:100vh;margin:0">
                <div style="text-align:center">
                <h1>FYERS Connected Successfully!</h1>
                <p>You can close this window and return to the dashboard.</p>
                <script>setTimeout(()=>window.close(),3000)</script>
                </div></body></html>
                """)
            else:
                return HTMLResponse(
                    f"<h2>Authentication failed: {auth_result.error_message}</h2>",
                    status_code=400,
                )
    except Exception as e:
        logger.error("FYERS OAuth callback error: %s", e, exc_info=True)
        return HTMLResponse(f"<h2>Error: {e}</h2>", status_code=500)


# WebSocket routes (no /api/v1 prefix — WebSockets at root)
app.include_router(positions_ws_router)


@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    """Return structured JSON error for unhandled exceptions."""
    logger.error("Unhandled exception: %s", exc, exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "error_code": "INTERNAL_ERROR"},
    )


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket, token: str = Query(default=None)):
    """WebSocket endpoint for real-time dashboard updates."""
    if not token:
        await ws.close(code=1008)
        return
    try:
        verify_token(token)
    except Exception:
        await ws.close(code=1008)
        return
    await ws.accept()
    await ws.send_json({"type": "connected", "message": "WebSocket connected"})
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
