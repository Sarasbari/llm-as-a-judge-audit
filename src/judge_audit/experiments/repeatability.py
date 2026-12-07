"""Experiment 5: Repeatability and structured-output reliability (uncached runs)."""

from collections import defaultdict
from collections.abc import Sequence
from statistics import pvariance
from typing import Any

from judge_audit.config import ModelConfig
from judge_audit.evaluation.judge import run_judge_batch, summarize_judge_reliability
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.providers.base import LLMProvider


async def run_repeatability_experiment(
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
    repeats: int = 3,
    max_concurrency: int = 4,
) -> list[int]:
    """Run repeated independent judge evaluations with cache bypass strictly enforced."""
    counts: list[int] = []
    for rep_idx in range(1, repeats + 1):
        count = await run_judge_batch(
            run_id=run_id,
            pairs=pairs,
            presentation_order=("A", "B"),
            judge_role=judge_role,
            condition=f"repeat:{rep_idx}",
            prompt_template=prompt_template,
            prompt_version=prompt_version,
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
            bypass_cache=True,  # Mandatory: cache hits must never fake repeatability
            max_concurrency=max_concurrency,
        )
        counts.append(count)
    return counts


def analyze_repeatability(
    *,
    evals: Sequence[dict[str, Any]],
    expected_repeats: int = 3,
) -> dict[str, Any]:
    """Compute exact verdict consistency, score variance, and schema reliability."""
    by_item: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ev in evals:
        if ev["condition"].startswith("repeat:"):
            by_item[ev["item_id"]].append(ev)

    complete_items = {
        item_id: rows for item_id, rows in by_item.items() if len(rows) >= expected_repeats
    }
    if not complete_items:
        return {
            "items_evaluated": 0,
            "exact_verdict_consistency": 0.0,
            "mean_correctness_variance": 0.0,
            "reliability": summarize_judge_reliability(evals),
        }

    consistent_items = 0
    variances: list[float] = []

    for rows in complete_items.values():
        verdicts = [r["derived_winner"] for r in rows]
        if all(v is not None for v in verdicts) and len(set(verdicts)) == 1:
            consistent_items += 1

        corr_a_scores = [r["scores"]["A"]["correctness"] for r in rows if r["scores"] is not None]
        if len(corr_a_scores) >= 2:
            variances.append(float(pvariance(corr_a_scores)))

    return {
        "items_evaluated": len(complete_items),
        "exact_verdict_consistency": consistent_items / len(complete_items),
        "mean_correctness_variance": sum(variances) / len(variances) if variances else 0.0,
        "reliability": summarize_judge_reliability(evals),
    }
