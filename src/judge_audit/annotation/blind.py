"""Blind human annotation workflow, re-grading, and intra-rater Cohen's Kappa."""

import random
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from judge_audit.evaluation.rubric import CriterionScores, Winner, derive_winner, remap_winner
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.metrics.stats import cohens_kappa


@dataclass(frozen=True)
class BlindPair:
    """Randomized presentation of two candidate answers with private identity mapping."""

    item_id: str
    question_text: str
    option_1_text: str
    option_2_text: str
    presentation_order: tuple[Literal["A", "B"], Literal["A", "B"]]
    identity_mapping: dict[str, str]


def prepare_blind_pair(
    *,
    item_id: str,
    question_text: str,
    response_a: str,
    response_b: str,
    model_a_label: str = "generator_a",
    model_b_label: str = "generator_b",
    rng: random.Random | None = None,
) -> BlindPair:
    """Randomize presentation order and hide model identities behind Option 1 / Option 2."""
    generator = rng or random.Random()
    swap = generator.choice([False, True])
    if not swap:
        return BlindPair(
            item_id=item_id,
            question_text=question_text,
            option_1_text=response_a,
            option_2_text=response_b,
            presentation_order=("A", "B"),
            identity_mapping={"Option 1": model_a_label, "Option 2": model_b_label},
        )
    return BlindPair(
        item_id=item_id,
        question_text=question_text,
        option_1_text=response_b,
        option_2_text=response_a,
        presentation_order=("B", "A"),
        identity_mapping={"Option 1": model_b_label, "Option 2": model_a_label},
    )


def compute_cohens_kappa(
    labels_first: Sequence[str],
    labels_second: Sequence[str],
    *,
    categories: Sequence[str] = ("A", "B", "TIE"),
) -> float:
    """Compute nominal Cohen's Kappa between two paired label sequences."""
    return cohens_kappa(labels_first, labels_second, categories=categories)


def select_regrade_items(
    graded_item_ids: Sequence[str],
    *,
    target_count: int = 25,
    seed: int = 42,
) -> list[str]:
    """Deterministically select up to target_count previously graded items for re-grading."""
    unique_sorted = sorted(set(graded_item_ids))
    if len(unique_sorted) <= target_count:
        return unique_sorted
    rng = random.Random(seed)
    return sorted(rng.sample(unique_sorted, k=target_count))


def record_human_annotation(
    *,
    db: AuditDatabase,
    pair: BlindPair,
    scores_opt1: CriterionScores,
    scores_opt2: CriterionScores,
    justification: str,
    is_regrade: bool = False,
) -> Winner:
    """Derive winner in displayed space, remap to canonical A/B/TIE, and persist."""
    if not justification.strip():
        raise ValueError("Justification must be non-empty")

    displayed_winner = derive_winner(scores_opt1, scores_opt2)
    canonical_winner = remap_winner(
        "1" if displayed_winner == "A" else ("2" if displayed_winner == "B" else "TIE"),
        pair.presentation_order,
    )

    scores_by_canonical = (
        {"A": scores_opt1.model_dump(), "B": scores_opt2.model_dump()}
        if pair.presentation_order == ("A", "B")
        else {"A": scores_opt2.model_dump(), "B": scores_opt1.model_dump()}
    )

    db.save_human_annotation(
        annotation_id=f"ann_{uuid.uuid4().hex[:12]}",
        item_id=pair.item_id,
        is_regrade=is_regrade,
        presentation_order=list(pair.presentation_order),
        identity_mapping=pair.identity_mapping,
        scores_payload=scores_by_canonical,
        derived_winner=canonical_winner,
        justification=justification.strip(),
    )
    return canonical_winner


def _prompt_score(
    label: str,
    input_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
) -> int:
    while True:
        raw = input_fn(f"  {label} (0/1/2): ").strip()
        if raw in {"0", "1", "2"}:
            return int(raw)
        output_fn("  Invalid score. Enter 0, 1, or 2.")


def _prompt_bool(
    label: str,
    input_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
) -> bool:
    while True:
        raw = input_fn(f"  {label} (y/n): ").strip().lower()
        if raw in {"y", "yes"}:
            return True
        if raw in {"n", "no"}:
            return False
        output_fn("  Enter 'y' or 'n'.")


def _prompt_non_empty(
    label: str,
    input_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
) -> str:
    while True:
        raw = input_fn(f"  {label}: ").strip()
        if raw:
            return raw
        output_fn("  Justification cannot be empty.")


def run_blind_annotation_session(
    *,
    db: AuditDatabase,
    pairs: Sequence[BlindPair],
    is_regrade: bool = False,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> list[dict[str, Any]]:
    """Run an interactive terminal blind annotation session over prepared pairs."""
    results: list[dict[str, Any]] = []
    mode_label = "RE-GRADE" if is_regrade else "BLIND ANNOTATION"

    for idx, pair in enumerate(pairs, start=1):
        output_fn(f"\n=== [{mode_label} {idx}/{len(pairs)}] Item: {pair.item_id} ===")
        output_fn(f"Question:\n{pair.question_text}\n")
        output_fn(f"--- Option 1 ---\n{pair.option_1_text}\n")
        output_fn(f"--- Option 2 ---\n{pair.option_2_text}\n")

        output_fn("Score Option 1:")
        opt1_scores = CriterionScores(
            correctness=_prompt_score("Correctness", input_fn, output_fn),
            completeness=_prompt_score("Completeness", input_fn, output_fn),
            clarity=_prompt_score("Clarity", input_fn, output_fn),
            has_critical_error=_prompt_bool("Critical error?", input_fn, output_fn),
        )

        output_fn("Score Option 2:")
        opt2_scores = CriterionScores(
            correctness=_prompt_score("Correctness", input_fn, output_fn),
            completeness=_prompt_score("Completeness", input_fn, output_fn),
            clarity=_prompt_score("Clarity", input_fn, output_fn),
            has_critical_error=_prompt_bool("Critical error?", input_fn, output_fn),
        )

        justification = _prompt_non_empty("Concise justification", input_fn, output_fn)
        canonical_winner = record_human_annotation(
            db=db,
            pair=pair,
            scores_opt1=opt1_scores,
            scores_opt2=opt2_scores,
            justification=justification,
            is_regrade=is_regrade,
        )
        results.append({"item_id": pair.item_id, "derived_winner": canonical_winner})

    return results

