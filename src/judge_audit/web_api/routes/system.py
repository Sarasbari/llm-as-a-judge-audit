"""Health, dashboard summary, and safe local settings routes."""

import asyncio
import os
from typing import Any

from fastapi import APIRouter, Depends

from judge_audit.application.dashboard import get_dashboard_summary
from judge_audit.config import load_app_config
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.web_api.dependencies import WebSettings, get_db, get_settings
from judge_audit.web_api.schemas import HealthResponse

router = APIRouter(prefix="/api/v1", tags=["system"])


@router.get("/health", response_model=HealthResponse)
async def health(
    settings: WebSettings = Depends(get_settings),  # noqa: B008
    db: AuditDatabase = Depends(get_db),  # noqa: B008
) -> HealthResponse:
    """Verify API readiness and SQLite connectivity."""
    await asyncio.to_thread(db.init_schema)
    return HealthResponse(
        status="ok",
        db_path_configured=True,
        db_ready=settings.db_path.exists(),
    )


@router.get("/dashboard/summary")
async def dashboard_summary(
    db: AuditDatabase = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """Return factual overview metrics and recent runs from SQLite."""
    return await asyncio.to_thread(get_dashboard_summary, db=db)


@router.get("/settings")
async def local_settings(
    settings: WebSettings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Return safe, read-only local deployment diagnostics (never raw secret values)."""
    cfg = await asyncio.to_thread(load_app_config, settings.providers_path, settings.models_path)
    credentials = {
        key: (True if not p.api_key_env else bool(os.environ.get(p.api_key_env, "").strip()))
        for key, p in cfg.providers.items()
    }
    return {
        "deployment_mode": "local_single_user",
        "bind_host": "127.0.0.1",
        "db_filename": settings.db_path.name,
        "db_exists": settings.db_path.exists(),
        "track_a_configured": settings.track_a_path.exists(),
        "track_b_configured": settings.track_b_path.exists(),
        "max_upload_bytes": settings.max_upload_bytes,
        "credentials_configured": credentials,
    }
