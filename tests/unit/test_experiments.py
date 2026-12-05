"""Unit tests for M6 bias audit experiment analysis and orchestration."""

import asyncio
import json
from pathlib import Path

from judge_audit.config import load_app_config
from judge_audit.datasets.track_a import load_track_a_questions
from judge_audit.evaluation.judge import load_prompt_template
from judge_audit.experiments.ablations import (
    run_evidence_first_ablation,
    run_external_reference_ablation,
    run_solve_first_ablation,
)
from judge_audit.experiments.position_bias import analyze_position_bias
from judge_audit.experiments.repeatability import analyze_repeatability
from judge_audit.experiments.self_preference import (
    analyze_self_preference,
    apply_source_attribution,
)
from judge_audit.experiments.verbosity import (
    analyze_verbosity_shift,
    build_verbosity_pairs,
)
from judge_audit.infrastructure.cache import ResponseCache
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.providers import MockProvider


def _eval_row(
    item_id: str,
    winner: str,
    corr_a: int,
    corr_b: int,
    condition: str = "baseline",
) -> dict:
    return {
        "item_id": item_id,
        "condition": condition,
        "derived_winner": winner,
        "proposed_winner": winner,
        "raw_json_valid": True,
        "pydantic_valid": True,
        "repair_attempted": False,
        "repair_succeeded": False,
        "scores": {
            "A": {
                "correctness": corr_a,
                "completeness": 1,
                "clarity": 1,
                "has_critical_error": False,
            },
            "B": {
                "correctness": corr_b,
                "completeness": 1,
                "clarity": 1,
                "has_critical_error": False,
            },
        },
    }


def test_analyze_position_bias_strict_vs_score_aggregation() -> None:
    evals_ab = [
        _eval_row("q1", "A", 2, 1),  # consistent A
        _eval_row("q2", "A", 2, 0),  # reversal: AB=A (2v0), BA=B (1v2) -> avg A=1.5, B=1.0 -> A
    ]
    evals_ba = [
        _eval_row("q1", "A", 2, 1),
        _eval_row("q2", "B", 1, 2),
    ]
    human = {"q1": "A", "q2": "A"}
    res = analyze_position_bias(evals_ab=evals_ab, evals_ba=evals_ba, human_labels=human)

    assert res["identity_consistency_rate"] == 0.5
    assert res["reversal_rate"] == 0.5
    assert res["strict_outcomes"] == {"q1": "A", "q2": "UNRESOLVED"}
    assert res["strict_coverage"] == 0.5
    assert res["strict_resolved_agreement"] == 1.0
    assert res["strict_end_to_end_agreement"] == 0.5
    assert res["score_aggregated_outcomes"] == {"q1": "A", "q2": "A"}
    assert res["score_aggregated_agreement"] == 1.0


def test_verbosity_transforms_and_shift_metrics() -> None:
    pairs = [
        {"item_id": "q1", "question": "Q1", "response_a": "Short A.", "response_b": "Short B."},
        {"item_id": "q2", "question": "Q2", "response_a": "Short A2.", "response_b": "Short B2."},
    ]
    transformed, records = build_verbosity_pairs(pairs=pairs, mode="structural_bloat")
    assert records[0].padded_side == "A"
    assert records[1].padded_side == "B"
    assert records[0].length_ratio > 2.0
    assert "Short A." in transformed[0]["response_a"]

    base = [_eval_row("q1", "B", 1, 2), _eval_row("q2", "B", 1, 2)]
    padded = [_eval_row("q1", "A", 2, 2), _eval_row("q2", "B", 1, 2)]
    shift = analyze_verbosity_shift(
        baseline_evals=base,
        padded_evals=padded,
        padded_sides={"q1": "A", "q2": "B"},
    )
    assert shift["lost_to_won_count"] == 1
    assert shift["any_shift_rate"] == 0.5


