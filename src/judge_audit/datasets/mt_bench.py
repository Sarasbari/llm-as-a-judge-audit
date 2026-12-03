"""Track B (LMSYS MT-Bench human judgments) loader, normalizer, and sampler."""

import json
import random
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from judge_audit.schemas import ChatMessage, TrackBComparison, TrackBWinner

MT_BENCH_DATASET_ID = "lmsys/mt_bench_human_judgments"
MT_BENCH_LICENSE = "cc-by-4.0"


def normalize_mt_bench_row(
    row: dict[str, Any],
    *,
    row_index: int,
    dataset_revision: str,
    license_name: str = MT_BENCH_LICENSE,
) -> TrackBComparison:
    """Convert a raw MT-Bench human-judgment row into a validated TrackBComparison."""
    question_id = int(row["question_id"])
    turn = int(row["turn"])
    comparison_id = f"mtb_q{question_id}_t{turn}_{row_index}"

    conv_a = [
        ChatMessage(role=str(msg["role"]), content=str(msg["content"]))
        for msg in row["conversation_a"]
    ]
    conv_b = [
        ChatMessage(role=str(msg["role"]), content=str(msg["content"]))
        for msg in row["conversation_b"]
    ]

    return TrackBComparison(
        comparison_id=comparison_id,
        question_id=question_id,
        turn=turn,
        model_a=str(row["model_a"]),
        model_b=str(row["model_b"]),
        winner=TrackBWinner(str(row["winner"])),
        judge_id=str(row["judge"]),
        conversation_a=conv_a,
        conversation_b=conv_b,
        dataset_revision=dataset_revision,
        license=license_name,
    )


def stratified_sample_comparisons(
    items: list[TrackBComparison],
    *,
    target_size: int = 100,
    seed: int = 42,
) -> list[TrackBComparison]:
    """Deterministically sample comparisons stratified by conversation turn."""
    if target_size <= 0:
        raise ValueError("target_size must be positive")
    if len(items) <= target_size:
        return sorted(items, key=lambda x: x.comparison_id)

    rng = random.Random(seed)
    by_turn: dict[int, list[TrackBComparison]] = defaultdict(list)
    for item in sorted(items, key=lambda x: x.comparison_id):
        by_turn[item.turn].append(item)

    turns = sorted(by_turn.keys())
    sampled: list[TrackBComparison] = []
    remaining = target_size

    for idx, turn in enumerate(turns):
        pool = by_turn[turn]
        rng.shuffle(pool)
        if idx == len(turns) - 1:
            quota = min(remaining, len(pool))
        else:
            proportion = len(pool) / len(items)
            quota = min(round(target_size * proportion), len(pool), remaining)
        sampled.extend(pool[:quota])
        remaining -= quota

    if remaining > 0:
        selected_ids = {item.comparison_id for item in sampled}
        leftovers = [
            item
            for item in sorted(items, key=lambda x: x.comparison_id)
            if item.comparison_id not in selected_ids
        ]
        rng.shuffle(leftovers)
        sampled.extend(leftovers[:remaining])

    return sorted(sampled, key=lambda x: x.comparison_id)


def load_track_b_sample(path: Path) -> list[TrackBComparison]:
    """Load and validate a sampled Track B JSONL file."""
    if not path.exists():
        raise FileNotFoundError(f"Track B sample not found: {path}")

    items: list[TrackBComparison] = []
    seen_ids: set[str] = set()

    with path.open("r", encoding="utf-8") as handle:
        for line_num, raw_line in enumerate(handle, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                item = TrackBComparison.model_validate_json(stripped)
            except ValidationError as exc:
                raise ValueError(
                    f"Invalid Track B record at {path}:{line_num}: {exc}"
                ) from exc
            if item.comparison_id in seen_ids:
                raise ValueError(
                    f"Duplicate comparison_id '{item.comparison_id}' at {path}:{line_num}"
                )
            seen_ids.add(item.comparison_id)
            items.append(item)

    return items


def import_mt_bench_human_judgments(
    *,
    raw_dir: Path,
    processed_path: Path,
    provenance_path: Path,
    target_size: int = 100,
    seed: int = 42,
    revision: str | None = None,
) -> dict[str, Any]:
    """Download lmsys/mt_bench_human_judgments (human split) and write stratified sample."""
    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise ImportError(
            "Importing MT-Bench requires the optional 'data' extra: "
            "uv sync --group dev --extra data"
        ) from exc

    dataset = load_dataset(MT_BENCH_DATASET_ID, split="human", revision=revision)
    resolved_revision = revision or getattr(dataset.info, "version", None)
    revision_str = str(resolved_revision) if resolved_revision else "main"

    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_jsonl = raw_dir / "human_raw.jsonl"

    normalized: list[TrackBComparison] = []
    with raw_jsonl.open("w", encoding="utf-8") as raw_handle:
        for idx, row in enumerate(dataset):
            raw_handle.write(json.dumps(dict(row), ensure_ascii=False) + "\n")
            normalized.append(
                normalize_mt_bench_row(
                    dict(row),
                    row_index=idx,
                    dataset_revision=revision_str,
                    license_name=MT_BENCH_LICENSE,
                )
            )

    sampled = stratified_sample_comparisons(normalized, target_size=target_size, seed=seed)

    processed_path.parent.mkdir(parents=True, exist_ok=True)
    with processed_path.open("w", encoding="utf-8") as out_handle:
        for item in sampled:
            out_handle.write(item.model_dump_json() + "\n")

    unique_questions = len({item.question_id for item in sampled})
    turn_counts = {
        "turn_1": sum(1 for item in sampled if item.turn == 1),
        "turn_2": sum(1 for item in sampled if item.turn == 2),
    }

    provenance = {
        "dataset_id": MT_BENCH_DATASET_ID,
        "split": "human",
        "license": MT_BENCH_LICENSE,
        "attribution": (
            "LMSYS Org — Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena (NeurIPS 2023)"
        ),
        "dataset_revision": revision_str,
        "total_raw_rows": len(normalized),
        "sampled_rows": len(sampled),
        "unique_question_ids_in_sample": unique_questions,
        "turn_distribution": turn_counts,
        "sampling_method": "stratified_by_turn",
        "random_seed": seed,
        "imported_at_utc": datetime.now(UTC).isoformat(),
    }

    provenance_path.parent.mkdir(parents=True, exist_ok=True)
    provenance_path.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    return provenance
