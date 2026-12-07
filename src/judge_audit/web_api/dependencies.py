"""Explicit runtime settings and dependency providers for FastAPI routes."""

from dataclasses import dataclass, field
from pathlib import Path

from fastapi import Request

from judge_audit.application.runtime import (
    DEFAULT_DB,
    DEFAULT_MODELS,
    DEFAULT_PROVIDERS,
    DEFAULT_TRACK_A,
    DEFAULT_TRACK_B,
)
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.web_jobs.repository import WebJobsRepository


@dataclass(frozen=True)
class WebSettings:
    """Server-side configuration resolved explicitly (never via relative CWD assumptions)."""

    db_path: Path = DEFAULT_DB
    providers_path: Path = DEFAULT_PROVIDERS
    models_path: Path = DEFAULT_MODELS
    track_a_path: Path = DEFAULT_TRACK_A
    track_b_path: Path = DEFAULT_TRACK_B
    uploads_dir: Path = Path("data/uploads")
    results_dir: Path = Path("results")
    allowed_origins: tuple[str, ...] = (
        "http://127.0.0.1:3000",
        "http://localhost:3000",
    )
    max_upload_bytes: int = 2 * 1024 * 1024
    start_embedded_worker: bool = False
    extra_worker_poll_seconds: float = field(default=0.25)


def get_settings(request: Request) -> WebSettings:
    """Retrieve WebSettings stored on FastAPI app.state."""
    settings: WebSettings = request.app.state.settings
    return settings


def get_db(request: Request) -> AuditDatabase:
    """Return AuditDatabase bound to configured db_path."""
    settings = get_settings(request)
    return AuditDatabase(settings.db_path)


def get_jobs_repo(request: Request) -> WebJobsRepository:
    """Return WebJobsRepository sharing the configured AuditDatabase."""
    return WebJobsRepository(get_db(request))
