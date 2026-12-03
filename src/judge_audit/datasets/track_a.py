"""Track A custom technical benchmark loader, validator, and leakage guard."""

from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from judge_audit.schemas import BlindQuestionItem, TrackACategory, TrackAQuestion


def to_blind_question(item: TrackAQuestion) -> BlindQuestionItem:
    """Return a leakage-safe view without reference answers or expected points."""
    return BlindQuestionItem(
        question_id=item.question_id,
        question=item.question,
        category=item.category,
        difficulty=item.difficulty,
    )


def load_track_a_questions(path: Path) -> list[TrackAQuestion]:
    """Load and validate Track A questions from a JSONL file."""
    if not path.exists():
        raise FileNotFoundError(f"Track A dataset not found: {path}")

    items: list[TrackAQuestion] = []
    seen_ids: dict[str, int] = {}

    with path.open("r", encoding="utf-8") as handle:
        for line_num, raw_line in enumerate(handle, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue

            try:
                question = TrackAQuestion.model_validate_json(stripped)
            except ValidationError as exc:
                raise ValueError(
                    f"Invalid Track A record at {path}:{line_num}: {exc}"
                ) from exc

            if question.question_id in seen_ids:
                first_line = seen_ids[question.question_id]
                raise ValueError(
                    f"Duplicate question_id '{question.question_id}' at "
                    f"{path}:{line_num} (first seen at line {first_line})"
                )

            seen_ids[question.question_id] = line_num
            items.append(question)

    return items


def validate_category_balance(
    items: list[TrackAQuestion],
    expected_per_category: int = 25,
) -> dict[TrackACategory, int]:
    """Verify every Track A category has the exact expected question count."""
    counts = Counter(item.category for item in items)
    result = {category: counts.get(category, 0) for category in TrackACategory}

    mismatches = {
        category.value: count
        for category, count in result.items()
        if count != expected_per_category
    }
    if mismatches:
        raise ValueError(
            f"Track A category imbalance (expected {expected_per_category} each): {mismatches}"
        )

    return result

