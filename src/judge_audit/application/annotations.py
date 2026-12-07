"""Blind human annotation application service (identity_mapping stays server-side)."""

from typing import Any, Literal

from judge_audit.annotation.blind import (
    BlindPair,
    compute_cohens_kappa,
    prepare_blind_pair,
    record_human_annotation,
    select_regrade_items,
)
from judge_audit.evaluation.rubric import CriterionScores, Winner
from judge_audit.infrastructure.db import AuditDatabase


def build_blind_pair_for_item(
    *,
    db: AuditDatabase,
    run_id: str,
    item_id: str,
) -> BlindPair:
    """Prepare a randomized blind pair for item_id from stored candidate responses."""
    pairs = {p["item_id"]: p for p in db.get_candidate_pairs_for_run(run_id)}
    if item_id not in pairs:
        raise KeyError(f"Candidate pair not found for run_id='{run_id}', item_id='{item_id}'")
    pair = pairs[item_id]
    return prepare_blind_pair(
        item_id=item_id,
        question_text=pair["question"],
        response_a=pair["response_a"],
        response_b=pair["response_b"],
    )


def submit_blind_grades(
    *,
    db: AuditDatabase,
    item_id: str,
    question_text: str,
    option_1_text: str,
    option_2_text: str,
    presentation_order: tuple[Literal["A", "B"], Literal["A", "B"]],
    identity_mapping: dict[str, str],
    scores_opt1: CriterionScores,
    scores_opt2: CriterionScores,
    justification: str,
    is_regrade: bool,
) -> Winner:
    """Persist blind grades using server-side presentation_order and identity_mapping."""
    pair = BlindPair(
        item_id=item_id,
        question_text=question_text,
        option_1_text=option_1_text,
        option_2_text=option_2_text,
        presentation_order=presentation_order,
        identity_mapping=identity_mapping,
    )
    return record_human_annotation(
        db=db,
        pair=pair,
        scores_opt1=scores_opt1,
        scores_opt2=scores_opt2,
        justification=justification,
        is_regrade=is_regrade,
    )


def get_annotation_queue_summary(*, db: AuditDatabase, run_id: str | None = None) -> dict[str, Any]:
    """Return unannotated items, regrade candidates, and intra-rater Kappa."""
    primary = db.get_human_annotations(is_regrade=False)
    regrades = db.get_human_annotations(is_regrade=True)
    graded_ids = {row["item_id"] for row in primary}
    regraded_ids = {row["item_id"] for row in regrades}

    available_pairs = db.get_candidate_pairs_for_run(run_id) if run_id else []
    ungraded_items = [p["item_id"] for p in available_pairs if p["item_id"] not in graded_ids]
    regrade_candidates = select_regrade_items(
        [item_id for item_id in graded_ids if item_id not in regraded_ids],
        target_count=25,
    )

    first_by_item = {row["item_id"]: row["derived_winner"] for row in primary}
    paired_first: list[str] = []
    paired_second: list[str] = []
    for row in regrades:
        if row["item_id"] in first_by_item:
            paired_first.append(first_by_item[row["item_id"]])
            paired_second.append(row["derived_winner"])

    intra_kappa: float | None = (
        compute_cohens_kappa(paired_first, paired_second) if paired_first else None
    )
    return {
        "primary_count": len(primary),
        "regrade_count": len(regrades),
        "ungraded_item_ids": ungraded_items,
        "regrade_candidate_ids": regrade_candidates,
        "intra_rater_kappa": intra_kappa,
    }
