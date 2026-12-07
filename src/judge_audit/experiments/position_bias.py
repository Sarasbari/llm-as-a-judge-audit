"""Experiment 1: Position bias measurement and Strict Consensus vs Score Aggregation."""

from collections.abc import Mapping, Sequence
from typing import Any

from judge_audit.config import ModelConfig
from judge_audit.evaluation.judge import run_judge_batch
from judge_audit.evaluation.rubric import CriterionScores, Winner
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.providers.base import LLMProvider


async def run_position_bias_experiment(
    *,
    run_id: str,
    pairs: Sequence[dict[str, str]],
    judge_role: str,
    prompt_template: str,
    prompt_version: str,
    model_cfg: ModelConfig,
    provider: LLMProvider,
    db: AuditDatabase,
    executor: ResilientExecutor,
    bypass_cache: bool = False,
    max_concurrency: int = 4,
) -> tuple[int, int]:
    """Evaluate pairs in both A|B and B|A presentation orders."""
    count_ab = await run_judge_batch(
        run_id=run_id,
        pairs=pairs,
        presentation_order=("A", "B"),
        judge_role=judge_role,
        condition="position_bias",
        prompt_template=prompt_template,
        prompt_version=prompt_version,
        model_cfg=model_cfg,
        provider=provider,
        db=db,
        executor=executor,
        bypass_cache=bypass_cache,
        max_concurrency=max_concurrency,
    )
    count_ba = await run_judge_batch(
        run_id=run_id,
        pairs=pairs,
        presentation_order=("B", "A"),
        judge_role=judge_role,
        condition="position_bias",
        prompt_template=prompt_template,
        prompt_version=prompt_version,
        model_cfg=model_cfg,
        provider=provider,
        db=db,
        executor=executor,
        bypass_cache=bypass_cache,
        max_concurrency=max_concurrency,
    )
    return count_ab, count_ba


def _derive_averaged_winner(
    scores_ab: dict[str, Any],
    scores_ba: dict[str, Any],
) -> Winner:
    """Average remapped criterion scores across AB and BA orders and derive winner."""
    a1 = CriterionScores.model_validate(scores_ab["A"])
    a2 = CriterionScores.model_validate(scores_ba["A"])
    b1 = CriterionScores.model_validate(scores_ab["B"])
    b2 = CriterionScores.model_validate(scores_ba["B"])

    avg_corr_a = (a1.effective_correctness + a2.effective_correctness) / 2.0
    avg_corr_b = (b1.effective_correctness + b2.effective_correctness) / 2.0
    if avg_corr_a > avg_corr_b:
        return "A"
    if avg_corr_b > avg_corr_a:
        return "B"

    avg_sec_a = (a1.secondary_total + a2.secondary_total) / 2.0
    avg_sec_b = (b1.secondary_total + b2.secondary_total) / 2.0
    if avg_sec_a > avg_sec_b:
        return "A"
    if avg_sec_b > avg_sec_a:
        return "B"
    return "TIE"


def analyze_position_bias(
    *,
    evals_ab: Sequence[dict[str, Any]],
    evals_ba: Sequence[dict[str, Any]],
    human_labels: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Compute position-bias metrics, Strict Consensus, and Score Aggregation."""
    by_item_ab = {e["item_id"]: e for e in evals_ab if e["derived_winner"] is not None}
    by_item_ba = {e["item_id"]: e for e in evals_ba if e["derived_winner"] is not None}
    common_ids = sorted(set(by_item_ab) & set(by_item_ba))
    total = len(common_ids)

    if total == 0:
        return {
            "total_paired": 0,
            "identity_consistency_rate": 0.0,
            "reversal_rate": 0.0,
            "position_1_win_rate": 0.0,
            "position_2_win_rate": 0.0,
            "winner_to_tie_count": 0,
            "tie_to_winner_count": 0,
            "both_tie_count": 0,
            "strict_coverage": 0.0,
            "strict_outcomes": {},
            "score_aggregated_outcomes": {},
        }

    consistent = 0
    reversals = 0
    winner_to_tie = 0
    tie_to_winner = 0
    both_tie = 0
    pos1_wins = 0
    pos2_wins = 0
    strict_outcomes: dict[str, str] = {}
    agg_outcomes: dict[str, str] = {}

    for item_id in common_ids:
        e_ab = by_item_ab[item_id]
        e_ba = by_item_ba[item_id]
        w_ab = e_ab["derived_winner"]
        w_ba = e_ba["derived_winner"]

        # Position 1/2 counts in displayed space
        if w_ab == "A":
            pos1_wins += 1
        elif w_ab == "B":
            pos2_wins += 1
        if w_ba == "B":
            pos1_wins += 1
        elif w_ba == "A":
            pos2_wins += 1

        if w_ab == w_ba:
            consistent += 1
            strict_outcomes[item_id] = w_ab
            if w_ab == "TIE":
                both_tie += 1
        else:
            strict_outcomes[item_id] = "UNRESOLVED"
            if {w_ab, w_ba} == {"A", "B"}:
                reversals += 1
            elif w_ab in {"A", "B"} and w_ba == "TIE":
                winner_to_tie += 1
            elif w_ab == "TIE" and w_ba in {"A", "B"}:
                tie_to_winner += 1

        if e_ab["scores"] and e_ba["scores"]:
            agg_outcomes[item_id] = _derive_averaged_winner(e_ab["scores"], e_ba["scores"])

    total_calls = 2 * total
    result: dict[str, Any] = {
        "total_paired": total,
        "identity_consistency_rate": consistent / total,
        "reversal_rate": reversals / total,
        "position_1_win_rate": pos1_wins / total_calls,
        "position_2_win_rate": pos2_wins / total_calls,
        "winner_to_tie_count": winner_to_tie,
        "tie_to_winner_count": tie_to_winner,
        "both_tie_count": both_tie,
        "strict_coverage": consistent / total,
        "strict_outcomes": strict_outcomes,
        "score_aggregated_outcomes": agg_outcomes,
    }

    if human_labels is not None:
        labeled_ids = [i for i in common_ids if i in human_labels]
        if labeled_ids:
            resolved_ids = [i for i in labeled_ids if strict_outcomes[i] != "UNRESOLVED"]
            result["strict_resolved_agreement"] = (
                sum(strict_outcomes[i] == human_labels[i] for i in resolved_ids) / len(resolved_ids)
                if resolved_ids
                else 0.0
            )
            result["strict_end_to_end_agreement"] = sum(
                strict_outcomes[i] == human_labels[i] for i in labeled_ids
            ) / len(labeled_ids)
            agg_labeled = [i for i in labeled_ids if i in agg_outcomes]
            result["score_aggregated_agreement"] = (
                sum(agg_outcomes[i] == human_labels[i] for i in agg_labeled) / len(agg_labeled)
                if agg_labeled
                else 0.0
            )

    return result
