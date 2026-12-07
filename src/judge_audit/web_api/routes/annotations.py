"""Blind human annotation routes (identity_mapping never leaves the server)."""

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from judge_audit.application.annotations import (
    build_blind_pair_for_item,
    get_annotation_queue_summary,
    submit_blind_grades,
)
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.web_api.dependencies import get_db, get_jobs_repo
from judge_audit.web_api.schemas import (
    BlindAnnotationSessionResponse,
    CreateAnnotationSessionRequest,
    SubmitAnnotationRequest,
    SubmitAnnotationResponse,
)
from judge_audit.web_jobs.repository import WebJobsRepository

router = APIRouter(prefix="/api/v1/annotations", tags=["annotations"])


@router.get("/queue")
async def annotation_queue(
    run_id: str | None = Query(default=None),
    db: AuditDatabase = Depends(get_db),  # noqa: B008
) -> dict[str, Any]:
    """Return ungraded items, re-grade candidates, and intra-rater Kappa."""
    return await asyncio.to_thread(get_annotation_queue_summary, db=db, run_id=run_id)


@router.post("/sessions", response_model=BlindAnnotationSessionResponse)
async def create_blind_session(
    body: CreateAnnotationSessionRequest,
    db: AuditDatabase = Depends(get_db),  # noqa: B008
    repo: WebJobsRepository = Depends(get_jobs_repo),  # noqa: B008
) -> BlindAnnotationSessionResponse:
    """Create a blind annotation session; strip all model/identity fields from response."""
    try:
        pair = await asyncio.to_thread(
            build_blind_pair_for_item,
            db=db,
            run_id=body.run_id,
            item_id=body.item_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    sess = await asyncio.to_thread(
        repo.create_annotation_session,
        run_id=body.run_id,
        item_id=pair.item_id,
        is_regrade=body.is_regrade,
        presentation_order=pair.presentation_order,
        identity_mapping=pair.identity_mapping,
    )
    return BlindAnnotationSessionResponse(
        session_id=sess.session_id,
        run_id=sess.run_id,
        item_id=sess.item_id,
        is_regrade=sess.is_regrade,
        question_text=pair.question_text,
        option_1_text=pair.option_1_text,
        option_2_text=pair.option_2_text,
        expires_at_utc=sess.expires_at_utc,
    )


@router.get("/sessions/{session_id}", response_model=BlindAnnotationSessionResponse)
async def get_blind_session(
    session_id: str,
    db: AuditDatabase = Depends(get_db),  # noqa: B008
    repo: WebJobsRepository = Depends(get_jobs_repo),  # noqa: B008
) -> BlindAnnotationSessionResponse:
    """Restore an open blind annotation session on page refresh without leaking identities."""
    sess = await asyncio.to_thread(repo.get_annotation_session, session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail="Unknown annotation session")
    if sess.state != "open":
        raise HTTPException(status_code=409, detail=f"Session is already {sess.state}")

    pairs = await asyncio.to_thread(db.get_candidate_pairs_for_run, sess.run_id)
    pair_map = {p["item_id"]: p for p in pairs}
    if sess.item_id not in pair_map:
        raise HTTPException(status_code=404, detail="Candidate pair not found")
    raw_pair = pair_map[sess.item_id]

    opt1 = (
        raw_pair["response_a"] if sess.presentation_order == ("A", "B") else raw_pair["response_b"]
    )
    opt2 = (
        raw_pair["response_b"] if sess.presentation_order == ("A", "B") else raw_pair["response_a"]
    )
    return BlindAnnotationSessionResponse(
        session_id=sess.session_id,
        run_id=sess.run_id,
        item_id=sess.item_id,
        is_regrade=sess.is_regrade,
        question_text=raw_pair["question"],
        option_1_text=opt1,
        option_2_text=opt2,
        expires_at_utc=sess.expires_at_utc,
    )


@router.post("/sessions/{session_id}/submit", response_model=SubmitAnnotationResponse)
async def submit_blind_session(
    session_id: str,
    body: SubmitAnnotationRequest,
    db: AuditDatabase = Depends(get_db),  # noqa: B008
    repo: WebJobsRepository = Depends(get_jobs_repo),  # noqa: B008
) -> SubmitAnnotationResponse:
    """Submit blind scores; server claims session atomically and derives canonical winner."""
    if not body.justification.strip():
        raise HTTPException(status_code=422, detail="Justification must be non-empty")

    try:
        sess = await asyncio.to_thread(
            repo.claim_annotation_session_for_submit,
            session_id=session_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    pairs = await asyncio.to_thread(db.get_candidate_pairs_for_run, sess.run_id)
    pair_map = {p["item_id"]: p for p in pairs}
    if sess.item_id not in pair_map:
        raise HTTPException(status_code=404, detail="Candidate pair no longer available")
    raw_pair = pair_map[sess.item_id]

    opt1 = (
        raw_pair["response_a"] if sess.presentation_order == ("A", "B") else raw_pair["response_b"]
    )
    opt2 = (
        raw_pair["response_b"] if sess.presentation_order == ("A", "B") else raw_pair["response_a"]
    )

    await asyncio.to_thread(
        submit_blind_grades,
        db=db,
        item_id=sess.item_id,
        question_text=raw_pair["question"],
        option_1_text=opt1,
        option_2_text=opt2,
        presentation_order=sess.presentation_order,
        identity_mapping=sess.identity_mapping,
        scores_opt1=body.option_1_scores,
        scores_opt2=body.option_2_scores,
        justification=body.justification.strip(),
        is_regrade=sess.is_regrade,
    )
    return SubmitAnnotationResponse(
        session_id=sess.session_id,
        item_id=sess.item_id,
        is_regrade=sess.is_regrade,
        status="submitted",
    )
