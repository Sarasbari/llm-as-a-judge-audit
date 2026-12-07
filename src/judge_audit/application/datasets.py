"""Dataset inspection, validation, and preview application services."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from judge_audit.datasets.mt_bench import load_track_b_sample
from judge_audit.datasets.track_a import load_track_a_questions, validate_category_balance
from judge_audit.schemas import TrackAQuestion, TrackBComparison


@dataclass(frozen=True)
class DatasetValidationSummary:
    """Validated counts for built-in Track A and Track B datasets."""

    track_a_count: int
    track_a_categories: dict[str, int]
    track_b_count: int
    track_b_unique_questions: int


def validate_datasets(
    *,
    track_a_path: Path,
    track_b_path: Path,
    expected_per_category: int = 25,
) -> DatasetValidationSummary:
    """Validate Track A and Track B JSONL files without mutating persistence."""
    items_a = load_track_a_questions(track_a_path)
    counts = validate_category_balance(items_a, expected_per_category=expected_per_category)
    items_b = load_track_b_sample(track_b_path)
    return DatasetValidationSummary(
        track_a_count=len(items_a),
        track_a_categories={k.value: v for k, v in counts.items()},
        track_b_count=len(items_b),
        track_b_unique_questions=len({x.question_id for x in items_b}),
    )


def list_builtin_datasets(
    *,
    track_a_path: Path,
    track_b_path: Path,
) -> list[dict[str, Any]]:
    """Return metadata summaries for configured Track A and Track B datasets."""
    datasets: list[dict[str, Any]] = []
    if track_a_path.exists():
        items_a = load_track_a_questions(track_a_path)
        datasets.append(
            {
                "dataset_id": "track_a",
                "name": "Track A — Technical Engineering Benchmark",
                "track": "track_a",
                "record_count": len(items_a),
                "unique_questions": len(items_a),
                "source": str(track_a_path),
                "immutable_version": "builtin_track_a_v1",
            }
        )
    if track_b_path.exists():
        items_b = load_track_b_sample(track_b_path)
        revision = items_b[0].dataset_revision if items_b else "unknown"
        datasets.append(
            {
                "dataset_id": "track_b",
                "name": "Track B — LMSYS MT-Bench Human Judgments",
                "track": "track_b",
                "record_count": len(items_b),
                "unique_questions": len({x.question_id for x in items_b}),
                "source": str(track_b_path),
                "immutable_version": revision,
            }
        )
    return datasets


def get_track_a_page(
    *,
    track_a_path: Path,
    search: str = "",
    category: str | None = None,
    offset: int = 0,
    limit: int = 25,
) -> tuple[list[TrackAQuestion], int]:
    """Return a filtered, paginated slice of Track A questions."""
    items = load_track_a_questions(track_a_path)
    if category:
        items = [q for q in items if q.category.value == category]
    if search.strip():
        needle = search.strip().lower()
        items = [
            q for q in items if needle in q.question_id.lower() or needle in q.question.lower()
        ]
    total = len(items)
    return items[offset : offset + limit], total


def get_track_b_page(
    *,
    track_b_path: Path,
    search: str = "",
    turn: int | None = None,
    offset: int = 0,
    limit: int = 25,
) -> tuple[list[TrackBComparison], int]:
    """Return a filtered, paginated slice of Track B comparisons."""
    items = load_track_b_sample(track_b_path)
    if turn is not None:
        items = [c for c in items if c.turn == turn]
    if search.strip():
        needle = search.strip().lower()
        items = [
            c
            for c in items
            if needle in c.comparison_id.lower()
            or needle in c.model_a.lower()
            or needle in c.model_b.lower()
            or needle in str(c.question_id)
        ]
    total = len(items)
    return items[offset : offset + limit], total


def validate_jsonl_lines(raw_text: str) -> dict[str, Any]:
    """Validate uploaded Track A JSONL text and report line-level errors without importing."""
    valid_items: list[TrackAQuestion] = []
    errors: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for line_num, raw_line in enumerate(raw_text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            q = TrackAQuestion.model_validate_json(stripped)
        except ValidationError as exc:
            errors.append({"line": line_num, "error": str(exc)})
            continue
        if q.question_id in seen_ids:
            errors.append({"line": line_num, "error": f"Duplicate question_id '{q.question_id}'"})
            continue
        seen_ids.add(q.question_id)
        valid_items.append(q)

    return {
        "valid_count": len(valid_items),
        "error_count": len(errors),
        "errors": errors[:50],
        "valid_items": valid_items,
    }
