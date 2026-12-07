"""Unit and integration tests for Typer-free, FastAPI-free application services."""

import asyncio
from pathlib import Path

import pytest

from judge_audit.application.analytics import analyze_run
from judge_audit.application.annotations import (
    build_blind_pair_for_item,
    get_annotation_queue_summary,
    submit_blind_grades,
)
from judge_audit.application.dashboard import get_dashboard_summary
from judge_audit.application.datasets import (
    get_track_a_page,
    list_builtin_datasets,
    validate_jsonl_lines,
)
from judge_audit.application.evaluations import get_evaluation_detail
from judge_audit.application.experiments import run_generation
from judge_audit.application.models import list_models_and_roles, run_preflight
from judge_audit.application.playground import compare_models_in_playground
from judge_audit.application.runs import get_run_detail, list_runs
from judge_audit.application.runtime import DEFAULT_MODELS, DEFAULT_PROVIDERS, DEFAULT_TRACK_A
from judge_audit.evaluation.rubric import CriterionScores
from judge_audit.infrastructure.db import AuditDatabase


def test_models_registry_never_exposes_secret_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "super-secret-groq-key-123")
    registry = list_models_and_roles(
        providers_path=DEFAULT_PROVIDERS,
        models_path=DEFAULT_MODELS,
    )
    assert registry["providers"]["groq"]["credential_configured"] is True
    assert "super-secret-groq-key-123" not in str(registry)

    preflight = asyncio.run(
        run_preflight(
            providers_path=DEFAULT_PROVIDERS,
            models_path=DEFAULT_MODELS,
            role="judge_c",
            use_mock=True,
        )
    )
    assert len(preflight) == 1
    assert preflight[0]["schema_ok"] is True


def test_dataset_services_pagination_and_upload_validation() -> None:
    builtins = list_builtin_datasets(
        track_a_path=DEFAULT_TRACK_A,
        track_b_path=Path("data/processed/track_b_sample.jsonl"),
    )
    assert len(builtins) == 2

    page, total = get_track_a_page(track_a_path=DEFAULT_TRACK_A, limit=5)
    assert len(page) == 5
    assert total >= 8

    res = validate_jsonl_lines('{"bad": 1}\n')
    assert res["valid_count"] == 0
    assert res["error_count"] == 1
    assert res["errors"][0]["line"] == 1


def test_application_services_end_to_end(tmp_path: Path) -> None:
    db_path = tmp_path / "app.db"
    counts = asyncio.run(
        run_generation(
            run_id="r_app",
            track_a_path=DEFAULT_TRACK_A,
            db_path=db_path,
            providers_path=DEFAULT_PROVIDERS,
            models_path=DEFAULT_MODELS,
            limit=2,
            use_mock=True,
        )
    )
    assert counts == {"generator_a": 2, "generator_b": 2}

    db = AuditDatabase(db_path)
    dash = get_dashboard_summary(db=db)
    assert dash["total_runs"] == 1
    assert dash["total_candidates"] == 4

    runs = list_runs(db=db)
    assert len(runs) == 1
    detail = get_run_detail(db=db, run_id="r_app")
    assert detail is not None
    assert detail["candidate_pair_count"] == 2

    queue = get_annotation_queue_summary(db=db, run_id="r_app")
    assert len(queue["ungraded_item_ids"]) == 2
    first_item = queue["ungraded_item_ids"][0]
    blind = build_blind_pair_for_item(db=db, run_id="r_app", item_id=first_item)
    winner = submit_blind_grades(
        db=db,
        item_id=blind.item_id,
        question_text=blind.question_text,
        option_1_text=blind.option_1_text,
        option_2_text=blind.option_2_text,
        presentation_order=blind.presentation_order,
        identity_mapping=blind.identity_mapping,
        scores_opt1=CriterionScores(correctness=2, completeness=2, clarity=2),
        scores_opt2=CriterionScores(correctness=1, completeness=1, clarity=1),
        justification="Option 1 is complete.",
        is_regrade=False,
    )
    assert winner in {"A", "B"}

    db.save_judge_evaluation(
        run_id="r_app",
        item_id=first_item,
        judge_role="judge_c",
        condition="baseline",
        presentation_order="AB",
        raw_output="{}",
        raw_json_valid=True,
        pydantic_valid=True,
        repair_attempted=False,
        repair_succeeded=False,
        scores_payload=None,
        proposed_winner="A",
        derived_winner="A",
    )
    ev_detail = get_evaluation_detail(db=db, evaluation_id=1)
    assert ev_detail is not None
    assert ev_detail["item_id"] == first_item
    assert ev_detail["human_annotation"] is not None

    analytics = analyze_run(db_path=db_path, run_id="r_app", role="judge_c")
    assert analytics["agreement_track_a"] is not None

    pg = asyncio.run(
        compare_models_in_playground(
            prompt="What is WAL?",
            model_key_a="mock_model_a",
            model_key_b="mock_model_a",
            providers_path=DEFAULT_PROVIDERS,
            models_path=DEFAULT_MODELS,
            use_mock=True,
        )
    )
    assert pg["side_a"]["text"] is not None
    assert pg["side_b"]["text"] is not None