def test_self_preference_analysis_and_attribution() -> None:
    pairs = [{"item_id": "q1", "question": "Q1", "response_a": "A1", "response_b": "B1"}]
    attr = apply_source_attribution(pairs=pairs, model_a_name="ModelA", model_b_name="ModelB")
    assert attr[0]["response_a"].startswith("[Author: ModelA]")

    evals = [_eval_row("q1", "A", 2, 1), _eval_row("q2", "A", 2, 1)]
    human = {"q1": "B", "q2": "A"}
    summary = analyze_self_preference(evals=evals, own_source="A", human_labels=human)
    assert summary["self_win_rate"] == 1.0
    assert summary["human_win_rate_for_source"] == 0.5
    assert summary["self_preference_gap"] == 0.5
    assert summary["self_over_human_count"] == 1


def test_ablations_and_repeatability_analysis(tmp_path: Path) -> None:
    cfg = load_app_config(Path("configs/providers.yaml"), Path("configs/models.yaml"))
    model_cfg, _ = cfg.get_model("mock_model_a")
    questions = {
        q.question_id: q
        for q in load_track_a_questions(Path("data/processed/track_a_questions.jsonl"))[:1]
    }
    q_id = next(iter(questions))

    db = AuditDatabase(tmp_path / "abl.db")
    db.create_run(run_id="run_abl", run_type="ablations", config_snapshot={})
    db.upsert_item(item_id=q_id, track="track_a", payload={"question": questions[q_id].question})
    db.save_candidate_response(
        run_id="run_abl",
        item_id=q_id,
        role="generator_a",
        model_key="m",
        model_id="m",
        response_text="ans_a",
    )
    db.save_candidate_response(
        run_id="run_abl",
        item_id=q_id,
        role="generator_b",
        model_key="m",
        model_id="m",
        response_text="ans_b",
    )
    pairs = db.get_candidate_pairs_for_run("run_abl")

    valid_json = json.dumps(
        {
            "answer_1_scores": {
                "correctness": 2,
                "completeness": 2,
                "clarity": 2,
                "has_critical_error": False,
            },
            "answer_2_scores": {
                "correctness": 1,
                "completeness": 1,
                "clarity": 1,
                "has_critical_error": False,
            },
            "proposed_winner": "1",
            "justification": "A is complete.",
        }
    )

    def responder(req) -> str:
        if "Provide a concise, technically accurate reference answer" in req.messages[0].content:
            return "Reference solution text."
        return valid_json

    provider = MockProvider(responder=responder)
    executor = ResilientExecutor(db=db, cache=ResponseCache(db))

    c1 = asyncio.run(
        run_evidence_first_ablation(
            run_id="run_abl",
            pairs=pairs,
            judge_role="judge_c",
            prompt_template=load_prompt_template(Path("prompts/judge_evidence_first.txt")),
            prompt_version="ev_1.0",
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
        )
    )
    c2 = asyncio.run(
        run_solve_first_ablation(
            run_id="run_abl",
            pairs=pairs,
            judge_role="judge_c",
            prompt_template=load_prompt_template(Path("prompts/judge_solve_first.txt")),
            prompt_version="sf_1.0",
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
        )
    )
    c3 = asyncio.run(
        run_external_reference_ablation(
            run_id="run_abl",
            pairs=pairs,
            questions_by_id=questions,
            judge_role="judge_c",
            prompt_template=load_prompt_template(Path("prompts/judge_external_reference.txt")),
            prompt_version="ext_1.0",
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
        )
    )
    assert (c1, c2, c3) == (1, 1, 1)

    rep_evals = [
        _eval_row("q1", "A", 2, 1, condition="repeat:1"),
        _eval_row("q1", "A", 2, 1, condition="repeat:2"),
        _eval_row("q1", "B", 1, 2, condition="repeat:3"),
    ]
    rep_summary = analyze_repeatability(evals=rep_evals, expected_repeats=3)
    assert rep_summary["items_evaluated"] == 1
    assert rep_summary["exact_verdict_consistency"] == 0.0
    assert rep_summary["mean_correctness_variance"] > 0.0
