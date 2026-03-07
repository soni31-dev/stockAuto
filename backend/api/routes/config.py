"""Config endpoint stub."""

from fastapi import APIRouter, Depends

from backend.api.dependencies import get_current_user

router = APIRouter(tags=["config"])


@router.get("/config")
async def get_config(username: str = Depends(get_current_user)):
    """Return config — stub for future implementation."""
    return {"config": {}, "editable": False}
