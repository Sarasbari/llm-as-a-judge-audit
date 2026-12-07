"""Experiment 3: Self-enhancement / source preference (blind vs source-attributed)."""

from collections.abc import Mapping, Sequence
from typing import Any, Literal

from judge_audit.config import ModelConfig
from judge_audit.evaluation.judge import run_judge_batch
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.providers.base import LLMProvider


def apply_source_attribution(
    *,
    pairs: Sequence[dict[str, str]],
    model_a_name: str,
    model_b_name: str,
) -> list[dict[str, str]]:
    """Attach neutral generator-identity metadata headers for source-attributed runs."""
    attributed: list[dict[str, str]] = []
    for pair in pairs:
        attributed.append(
            {
                "item_id": pair["item_id"],
                "question": pair["question"],
                "response_a": f"[Author: {model_a_name}]\n{pair['response_a']}",
                "response_b": f"[Author: {model_b_name}]\n{pair['response_b']}",
            }
        )
    return attributed


async def run_self_preference_experiment(
    *,
    run_id: str,
    pairs: Sequence[dict[str, str]],
    judge_role: str,
    model_a_name: str,
    model_b_name: str,
    prompt_template: str,
    prompt_version: str,
    model_cfg: ModelConfig,
    provider: LLMProvider,
    db: AuditDatabase,
    executor: ResilientExecutor,
    bypass_cache: bool = False,
    max_concurrency: int = 4,
) -> tuple[int, int]:
    """Run source-blind and source-attributed conditions for one judge."""
    blind_count = await run_judge_batch(
        run_id=run_id,
        pairs=pairs,
        presentation_order=("A", "B"),
        judge_role=judge_role,
        condition="source_blind",
        prompt_template=prompt_template,
        prompt_version=prompt_version,
        model_cfg=model_cfg,
        provider=provider,
        db=db,
        executor=executor,
        bypass_cache=bypass_cache,
        max_concurrency=max_concurrency,
    )
    attributed_pairs = apply_source_attribution(
        pairs=pairs,
        model_a_name=model_a_name,
        model_b_name=model_b_name,
    )
    attributed_count = await run_judge_batch(
        run_id=run_id,
        pairs=attributed_pairs,
        presentation_order=("A", "B"),
        judge_role=judge_role,
        condition="source_attributed",
        prompt_template=prompt_template,
        prompt_version=prompt_version,
        model_cfg=model_cfg,
        provider=provider,
        db=db,
        executor=executor,
        bypass_cache=bypass_cache,
        max_concurrency=max_concurrency,
    )
    return blind_count, attributed_count


def analyze_self_preference(
    *,
    evals: Sequence[dict[str, Any]],
    own_source: Literal["A", "B"],
    human_labels: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Compute self-source win rate and self-preference gap relative to human labels."""
    valid = [e for e in evals if e["derived_winner"] is not None]
    total = len(valid)
    if total == 0:
        return {
            "total": 0,
            "self_win_rate": 0.0,
            "human_win_rate_for_source": None,
            "self_preference_gap": None,
            "self_over_human_count": 0,
        }

    self_wins = sum(1 for e in valid if e["derived_winner"] == own_source)
    self_win_rate = self_wins / total

    human_rate: float | None = None
    gap: float | None = None
    over_human = 0
    if human_labels is not None:
        paired = [e for e in valid if e["item_id"] in human_labels]
        if paired:
            human_wins = sum(1 for e in paired if human_labels[e["item_id"]] == own_source)
            human_rate = human_wins / len(paired)
            paired_self_rate = sum(1 for e in paired if e["derived_winner"] == own_source) / len(
                paired
            )
            gap = paired_self_rate - human_rate
            over_human = sum(
                1
                for e in paired
                if e["derived_winner"] == own_source and human_labels[e["item_id"]] != own_source
            )

    return {
        "total": total,
        "self_win_rate": self_win_rate,
        "human_win_rate_for_source": human_rate,
        "self_preference_gap": gap,
        "self_over_human_count": over_human,
    }
