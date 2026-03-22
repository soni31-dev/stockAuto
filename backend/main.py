"""FastAPI application entry point for the Stock Automation Trading System."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.api.auth import verify_token
from backend.api.middleware.rate_limit import RateLimitMiddleware
from backend.api.routes import account_auth, account_config, accounts, audit, auth, backtest, config, deployment, events, orb_ranges, paper_trading, positions, system, trades
from backend.api.routes.positions import ws_router as positions_ws_router
from backend.api.routes.system import trading_router
from backend.database import close_engine
from backend.utils.logging import setup_logging

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown lifecycle."""
    setup_logging()
    logger.info("stock_Automation API starting up")
    yield
    logger.info("stock_Automation API shutting down")
    await close_engine()


app = FastAPI(title="stock_Automation API", version="1.0.1", lifespan=lifespan)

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
