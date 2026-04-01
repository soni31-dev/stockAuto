"""FastAPI application entry point for the Stock Automation Trading System."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from backend.api.auth import verify_token
from backend.api.middleware.rate_limit import RateLimitMiddleware
from backend.api.routes import account_auth, account_config, accounts, audit, auth, backtest, config, deployment, events, orb_ranges, paper_trading, positions, system, trades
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

    # Auto-connect all active accounts with TOTP on startup
    # Use a lock file to ensure only one worker runs this
    import os
    import fcntl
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

        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)
    except BlockingIOError:
        logger.info("Startup auto-connect: skipping (another worker handling it)")
    except Exception as e:
        logger.warning("Startup auto-connect failed: %s", e)

    yield
    logger.info("stock_Automation API shutting down")
    await close_engine()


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
app.include_router(deployment.router, prefix="/api/v1")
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
