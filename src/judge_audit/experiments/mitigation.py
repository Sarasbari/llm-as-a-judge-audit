"""Combined mitigation runner (anti-verbosity + evidence-first + Strict Consensus)."""

from collections.abc import Mapping, Sequence
from typing import Any

from judge_audit.config import ModelConfig
from judge_audit.evaluation.judge import run_judge_batch
from judge_audit.experiments.position_bias import analyze_position_bias
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.metrics.stats import mcnemar_test, paired_bootstrap_ci, raw_agreement
from judge_audit.providers.base import LLMProvider


async def run_combined_mitigation(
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
    """Run anti-verbosity + evidence-first judging in both A|B and B|A orders."""
    count_ab = await run_judge_batch(
        run_id=run_id,
        pairs=pairs,
        presentation_order=("A", "B"),
        judge_role=judge_role,
        condition="mitigation:combined",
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
        condition="mitigation:combined",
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


def compare_baseline_vs_mitigated(
    *,
    baseline_evals: Sequence[dict[str, Any]],
    mitigated_ab: Sequence[dict[str, Any]],
    mitigated_ba: Sequence[dict[str, Any]],
    human_labels: Mapping[str, str],
    baseline_usage: Mapping[str, float] | None = None,
    mitigated_usage: Mapping[str, float] | None = None,
    n_resamples: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """Compare baseline vs combined-mitigation Strict Consensus with paired statistics."""
    pos_analysis = analyze_position_bias(
        evals_ab=mitigated_ab,
        evals_ba=mitigated_ba,
        human_labels=human_labels,
    )
    strict_outcomes = pos_analysis["strict_outcomes"]
    base_map = {e["item_id"]: e["derived_winner"] for e in baseline_evals if e["derived_winner"]}

    common = sorted(set(base_map) & set(strict_outcomes) & set(human_labels))
    if not common:
        return {"total_compared": 0}

    y_true = [human_labels[i] for i in common]
    y_base = [base_map[i] for i in common]
    y_mit = [strict_outcomes[i] for i in common]

    base_correct = [b == t for b, t in zip(y_base, y_true, strict=True)]
    mit_correct = [m == t for m, t in zip(y_mit, y_true, strict=True)]

    mcnemar = mcnemar_test(base_correct, mit_correct)
    delta_mean, ci_low, ci_high = paired_bootstrap_ci(
        [float(x) for x in base_correct],
        [float(x) for x in mit_correct],
        n_resamples=n_resamples,
        seed=seed,
    )

    result: dict[str, Any] = {
        "total_compared": len(common),
        "baseline_agreement": raw_agreement(y_true, y_base),
        "mitigated_end_to_end_agreement": raw_agreement(y_true, y_mit),
        "mitigated_strict_coverage": pos_analysis["strict_coverage"],
        "mitigated_resolved_agreement": pos_analysis.get("strict_resolved_agreement"),
        "agreement_delta": delta_mean,
        "agreement_delta_ci95": (ci_low, ci_high),
        "mcnemar": {
            "b_improved": mcnemar.b_improved,
            "c_regressed": mcnemar.c_regressed,
            "p_value": mcnemar.p_value,
            "method": mcnemar.method,
        },
    }
    if baseline_usage is not None and mitigated_usage is not None:
        result["cost_delta_usd"] = mitigated_usage.get("total_cost_usd", 0.0) - baseline_usage.get(
            "total_cost_usd", 0.0
        )
        result["token_delta"] = mitigated_usage.get("total_tokens", 0.0) - baseline_usage.get(
            "total_tokens", 0.0
        )
    return result
