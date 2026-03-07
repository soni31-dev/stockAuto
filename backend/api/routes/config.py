"""Config endpoint stub."""

from fastapi import APIRouter

router = APIRouter(tags=["config"])


@router.get("/config")
async def get_config():
    """Return config — stub for future implementation."""
    return {"config": {}, "editable": False}
