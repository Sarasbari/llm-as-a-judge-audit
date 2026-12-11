"""Unit tests for Track A and Track B dataset schemas, loaders, and samplers."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from judge_audit.datasets.mt_bench import (
    compute_track_b_agreement,
    load_track_b_sample,
    normalize_mt_bench_row,
    stratified_sample_comparisons,
    track_b_to_judge_pair,
)
from judge_audit.datasets.track_a import (
    load_track_a_questions,
    to_blind_question,
    validate_category_balance,
)
from judge_audit.schemas import TrackACategory, TrackAQuestion, TrackBComparison


def _make_track_a_dict(question_id: str, category: str = "python_debugging") -> dict:
    return {
        "schema_version": "1.0",
        "question_id": question_id,
        "question": "Explain Python GIL.",
        "category": category,
        "difficulty": "medium",
        "expected_answer_points": ["Mutex protecting Python object access in CPython"],
        "critical_errors": ["Claiming GIL prevents multiprocessing"],
        "reference_answer": "The GIL serializes bytecode execution in a single CPython process.",
        "source_provenance": "unit_test",
    }


def _make_mt_bench_raw(question_id: int, turn: int, winner: str = "model_a") -> dict:
    conv_a = [
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "Hi there!"},
    ]
    conv_b = [
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "Greetings."},
    ]
    if turn == 2:
        conv_a.extend(
            [{"role": "user", "content": "Follow up"}, {"role": "assistant", "content": "A2"}]
        )
        conv_b.extend(
            [{"role": "user", "content": "Follow up"}, {"role": "assistant", "content": "B2"}]
        )
    return {
        "question_id": question_id,
        "model_a": "gpt-4",
        "model_b": "claude-v1",
        "winner": winner,
        "judge": "human_1",
        "conversation_a": conv_a,
        "conversation_b": conv_b,
        "turn": turn,
    }


def test_track_a_rejects_empty_expected_points_and_extra_fields() -> None:
    bad_points = _make_track_a_dict("q1")
    bad_points["expected_answer_points"] = []
    with pytest.raises(ValidationError):
        TrackAQuestion.model_validate(bad_points)

    extra_field = _make_track_a_dict("q1")
    extra_field["unexpected_key"] = 123
    with pytest.raises(ValidationError):
        TrackAQuestion.model_validate(extra_field)


def test_to_blind_question_strips_reference_fields() -> None:
    full = TrackAQuestion.model_validate(_make_track_a_dict("q1"))
    blind = to_blind_question(full)

    assert blind.question_id == "q1"
    assert blind.question == full.question
    assert not hasattr(blind, "expected_answer_points")
    assert not hasattr(blind, "critical_errors")
    assert not hasattr(blind, "reference_answer")


def test_load_track_a_questions_rejects_duplicates_and_bad_lines(tmp_path: Path) -> None:
    jsonl = tmp_path / "dup.jsonl"
    row1 = json.dumps(_make_track_a_dict("q1"))
    jsonl.write_text(f"{row1}\n{row1}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Duplicate question_id 'q1'"):
        load_track_a_questions(jsonl)

    bad_jsonl = tmp_path / "bad.jsonl"
    bad_jsonl.write_text(f'{row1}\n{{"question_id": "q2"}}\n', encoding="utf-8")
    with pytest.raises(ValueError, match=":2:"):
        load_track_a_questions(bad_jsonl)


def test_validate_category_balance() -> None:
    items = [
        TrackAQuestion.model_validate(_make_track_a_dict(f"q_{cat.value}", cat.value))
        for cat in TrackACategory
    ]
    counts = validate_category_balance(items, expected_per_category=1)
    assert all(count == 1 for count in counts.values())

    with pytest.raises(ValueError, match="category imbalance"):
        validate_category_balance(items[:-1], expected_per_category=1)


def test_normalize_mt_bench_row_preserves_multiturn_and_provenance() -> None:
    raw = _make_mt_bench_raw(question_id=81, turn=2, winner="tie")
    item = normalize_mt_bench_row(raw, row_index=5, dataset_revision="abc123")

    assert item.comparison_id == "mtb_q81_t2_5"
    assert item.question_id == 81
    assert item.turn == 2
    assert len(item.conversation_a) == 4
    assert item.dataset_revision == "abc123"
    assert item.license == "cc-by-4.0"


def test_stratified_sample_is_deterministic_and_stratified() -> None:
    items: list[TrackBComparison] = []
    for idx in range(40):
        turn = 1 if idx < 20 else 2
        items.append(
            normalize_mt_bench_row(
                _make_mt_bench_raw(question_id=100 + (idx % 10), turn=turn),
                row_index=idx,
                dataset_revision="rev1",
            )
        )

    sample_a = stratified_sample_comparisons(items, target_size=10, seed=42)
    sample_b = stratified_sample_comparisons(items, target_size=10, seed=42)

    assert [x.comparison_id for x in sample_a] == [x.comparison_id for x in sample_b]
    assert len(sample_a) == 10
    assert sum(1 for x in sample_a if x.turn == 1) == 5
    assert sum(1 for x in sample_a if x.turn == 2) == 5


def test_load_track_b_sample_rejects_duplicate_ids(tmp_path: Path) -> None:
    item = normalize_mt_bench_row(
        _make_mt_bench_raw(question_id=1, turn=1),
        row_index=0,
        dataset_revision="rev1",
    )
    jsonl = tmp_path / "dup_b.jsonl"
    line = item.model_dump_json()
    jsonl.write_text(f"{line}\n{line}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Duplicate comparison_id"):
        load_track_b_sample(jsonl)


def test_track_b_pair_projection_strips_labels_and_computes_cluster_ci() -> None:
    item_t1 = normalize_mt_bench_row(
        _make_mt_bench_raw(question_id=10, turn=1, winner="model_a"),
        row_index=0,
        dataset_revision="rev1",
    )
    item_t2 = normalize_mt_bench_row(
        _make_mt_bench_raw(question_id=10, turn=2, winner="model_b"),
        row_index=1,
        dataset_revision="rev1",
    )

    pair_t1 = track_b_to_judge_pair(item_t1)
    pair_t2 = track_b_to_judge_pair(item_t2)
    assert set(pair_t1.keys()) == {"item_id", "question", "response_a", "response_b"}
    assert "Turn 2:" not in pair_t1["question"]
    assert "Turn 2:" in pair_t2["question"]
    assert "[Turn 2]" in pair_t2["response_a"]

    items_map = {
        item_t1.comparison_id: item_t1.model_dump(mode="json"),
        item_t2.comparison_id: item_t2.model_dump(mode="json"),
    }
    evals = [
        {
            "item_id": item_t1.comparison_id,
            "condition": "track_b_baseline",
            "derived_winner": "A",
        },
        {
            "item_id": item_t2.comparison_id,
            "condition": "track_b_baseline",
            "derived_winner": "B",
        },
    ]
    summary = compute_track_b_agreement(evals=evals, track_b_items=items_map, n_resamples=50)
    assert summary is not None
    assert summary["sample_size"] == 2
    assert summary["cluster_count"] == 1
    assert summary["raw_agreement"] == 1.0
    assert summary["cluster_bootstrap_ci95"] == [1.0, 1.0]
