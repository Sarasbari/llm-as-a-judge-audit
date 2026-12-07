"""Experiment catalog and idempotent durable launch routes."""

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from judge_audit.application.experiments import (
    ALLOWED_ABLATION_VARIANTS,
    ALLOWED_VERBOSITY_MODES,
)
from judge_audit.application.runtime import ensure_run
from judge_audit.config import load_app_config
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.web_api.dependencies import WebSettings, get_db, get_jobs_repo, get_settings
from judge_audit.web_api.schemas import ExperimentLaunchRequest, ExperimentLaunchResponse
from judge_audit.web_jobs.repository import WebJobsRepository

router = APIRouter(prefix="/api/v1/experiments", tags=["experiments"])


@router.get("/catalog")
async def experiment_catalog() -> dict[str, Any]:
    """Return supported experiment job types and allowed parameter values."""
    return {
        "job_types": [
            {
                "job_type": "generate",
                "label": "Candidate Generation",
                "description": (
                    "Generate blind candidate answer pairs from generator_a and generator_b."
                ),
                "requires_candidates": False,
            },
            {
                "job_type": "judge_baseline",
                "label": "Baseline Judging (Exp 0)",
                "description": "Evaluate fixed candidate pairs under the baseline rubric prompt.",
                "requires_candidates": True,
            },
            {
                "job_type": "audit_position",
                "label": "Position Bias Audit (Exp 1)",
                "description": (
                    "Evaluate A|B and B|A orders; compute Strict Consensus vs Score Aggregation."
                ),
                "requires_candidates": True,
            },
            {
                "job_type": "audit_length",
                "label": "Verbosity Sensitivity (Exp 2)",
                "description": (
                    "Measure preference shifts under redundant paraphrase or structural bloat."
                ),
                "requires_candidates": True,
                "allowed_modes": sorted(ALLOWED_VERBOSITY_MODES),
            },
            {
                "job_type": "audit_self_preference",
                "label": "Self-Preference Audit (Exp 3)",
                "description": "Compare source-blind vs source-attributed win rates across judges.",
                "requires_candidates": True,
            },
            {
                "job_type": "audit_ablation",
                "label": "Reasoning & Reference Ablation (Exp 4)",
                "description": (
                    "Compare baseline, evidence-first, solve-first, and external-reference."
                ),
                "requires_candidates": True,
                "allowed_variants": sorted(ALLOWED_ABLATION_VARIANTS),
            },
            {
                "job_type": "audit_repeatability",
                "label": "Repeatability Audit (Exp 5)",
                "description": (
                    "Run repeated uncached judge evaluations to measure consistency and validity."
                ),
                "requires_candidates": True,
            },
            {
                "job_type": "audit_mitigation",
                "label": "Combined Mitigation Stack",
                "description": (
                    "Run anti-verbosity + evidence-first + position-swapped Strict Consensus."
                ),
                "requires_candidates": True,
            },
        ]
    }


@router.post(
    "/launch",
    response_model=ExperimentLaunchResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def launch_experiment(
    body: ExperimentLaunchRequest,
    settings: WebSettings = Depends(get_settings),  # noqa: B008
    db: AuditDatabase = Depends(get_db),  # noqa: B008
    repo: WebJobsRepository = Depends(get_jobs_repo),  # noqa: B008
) -> ExperimentLaunchResponse:
    """Validate experiment options, snapshot config, and enqueue a durable background job."""
    if body.job_type == "audit_length":
        mode = body.mode or "redundant_paraphrase"
        if mode not in ALLOWED_VERBOSITY_MODES:
            raise HTTPException(
                status_code=422,
                detail=f"Unsupported verbosity mode '{mode}'",
            )
    if body.job_type == "audit_ablation":
        if not body.variant or body.variant not in ALLOWED_ABLATION_VARIANTS:
            raise HTTPException(
                status_code=422,
                detail=f"Ablation requires valid variant in {sorted(ALLOWED_ABLATION_VARIANTS)}",
            )

    cfg = await asyncio.to_thread(load_app_config, settings.providers_path, settings.models_path)
    if body.role not in cfg.roles:
        raise HTTPException(status_code=422, detail=f"Unknown role '{body.role}'")

    await asyncio.to_thread(ensure_run, db, body.run_id, body.job_type, cfg)

    payload: dict[str, Any] = {
        "dataset_track": body.dataset_track,
        "dataset_version": body.dataset_version,
        "role": body.role,
        "limit": body.limit,
        "no_cache": True if body.job_type == "audit_repeatability" else body.no_cache,
        "use_mock": body.use_mock,
        "mode": body.mode or "redundant_paraphrase",
        "variant": body.variant,
        "repeats": body.repeats,
        "all_judges": body.all_judges,
        "track_a_path": str(settings.track_a_path),
    }
    job, created = await asyncio.to_thread(
        repo.enqueue_job,
        run_id=body.run_id,
        job_type=body.job_type,
        payload=payload,
        idempotency_key=body.idempotency_key,
        progress_total=body.limit,
    )
    return ExperimentLaunchResponse(
        run_id=job.run_id,
        job_id=job.job_id,
        created_new=created,
        state=job.state,
    )
