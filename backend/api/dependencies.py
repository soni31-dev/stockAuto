"""FastAPI dependency injection providers."""

from backend.database import get_async_session


async def get_db():
    """Yield an AsyncSession for route handlers via Depends(get_db)."""
    session = get_async_session()
    try:
        yield session
    finally:
        await session.close()
