"""Unit tests for M7 statistical metrics and combined mitigation comparison."""

import asyncio
import json
from pathlib import Path

import pytest

from judge_audit.config import load_app_config
from judge_audit.evaluation.judge import load_prompt_template
from judge_audit.experiments.mitigation import (
    compare_baseline_vs_mitigated,
    run_combined_mitigation,
)
from judge_audit.infrastructure.cache import ResponseCache
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.metrics.stats import (
    cluster_bootstrap_ci,
    holm_correction,
    mcnemar_test,
    paired_bootstrap_ci,
    quadratic_weighted_kappa,
    raw_agreement,
    wilson_interval,
)
from judge_audit.providers import MockProvider


def test_wilson_interval_and_qwk() -> None:
    p, low, high = wilson_interval(8, 10)
    assert p == pytest.approx(0.8)
    assert 0.0 <= low < p < high <= 1.0

    # QWK penalizes 0 vs 2 more heavily than 1 vs 2
    qwk_near = quadratic_weighted_kappa([2, 2, 1, 0], [2, 1, 1, 0])
    qwk_far = quadratic_weighted_kappa([2, 2, 1, 0], [0, 2, 1, 0])
    assert qwk_near > qwk_far
    assert quadratic_weighted_kappa([1, 1, 1], [1, 1, 1]) == 1.0


def test_mcnemar_exact_vs_chi2_and_zero_discordant() -> None:
    # b=8, c=2 -> discordant=10 (<25) -> exact_binomial
    before = [False] * 8 + [True] * 2 + [True] * 10
    after = [True] * 8 + [False] * 2 + [True] * 10
    res_exact = mcnemar_test(before, after)
    assert res_exact.method == "exact_binomial"
    assert (res_exact.b_improved, res_exact.c_regressed) == (8, 2)
    assert res_exact.p_value < 0.12

    # b=25, c=5 -> discordant=30 (>=25) -> chi2_cc
    res_chi2 = mcnemar_test([False] * 25 + [True] * 5, [True] * 25 + [False] * 5)
    assert res_chi2.method == "chi2_cc"
    assert res_chi2.p_value < 0.001

    # Zero discordant -> p=1.0
    res_zero = mcnemar_test([True, False], [True, False])
    assert res_zero.p_value == 1.0


def test_holm_correction_filters_single_weak_p_value() -> None:
    p_vals = [0.001, 0.04] + [0.5] * 10
    corrected = holm_correction(p_vals, alpha=0.05)
    assert corrected[0][1] is True   # 0.001 * 12 = 0.012 <= 0.05
    assert corrected[1][1] is False  # 0.04 * 11 = 0.44 > 0.05


def test_paired_and_cluster_bootstrap_deterministic() -> None:
    d1, l1, h1 = paired_bootstrap_ci([0.0, 0.0, 1.0], [1.0, 1.0, 1.0], n_resamples=200, seed=7)
    d2, l2, h2 = paired_bootstrap_ci([0.0, 0.0, 1.0], [1.0, 1.0, 1.0], n_resamples=200, seed=7)
    assert (d1, l1, h1) == (d2, l2, h2)
    assert l1 <= d1 <= h1

    clusters = [[1.0, 1.0], [0.0, 0.0], [1.0, 0.0]]
    obs, cl_low, cl_high = cluster_bootstrap_ci(
        clusters,
        lambda flat: sum(flat) / len(flat),
        n_resamples=200,
        seed=7,
    )
    assert obs == pytest.approx(0.5)
    assert cl_low <= obs <= cl_high


def test_combined_mitigation_and_baseline_comparison(tmp_path: Path) -> None:
    cfg = load_app_config(Path("configs/providers.yaml"), Path("configs/models.yaml"))
    model_cfg, _ = cfg.get_model("mock_model_a")
    db = AuditDatabase(tmp_path / "mit.db")
    db.create_run(run_id="run_mit", run_type="mitigation", config_snapshot={})
    db.upsert_item(item_id="q1", track="track_a", payload={"question": "Q1"})
    pairs = [{"item_id": "q1", "question": "Q1", "response_a": "RespA", "response_b": "RespB"}]

    # Always pick A in canonical space (when swapped, Answer 2 gets higher score)
    def responder(req) -> str:
        prompt = req.messages[0].content
        a_first = prompt.index("RespA") < prompt.index("RespB")
        c1, c2 = (2, 0) if a_first else (0, 2)
        return json.dumps(
            {
                "justification": "Evidence checked.",
                "answer_1_scores": {
                    "correctness": c1,
                    "completeness": 1,
                    "clarity": 1,
                    "has_critical_error": False,
                },
                "answer_2_scores": {
                    "correctness": c2,
                    "completeness": 1,
                    "clarity": 1,
                    "has_critical_error": False,
                },
                "proposed_winner": "1" if a_first else "2",
            }
        )

    provider = MockProvider(responder=responder)
    executor = ResilientExecutor(db=db, cache=ResponseCache(db))
    template = load_prompt_template(Path("prompts/judge_anti_verbosity.txt"))

    c_ab, c_ba = asyncio.run(
        run_combined_mitigation(
            run_id="run_mit",
            pairs=pairs,
            judge_role="judge_c",
            prompt_template=template,
            prompt_version="mit_1.0",
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
        )
    )
    assert (c_ab, c_ba) == (1, 1)

    evals = db.get_judge_evaluations(run_id="run_mit", judge_role="judge_c")
    ab_evals = [e for e in evals if e["presentation_order"] == "AB"]
    ba_evals = [e for e in evals if e["presentation_order"] == "BA"]
    baseline_evals = [{"item_id": "q1", "derived_winner": "B"}]
    human = {"q1": "A"}

    comp = compare_baseline_vs_mitigated(
        baseline_evals=baseline_evals,
        mitigated_ab=ab_evals,
        mitigated_ba=ba_evals,
        human_labels=human,
        baseline_usage={"total_cost_usd": 0.01, "total_tokens": 100.0},
        mitigated_usage={"total_cost_usd": 0.03, "total_tokens": 300.0},
        n_resamples=100,
    )
    assert comp["baseline_agreement"] == 0.0
    assert comp["mitigated_end_to_end_agreement"] == 1.0
    assert comp["cost_delta_usd"] == pytest.approx(0.02)
    assert raw_agreement(["A", "B"], ["A", "B"]) == 1.0

