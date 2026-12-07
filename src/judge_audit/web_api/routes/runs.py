"""Run monitor, job control, SSE events, analytics, gate, report, and evaluation routes."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import PlainTextResponse, StreamingResponse

from judge_audit.application.analytics import (
    analyze_run,
    evaluate_run_gate,
    generate_run_report,
)
from judge_audit.application.evaluations import get_evaluation_detail
from judge_audit.application.runs import get_run_detail, list_runs
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.web_api.dependencies import WebSettings, get_db, get_jobs_repo, get_settings
from judge_audit.web_api.schemas import GateEvaluateRequest, JobControlResponse
from judge_audit.web_jobs.repository import WebJobsRepository

router = APIRouter(prefix="/api/v1", tags=["runs"])


@router.get("/runs")
async def get_runs(
    limit: int = Query(default=50, ge=1, le=200),
    db: AuditDatabase = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """List persisted experiment runs newest first."""
    runs = await asyncio.to_thread(list_runs, db=db, limit=limit)
    return {"runs": runs}


@router.get("/runs/{run_id}")
async def get_run(
    run_id: str,
    db: AuditDatabase = Depends(get_db),  # noqa: B008
    repo: WebJobsRepository = Depends(get_jobs_repo),  # noqa: B008
) -> dict[str, Any]:
    """Return run snapshot, usage telemetry, and durable job records."""
    detail = await asyncio.to_thread(get_run_detail, db=db, run_id=run_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Unknown run_id: {run_id}")
    jobs = await asyncio.to_thread(repo.list_jobs_for_run, run_id)
    detail["jobs"] = [j.model_dump() for j in jobs]
    return detail


@router.post("/runs/{run_id}/jobs/{job_id}/pause", response_model=JobControlResponse)
async def pause_job(
    run_id: str,
    job_id: str,
    repo: WebJobsRepository = Depends(get_jobs_repo),  # noqa: B008
) -> JobControlResponse:
    """Request safe-boundary pause on a running job."""
    try:
        job = await asyncio.to_thread(repo.request_control, job_id=job_id, signal="pause")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if job.run_id != run_id:
        raise HTTPException(status_code=404, detail="Job does not belong to run_id")
    return JobControlResponse(job_id=job.job_id, state=job.state, control_signal=job.control_signal)


@router.post("/runs/{run_id}/jobs/{job_id}/cancel", response_model=JobControlResponse)
async def cancel_job(
    run_id: str,
    job_id: str,
    repo: WebJobsRepository = Depends(get_jobs_repo),  # noqa: B008
) -> JobControlResponse:
    """Request safe-boundary cancellation on a queued, paused, or running job."""
    try:
        job = await asyncio.to_thread(repo.request_control, job_id=job_id, signal="cancel")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if job.run_id != run_id:
        raise HTTPException(status_code=404, detail="Job does not belong to run_id")
    return JobControlResponse(job_id=job.job_id, state=job.state, control_signal=job.control_signal)


@router.post("/runs/{run_id}/jobs/{job_id}/resume", response_model=JobControlResponse)
async def resume_job(
    run_id: str,
    job_id: str,
    repo: WebJobsRepository = Depends(get_jobs_repo),  # noqa: B008
) -> JobControlResponse:
    """Re-queue a paused or failed job to resume from completed SQLite checkpoints."""
    existing = await asyncio.to_thread(repo.get_job, job_id)
    if existing is None or existing.run_id != run_id:
        raise HTTPException(status_code=404, detail="Job not found for run_id")
    try:
        job = await asyncio.to_thread(
            repo.transition_job,
            job_id=job_id,
            target_state="queued",
            event_type="job_resumed",
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return JobControlResponse(job_id=job.job_id, state=job.state, control_signal=job.control_signal)


@router.get("/runs/{run_id}/events")
async def stream_run_events(
    run_id: str,
    after_event_id: int = Query(default=0, ge=0),
    once: bool = Query(default=False),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    repo: WebJobsRepository = Depends(get_jobs_repo),  # noqa: B008
) -> StreamingResponse:
    """Stream persisted run_events as Server-Sent Events (supports Last-Event-ID replay)."""
    cursor = after_event_id
    if last_event_id and last_event_id.isdigit():
        cursor = max(cursor, int(last_event_id))

    async def _event_stream() -> AsyncIterator[str]:
        nonlocal cursor
        for _ in range(120):
            events = await asyncio.to_thread(
                repo.list_run_events, run_id=run_id, after_event_id=cursor
            )
            for ev in events:
                cursor = ev.event_id
                data_json = json.dumps(ev.model_dump())
                yield f"id: {ev.event_id}\nevent: {ev.event_type}\ndata: {data_json}\n\n"
            jobs = await asyncio.to_thread(repo.list_jobs_for_run, run_id)
            all_terminal = bool(jobs) and all(
                j.state in {"completed", "failed", "cancelled"} for j in jobs
            )
            if once or all_terminal:
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(_event_stream(), media_type="text/event-stream")


@router.get("/runs/{run_id}/analytics")
async def run_analytics(
    run_id: str,
    role: str = Query(default="judge_c"),
    db: AuditDatabase = Depends(get_db),  # noqa: B008
    settings: WebSettings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Return run reliability, Track A agreement, and role usage/latency telemetry."""
    detail = await asyncio.to_thread(get_run_detail, db=db, run_id=run_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Unknown run_id: {run_id}")
    return await asyncio.to_thread(
        analyze_run,
        db_path=settings.db_path,
        run_id=run_id,
        role=role,
    )


@router.post("/runs/{run_id}/gate")
async def run_gate(
    run_id: str,
    body: GateEvaluateRequest,
    settings: WebSettings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Evaluate PASS / FAIL / INCONCLUSIVE gate for a run."""
    res = await asyncio.to_thread(
        evaluate_run_gate,
        db_path=settings.db_path,
        run_id=run_id,
        role=body.role,
        min_samples=body.min_samples,
        min_first_pass=body.min_first_pass,
        min_human_labels=body.min_human_labels,
        scientific=body.scientific,
    )
    return {
        "status": res.status,
        "reasons": res.reasons,
        "sample_count": res.sample_count,
    }


@router.post("/runs/{run_id}/report")
async def build_run_report(
    run_id: str,
    settings: WebSettings = Depends(get_settings),  # noqa: B008
) -> dict[str, Any]:
    """Generate RESULTS.md and charts for run_id into configured results directory."""
    out_dir = settings.results_dir / "web_reports" / run_id
    report_path = await asyncio.to_thread(
        generate_run_report,
        db_path=settings.db_path,
        run_id=run_id,
        output_dir=out_dir,
    )
    return {"run_id": run_id, "report_filename": report_path.name}


@router.get("/runs/{run_id}/report/download", response_class=PlainTextResponse)
async def download_run_report(
    run_id: str,
    settings: WebSettings = Depends(get_settings),  # noqa: B008
) -> PlainTextResponse:
    """Download generated RESULTS.md for run_id."""
    report_path = settings.results_dir / "web_reports" / run_id / "RESULTS.md"
    if not report_path.exists():
        report_path = await asyncio.to_thread(
            generate_run_report,
            db_path=settings.db_path,
            run_id=run_id,
            output_dir=settings.results_dir / "web_reports" / run_id,
        )
    content = await asyncio.to_thread(report_path.read_text, "utf-8")
    return PlainTextResponse(
        content=content,
        headers={"Content-Disposition": f'attachment; filename="{run_id}_RESULTS.md"'},
    )


@router.get("/runs/{run_id}/evaluations")
async def list_run_evaluations(
    run_id: str,
    db: AuditDatabase = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """List judge evaluation rows (with row IDs) for failure inspection."""

    def _query() -> list[dict[str, Any]]:
        with db.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, item_id, judge_role, condition, presentation_order,
                       raw_json_valid, pydantic_valid, repair_attempted, repair_succeeded,
                       proposed_winner, derived_winner, created_at_utc
                FROM judge_evaluations
                WHERE run_id = ?
                ORDER BY id DESC
                LIMIT 500
                """,
                (run_id,),
            ).fetchall()
        return [
            {
                "evaluation_id": int(r["id"]),
                "item_id": str(r["item_id"]),
                "judge_role": str(r["judge_role"]),
                "condition": str(r["condition"]),
                "presentation_order": str(r["presentation_order"]),
                "raw_json_valid": bool(r["raw_json_valid"]),
                "pydantic_valid": bool(r["pydantic_valid"]),
                "repair_attempted": bool(r["repair_attempted"]),
                "repair_succeeded": bool(r["repair_succeeded"]),
                "proposed_winner": r["proposed_winner"],
                "derived_winner": r["derived_winner"],
                "created_at_utc": str(r["created_at_utc"]),
            }
            for r in rows
        ]

    evaluations = await asyncio.to_thread(_query)
    return {"run_id": run_id, "evaluations": evaluations}


@router.get("/evaluations/{evaluation_id}")
async def evaluation_detail(
    evaluation_id: int,
    db: AuditDatabase = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """Return full inspection details (raw output, winners, human label, model_calls)."""
    detail = await asyncio.to_thread(get_evaluation_detail, db=db, evaluation_id=evaluation_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Unknown evaluation_id: {evaluation_id}")
    return detail
