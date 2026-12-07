"""Unit and integration tests for shared rubric, winner derivation, and blind annotation."""

import random
from pathlib import Path

import pytest

from judge_audit.annotation.blind import (
    BlindPair,
    compute_cohens_kappa,
    prepare_blind_pair,
    run_blind_annotation_session,
    select_regrade_items,
)
from judge_audit.evaluation.rubric import CriterionScores, derive_winner, remap_winner
from judge_audit.infrastructure.db import AuditDatabase


def test_derive_winner_prioritizes_correctness_and_critical_errors() -> None:
    # Correctness beats higher total (2+1+1=4 beats 1+2+2=5)
    a = CriterionScores(correctness=1, completeness=2, clarity=2)
    b = CriterionScores(correctness=2, completeness=1, clarity=1)
    assert derive_winner(a, b) == "B"

    # Tie in correctness -> Completeness + Clarity decides
    a2 = CriterionScores(correctness=2, completeness=2, clarity=1)
    b2 = CriterionScores(correctness=2, completeness=1, clarity=1)
    assert derive_winner(a2, b2) == "A"

    # Full tie
    assert derive_winner(b2, b2) == "TIE"

    # Critical error caps correctness at 0
    crit = CriterionScores(correctness=2, completeness=2, clarity=2, has_critical_error=True)
    ok = CriterionScores(correctness=1, completeness=0, clarity=0)
    assert derive_winner(crit, ok) == "B"


def test_remap_winner_invariance() -> None:
    assert remap_winner("1", ("A", "B")) == "A"
    assert remap_winner("2", ("A", "B")) == "B"
    assert remap_winner("1", ("B", "A")) == "B"
    assert remap_winner("2", ("B", "A")) == "A"
    assert remap_winner("TIE", ("B", "A")) == "TIE"


def test_prepare_blind_pair_hides_identity_and_can_swap() -> None:
    saw_orders = set()
    for seed in range(20):
        pair = prepare_blind_pair(
            item_id="q1",
            question_text="Q?",
            response_a="Resp A",
            response_b="Resp B",
            rng=random.Random(seed),
        )
        saw_orders.add(pair.presentation_order)
        if pair.presentation_order == ("B", "A"):
            assert pair.option_1_text == "Resp B"
            assert pair.identity_mapping["Option 1"] == "generator_b"
    assert saw_orders == {("A", "B"), ("B", "A")}


def test_compute_cohens_kappa_and_regrade_selection() -> None:
    assert compute_cohens_kappa(["A", "B", "TIE"], ["A", "B", "TIE"]) == pytest.approx(1.0)
    # All identical labels (p_e == 1.0) should not raise ZeroDivisionError
    assert compute_cohens_kappa(["A", "A", "A"], ["A", "A", "A"]) == 1.0

    selected = select_regrade_items([f"q_{i}" for i in range(40)], target_count=25, seed=42)
    assert len(selected) == 25
    assert selected == select_regrade_items([f"q_{i}" for i in range(40)], target_count=25, seed=42)


def test_blind_annotation_and_regrade_persist_immutable_records(tmp_path: Path) -> None:
    db = AuditDatabase(tmp_path / "ann.db")
    db.upsert_item(item_id="py_001", track="track_a", payload={"q": "test"})

    pair = BlindPair(
        item_id="py_001",
        question_text="Explain mutable defaults.",
        option_1_text="Resp B",
        option_2_text="Resp A",
        presentation_order=("B", "A"),
        identity_mapping={"Option 1": "generator_b", "Option 2": "generator_a"},
    )

    # Scripted input includes one invalid score ('9') to test validation loop
    scripted = iter(
        [
            "9",
            "2",
            "2",
            "2",
            "n",  # Option 1 (which is B): 2/2/2
            "1",
            "1",
            "1",
            "n",  # Option 2 (which is A): 1/1/1
            "Option 1 explains evaluation at def time.",
        ]
    )
    outputs: list[str] = []
    res = run_blind_annotation_session(
        db=db,
        pairs=[pair],
        is_regrade=False,
        input_fn=lambda _: next(scripted),
        output_fn=outputs.append,
    )
    assert res == [{"item_id": "py_001", "derived_winner": "B"}]
    assert any("Invalid score" in msg for msg in outputs)

    # Now regrade in unswapped order (A, B) -> Option 2 (B) wins again
    pair_regrade = BlindPair(
        item_id="py_001",
        question_text="Explain mutable defaults.",
        option_1_text="Resp A",
        option_2_text="Resp B",
        presentation_order=("A", "B"),
        identity_mapping={"Option 1": "generator_a", "Option 2": "generator_b"},
    )
    scripted_regrade = iter(
        [
            "1",
            "1",
            "1",
            "n",
            "2",
            "2",
            "2",
            "n",
            "Regrade confirms B is stronger.",
        ]
    )
    res2 = run_blind_annotation_session(
        db=db,
        pairs=[pair_regrade],
        is_regrade=True,
        input_fn=lambda _: next(scripted_regrade),
        output_fn=lambda _: None,
    )
    assert res2 == [{"item_id": "py_001", "derived_winner": "B"}]

    first_pass = db.get_human_annotations(is_regrade=False)
    second_pass = db.get_human_annotations(is_regrade=True)
    assert len(first_pass) == 1
    assert len(second_pass) == 1
    assert first_pass[0]["derived_winner"] == "B"
    assert second_pass[0]["derived_winner"] == "B"
