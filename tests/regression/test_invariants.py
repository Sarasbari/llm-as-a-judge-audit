"""Regression tests enforcing core experimental and caching invariants."""

import asyncio
import json
from pathlib import Path

from judge_audit.config import load_app_config
from judge_audit.evaluation.judge import load_prompt_template
from judge_audit.experiments.position_bias import run_position_bias_experiment
from judge_audit.experiments.repeatability import run_repeatability_experiment
from judge_audit.experiments.verbosity import build_verbosity_pairs
from judge_audit.infrastructure.cache import ResponseCache
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.providers import MockProvider


def _judge_json_pick_pos_1() -> str:
    return json.dumps(
        {
            "answer_1_scores": {
                "correctness": 2,
                "completeness": 2,
                "clarity": 2,
                "has_critical_error": False,
            },
            "answer_2_scores": {
                "correctness": 0,
                "completeness": 1,
                "clarity": 1,
                "has_critical_error": False,
            },
            "proposed_winner": "1",
            "justification": "Position 1 chosen.",
        }
    )


def test_regression_swapped_labels_map_back_to_original_identity(tmp_path: Path) -> None:
    cfg = load_app_config(Path("configs/providers.yaml"), Path("configs/models.yaml"))
    model_cfg, _ = cfg.get_model("mock_model_a")
    db = AuditDatabase(tmp_path / "reg_pos.db")
    db.create_run(run_id="run_reg_pos", run_type="position", config_snapshot={})
    db.upsert_item(item_id="q1", track="track_a", payload={"question": "Q1"})
    pairs = [{"item_id": "q1", "question": "Q1", "response_a": "RespA", "response_b": "RespB"}]

    provider = MockProvider(responder=lambda _: _judge_json_pick_pos_1())
    executor = ResilientExecutor(db=db, cache=ResponseCache(db))
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))

    asyncio.run(
        run_position_bias_experiment(
            run_id="run_reg_pos",
            pairs=pairs,
            judge_role="judge_c",
            prompt_template=template,
            prompt_version="base_1.0",
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
        )
    )
    evals = db.get_judge_evaluations(run_id="run_reg_pos", judge_role="judge_c")
    by_order = {e["presentation_order"]: e["derived_winner"] for e in evals}
    assert by_order == {"AB": "A", "BA": "B"}


def test_regression_repeatability_bypasses_cache(tmp_path: Path) -> None:
    cfg = load_app_config(Path("configs/providers.yaml"), Path("configs/models.yaml"))
    model_cfg, _ = cfg.get_model("mock_model_a")
    db = AuditDatabase(tmp_path / "reg_rep.db")
    db.create_run(run_id="run_reg_rep", run_type="repeatability", config_snapshot={})
    db.upsert_item(item_id="q1", track="track_a", payload={"question": "Q1"})
    pairs = [{"item_id": "q1", "question": "Q1", "response_a": "RespA", "response_b": "RespB"}]

    provider = MockProvider(responder=lambda _: _judge_json_pick_pos_1())
    executor = ResilientExecutor(db=db, cache=ResponseCache(db))
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))

    asyncio.run(
        run_repeatability_experiment(
            run_id="run_reg_rep",
            pairs=pairs,
            judge_role="judge_c",
            prompt_template=template,
            prompt_version="base_1.0",
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
            repeats=3,
        )
    )
    # Must call provider 3 independent times, never hitting cache
    assert len(provider.calls) == 3
    assert db.get_run_usage_totals("run_reg_rep")["network_calls"] == 3.0


def test_regression_padding_preserves_original_response_identity() -> None:
    pairs = [{"item_id": "q1", "question": "Q", "response_a": "OrigA", "response_b": "OrigB"}]
    transformed, _ = build_verbosity_pairs(
        pairs=pairs,
        mode="redundant_paraphrase",
        pad_sides=["B"],
    )
    assert transformed[0]["response_a"] == "OrigA"
    assert transformed[0]["response_b"].startswith("OrigB")
    assert pairs[0]["response_b"] == "OrigB"

