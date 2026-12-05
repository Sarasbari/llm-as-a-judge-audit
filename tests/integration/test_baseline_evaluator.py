"""Integration tests for candidate generation, baseline judging, repair, and resume."""

import asyncio
import json
from pathlib import Path

from judge_audit.config import load_app_config
from judge_audit.datasets.track_a import load_track_a_questions, to_blind_question
from judge_audit.evaluation.generator import generate_candidates_for_run
from judge_audit.evaluation.judge import (
    load_prompt_template,
    run_judge_batch,
    summarize_judge_reliability,
)
from judge_audit.infrastructure.cache import ResponseCache
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.providers import MockProvider


def _valid_judge_json(*, c1: int, c2: int, proposed: str) -> str:
    return json.dumps(
        {
            "answer_1_scores": {
                "correctness": c1,
                "completeness": 2,
                "clarity": 2,
                "has_critical_error": False,
            },
            "answer_2_scores": {
                "correctness": c2,
                "completeness": 1,
                "clarity": 1,
                "has_critical_error": False,
            },
            "proposed_winner": proposed,
            "justification": "Based on technical correctness.",
        }
    )


def test_generation_and_resume(tmp_path: Path) -> None:
    cfg = load_app_config(Path("configs/providers.yaml"), Path("configs/models.yaml"))
    model_cfg, _ = cfg.get_model("mock_model_a")
    questions = [
        to_blind_question(q)
        for q in load_track_a_questions(Path("data/processed/track_a_questions.jsonl"))[:2]
    ]

    db = AuditDatabase(tmp_path / "gen.db")
    db.create_run(run_id="run_gen", run_type="generate", config_snapshot={})
    executor = ResilientExecutor(db=db, cache=ResponseCache(db))
    prov_a = MockProvider(responder=lambda req: f"A:{req.messages[-1].content[:10]}")
    prov_b = MockProvider(responder=lambda req: f"B:{req.messages[-1].content[:10]}")

    count_a = asyncio.run(
        generate_candidates_for_run(
            run_id="run_gen",
            questions=questions,
            role="generator_a",
            model_key="mock_model_a",
            model_cfg=model_cfg,
            provider=prov_a,
            db=db,
            executor=executor,
        )
    )
    count_b = asyncio.run(
        generate_candidates_for_run(
            run_id="run_gen",
            questions=questions,
            role="generator_b",
            model_key="mock_model_a",
            model_cfg=model_cfg,
            provider=prov_b,
            db=db,
            executor=executor,
        )
    )
    assert count_a == 2
    assert count_b == 2
    assert len(db.get_candidate_pairs_for_run("run_gen")) == 2

    # Resume should skip all 2 already-generated items
    resumed_a = asyncio.run(
        generate_candidates_for_run(
            run_id="run_gen",
            questions=questions,
            role="generator_a",
            model_key="mock_model_a",
            model_cfg=model_cfg,
            provider=prov_a,
            db=db,
            executor=executor,
        )
    )
    assert resumed_a == 0
    assert len(prov_a.calls) == 2


def test_judge_contradiction_override_repair_and_unrecoverable(tmp_path: Path) -> None:
    cfg = load_app_config(Path("configs/providers.yaml"), Path("configs/models.yaml"))
    model_cfg, _ = cfg.get_model("mock_model_a")
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))

    db = AuditDatabase(tmp_path / "judge.db")
    db.create_run(run_id="run_j", run_type="baseline", config_snapshot={})
    for idx in range(1, 4):
        db.upsert_item(item_id=f"q{idx}", track="track_a", payload={"question": f"Q{idx}"})
        db.save_candidate_response(
            run_id="run_j",
            item_id=f"q{idx}",
            role="generator_a",
            model_key="m",
            model_id="m",
            response_text="ans_a",
        )
        db.save_candidate_response(
            run_id="run_j",
            item_id=f"q{idx}",
            role="generator_b",
            model_key="m",
            model_id="m",
            response_text="ans_b",
        )

    pairs = db.get_candidate_pairs_for_run("run_j")

    # 1: valid JSON with contradictory proposed_winner ("2" even though Answer 1 has c1=2 > c2=0)
    # 2: invalid JSON -> repair succeeds
    # 3: invalid JSON -> repair also fails -> derived_winner=None
    scripted = iter(
        [
            _valid_judge_json(c1=2, c2=0, proposed="2"),
            "NOT VALID JSON",
            _valid_judge_json(c1=1, c2=2, proposed="2"),
            "STILL BROKEN",
            "STILL BROKEN AFTER REPAIR",
        ]
    )
    provider = MockProvider(responder=lambda _: next(scripted))
    executor = ResilientExecutor(db=db, cache=ResponseCache(db))

    count = asyncio.run(
        run_judge_batch(
            run_id="run_j",
            pairs=pairs,
            presentation_order=("A", "B"),
            judge_role="judge_c",
            condition="baseline",
            prompt_template=template,
            prompt_version="baseline_1.0",
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
            bypass_cache=True,
        )
    )
    assert count == 3

    evals = db.get_judge_evaluations(run_id="run_j", judge_role="judge_c")
    assert len(evals) == 3

    # q1: derived_winner overrides contradictory proposed_winner ("2" -> "B", derived -> "A")
    assert evals[0]["derived_winner"] == "A"
    assert evals[0]["proposed_winner"] == "B"
    assert evals[0]["raw_json_valid"] is True

    # q2: repaired, but still recorded as first-pass failure!
    assert evals[1]["raw_json_valid"] is False
    assert evals[1]["repair_attempted"] is True
    assert evals[1]["repair_succeeded"] is True
    assert evals[1]["derived_winner"] == "B"

    # q3: unrecoverable invalid JSON preserved cleanly
    assert evals[2]["raw_output"] == "STILL BROKEN"
    assert evals[2]["repair_attempted"] is True
    assert evals[2]["repair_succeeded"] is False
    assert evals[2]["derived_winner"] is None

    summary = summarize_judge_reliability(evals)
    assert summary["first_pass_valid_rate"] == 1 / 3
    assert summary["repair_attempt_rate"] == 2 / 3
    assert summary["repair_success_rate"] == 0.5

