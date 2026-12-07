"""FastAPI application factory for JudgeLab local web backend."""

import asyncio
import contextlib
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from judge_audit.config import load_dotenv
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.web_api.dependencies import WebSettings
from judge_audit.web_api.routes import annotations, datasets, experiments, models, runs, system
from judge_audit.web_jobs.worker import WebWorker


def create_app(settings: WebSettings | None = None) -> FastAPI:
    """Create and configure the JudgeLab FastAPI application."""
    resolved = settings or WebSettings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        load_dotenv()
        db = AuditDatabase(resolved.db_path)
        stop_event = asyncio.Event()
        worker_task: asyncio.Task[None] | None = None
        if resolved.start_embedded_worker:
            worker = WebWorker(
                db=db,
                providers_path=resolved.providers_path,
                models_path=resolved.models_path,
                track_a_path=resolved.track_a_path,
            )
            worker_task = asyncio.create_task(
                worker.run_loop(
                    stop_event=stop_event, poll_interval=resolved.extra_worker_poll_seconds
                )
            )
        try:
            yield
        finally:
            stop_event.set()
            if worker_task is not None:
                worker_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await worker_task

    app = FastAPI(
        title="JudgeLab API",
        version="0.1.0",
        description="Local-first FastAPI backend for the JudgeLab LLM-as-a-Judge Audit platform.",
        lifespan=lifespan,
    )
    app.state.settings = resolved

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved.allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-Request-ID", "Last-Event-ID"],
    )

    @app.middleware("http")
    async def attach_request_id(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:12]}"
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response

    app.include_router(system.router)
    app.include_router(datasets.router)
    app.include_router(models.router)
    app.include_router(experiments.router)
    app.include_router(annotations.router)
    app.include_router(runs.router)
    return app


app = create_app(WebSettings(start_embedded_worker=True))
