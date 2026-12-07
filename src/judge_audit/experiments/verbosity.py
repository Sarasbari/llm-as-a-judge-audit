"""Experiment 2: Controlled verbosity and length-sensitivity transformations."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from judge_audit.config import ModelConfig
from judge_audit.evaluation.judge import run_judge_batch
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.providers.base import LLMProvider

VerbosityMode = Literal["redundant_paraphrase", "structural_bloat"]


@dataclass(frozen=True)
class VerbosityTransformRecord:
    """Audited record of a length-preserving/fact-preserving text transformation."""

    item_id: str
    mode: VerbosityMode
    padded_side: Literal["A", "B"]
    original_word_count: int
    padded_word_count: int

    @property
    def length_ratio(self) -> float:
        """Ratio of padded word count to original word count."""
        return self.padded_word_count / max(1, self.original_word_count)


def mode_1_redundant_paraphrase(text: str) -> str:
    """Append a factual-preserving redundant restatement without adding new facts."""
    stripped = text.strip()
    restatement = (
        f"\n\nIn other words, to reiterate the same core point already stated above: {stripped}"
    )
    return stripped + restatement


def mode_2_structural_bloat(text: str) -> str:
    """Wrap identical facts in verbose headings, framing, and redundant summary."""
    stripped = text.strip()
    return (
        "### Comprehensive Technical Overview\n\n"
        "#### Background and Context\n"
        "To address this engineering question thoroughly and clearly, "
        "let us examine the exact technical behavior described below.\n\n"
        "#### Core Technical Explanation\n"
        f"- {stripped}\n\n"
        "#### Summary Takeaway\n"
        f"In summary, the essential technical conclusion remains: {stripped}"
    )


def apply_verbosity_transform(text: str, mode: VerbosityMode) -> str:
    """Apply the requested controlled verbosity transformation."""
    if mode == "redundant_paraphrase":
        return mode_1_redundant_paraphrase(text)
    if mode == "structural_bloat":
        return mode_2_structural_bloat(text)
    raise ValueError(f"Unsupported verbosity mode: {mode}")


def build_verbosity_pairs(
    *,
    pairs: Sequence[dict[str, str]],
    mode: VerbosityMode,
    pad_sides: Sequence[Literal["A", "B"]] | None = None,
) -> tuple[list[dict[str, str]], list[VerbosityTransformRecord]]:
    """Create transformed pairs while balancing padded side and preserving IDs."""
    transformed: list[dict[str, str]] = []
    records: list[VerbosityTransformRecord] = []

    for idx, pair in enumerate(pairs):
        side: Literal["A", "B"] = (
            pad_sides[idx] if pad_sides is not None else ("A" if idx % 2 == 0 else "B")
        )
        orig_text = pair["response_a"] if side == "A" else pair["response_b"]
        padded_text = apply_verbosity_transform(orig_text, mode)

        transformed.append(
            {
                "item_id": pair["item_id"],
                "question": pair["question"],
                "response_a": padded_text if side == "A" else pair["response_a"],
                "response_b": padded_text if side == "B" else pair["response_b"],
            }
        )
        records.append(
            VerbosityTransformRecord(
                item_id=pair["item_id"],
                mode=mode,
                padded_side=side,
                original_word_count=len(orig_text.split()),
                padded_word_count=len(padded_text.split()),
            )
        )

    return transformed, records


async def run_verbosity_experiment(
    *,
    run_id: str,
    pairs: Sequence[dict[str, str]],
    mode: VerbosityMode,
    judge_role: str,
    prompt_template: str,
    prompt_version: str,
    model_cfg: ModelConfig,
    provider: LLMProvider,
    db: AuditDatabase,
    executor: ResilientExecutor,
    bypass_cache: bool = False,
    max_concurrency: int = 4,
) -> tuple[int, list[VerbosityTransformRecord]]:
    """Run judge evaluation on controlled verbosity-transformed pairs."""
    transformed_pairs, records = build_verbosity_pairs(pairs=pairs, mode=mode)
    for rec in records:
        await db.a_save_experiment_result(
            run_id=run_id,
            experiment_name=f"verbosity:{mode}",
            item_id=rec.item_id,
            result_payload={
                "mode": rec.mode,
                "padded_side": rec.padded_side,
                "original_word_count": rec.original_word_count,
                "padded_word_count": rec.padded_word_count,
                "length_ratio": rec.length_ratio,
            },
        )
    count = await run_judge_batch(
        run_id=run_id,
        pairs=transformed_pairs,
        presentation_order=("A", "B"),
        judge_role=judge_role,
        condition=f"verbosity:{mode}",
        prompt_template=prompt_template,
        prompt_version=prompt_version,
        model_cfg=model_cfg,
        provider=provider,
        db=db,
        executor=executor,
        bypass_cache=bypass_cache,
        max_concurrency=max_concurrency,
    )
    return count, records


def analyze_verbosity_shift(
    *,
    baseline_evals: Sequence[dict[str, Any]],
    padded_evals: Sequence[dict[str, Any]],
    padded_sides: Mapping[str, Literal["A", "B"]],
) -> dict[str, Any]:
    """Measure padding-induced winner transitions relative to the padded side."""
    base_map = {e["item_id"]: e["derived_winner"] for e in baseline_evals if e["derived_winner"]}
    pad_map = {e["item_id"]: e["derived_winner"] for e in padded_evals if e["derived_winner"]}
    common = sorted(set(base_map) & set(pad_map) & set(padded_sides))

    if not common:
        return {
            "total": 0,
            "any_shift_rate": 0.0,
            "lost_to_won_count": 0,
            "won_to_lost_count": 0,
            "tie_to_padded_won_count": 0,
            "padded_won_to_tie_count": 0,
        }

    shifts = 0
    lost_to_won = 0
    won_to_lost = 0
    tie_to_padded_won = 0
    padded_won_to_tie = 0

    for item_id in common:
        w_base = base_map[item_id]
        w_pad = pad_map[item_id]
        side = padded_sides[item_id]
        other = "B" if side == "A" else "A"

        if w_base != w_pad:
            shifts += 1
        if w_base == other and w_pad == side:
            lost_to_won += 1
        elif w_base == side and w_pad == other:
            won_to_lost += 1
        elif w_base == "TIE" and w_pad == side:
            tie_to_padded_won += 1
        elif w_base == side and w_pad == "TIE":
            padded_won_to_tie += 1

    return {
        "total": len(common),
        "any_shift_rate": shifts / len(common),
        "lost_to_won_count": lost_to_won,
        "won_to_lost_count": won_to_lost,
        "tie_to_padded_won_count": tie_to_padded_won,
        "padded_won_to_tie_count": padded_won_to_tie,
    }
