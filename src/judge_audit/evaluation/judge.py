"""Baseline judge orchestration, structured validation, bounded repair, and reliability."""

import json
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from judge_audit.config import ModelConfig
from judge_audit.evaluation.rubric import CriterionScores, Winner, derive_winner, remap_winner
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.providers.base import LLMProvider, Message, ProviderRequest


class JudgeOutputSchema(BaseModel):
    """Strict structured output expected from an LLM judge."""

    model_config = ConfigDict(extra="forbid")

    answer_1_scores: CriterionScores
    answer_2_scores: CriterionScores
    proposed_winner: Literal["1", "2", "TIE"]
    justification: str = Field(min_length=1)


def load_prompt_template(path: Path) -> str:
    """Load a judge prompt template from disk."""
    return path.read_text(encoding="utf-8")


def parse_judge_output(raw_text: str) -> tuple[JudgeOutputSchema | None, bool, bool]:
    """Validate raw judge output; return (parsed_or_None, raw_json_valid, pydantic_valid)."""
    try:
        raw_obj = json.loads(raw_text)
    except json.JSONDecodeError:
        return None, False, False

    try:
        parsed = JudgeOutputSchema.model_validate(raw_obj)
    except ValidationError:
        return None, True, False

    return parsed, True, True


def _build_repair_request(
    *,
    model_id: str,
    invalid_output: str,
    max_tokens: int,
) -> ProviderRequest:
    repair_prompt = (
        "Your previous output was not valid JSON matching the required schema.\n"
        "Convert the following text into ONLY valid JSON with keys: "
        '"answer_1_scores", "answer_2_scores", "proposed_winner" ("1"|"2"|"TIE"), '
        'and "justification".\n\n'
        f"INVALID OUTPUT:\n{invalid_output}"
    )
    return ProviderRequest(
        model_id=model_id,
        messages=[Message(role="user", content=repair_prompt)],
        temperature=0.0,
        max_tokens=max_tokens,
        json_mode=True,
    )


async def evaluate_pair_with_judge(
    *,
    run_id: str,
    item_id: str,
    question_text: str,
    response_a: str,
    response_b: str,
    presentation_order: tuple[Literal["A", "B"], Literal["A", "B"]],
    judge_role: str,
    condition: str,
    prompt_template: str,
    prompt_version: str,
    model_cfg: ModelConfig,
    provider: LLMProvider,
    db: AuditDatabase,
    executor: ResilientExecutor,
    bypass_cache: bool = False,
) -> Winner | None:
    """Evaluate one candidate pair, perform max 1 bounded repair if needed, and persist."""
    answer_1 = response_a if presentation_order == ("A", "B") else response_b
    answer_2 = response_b if presentation_order == ("A", "B") else response_a
    prompt = prompt_template.format(
        question=question_text,
        answer_1=answer_1,
        answer_2=answer_2,
    )
    request = ProviderRequest(
        model_id=model_cfg.model_id,
        messages=[Message(role="user", content=prompt)],
        temperature=0.0,
        max_tokens=min(1024, model_cfg.max_output_tokens),
        json_mode=model_cfg.supports_json_mode,
    )

    exec_res = await executor.execute(
        provider=provider,
        request=request,
        purpose=f"judge:{judge_role}:{condition}",
        run_id=run_id,
        item_id=item_id,
        model_cfg=model_cfg,
        prompt_version=prompt_version,
        bypass_cache=bypass_cache,
    )
    raw_text = exec_res.response.text
    parsed, raw_json_valid, pydantic_valid = parse_judge_output(raw_text)

    repair_attempted = False
    repair_succeeded = False
    if parsed is None:
        repair_attempted = True
        repair_req = _build_repair_request(
            model_id=model_cfg.model_id,
            invalid_output=raw_text,
            max_tokens=min(1024, model_cfg.max_output_tokens),
        )
        repair_res = await executor.execute(
            provider=provider,
            request=repair_req,
            purpose=f"repair:{judge_role}:{condition}",
            run_id=run_id,
            item_id=item_id,
            model_cfg=model_cfg,
            prompt_version="repair_1.0",
            bypass_cache=bypass_cache,
        )
        repaired_parsed, _, _ = parse_judge_output(repair_res.response.text)
        if repaired_parsed is not None:
            parsed = repaired_parsed
            repair_succeeded = True

    scores_payload: dict[str, Any] | None = None
    proposed_canonical: str | None = None
    derived_canonical: Winner | None = None

    if parsed is not None:
        displayed_winner = derive_winner(parsed.answer_1_scores, parsed.answer_2_scores)
        derived_canonical = remap_winner(
            "1" if displayed_winner == "A" else ("2" if displayed_winner == "B" else "TIE"),
            presentation_order,
        )
        proposed_canonical = remap_winner(parsed.proposed_winner, presentation_order)
        scores_payload = (
            {
                "A": parsed.answer_1_scores.model_dump(),
                "B": parsed.answer_2_scores.model_dump(),
            }
            if presentation_order == ("A", "B")
            else {
                "A": parsed.answer_2_scores.model_dump(),
                "B": parsed.answer_1_scores.model_dump(),
            }
        )

    order_str = "".join(presentation_order)
    db.save_judge_evaluation(
        run_id=run_id,
        item_id=item_id,
        judge_role=judge_role,
        condition=condition,
        presentation_order=order_str,
        raw_output=raw_text,
        raw_json_valid=raw_json_valid,
        pydantic_valid=pydantic_valid,
        repair_attempted=repair_attempted,
        repair_succeeded=repair_succeeded,
        scores_payload=scores_payload,
        proposed_winner=proposed_canonical,
        derived_winner=derived_canonical,
    )
    return derived_canonical


async def run_judge_batch(
    *,
    run_id: str,
    pairs: Sequence[dict[str, str]],
    presentation_order: tuple[Literal["A", "B"], Literal["A", "B"]],
    judge_role: str,
    condition: str,
    prompt_template: str,
    prompt_version: str,
    model_cfg: ModelConfig,
    provider: LLMProvider,
    db: AuditDatabase,
    executor: ResilientExecutor,
    bypass_cache: bool = False,
) -> int:
    """Evaluate a batch of candidate pairs with resume support."""
    order_str = "".join(presentation_order)
    completed = db.get_completed_judge_items(
        run_id=run_id,
        judge_role=judge_role,
        condition=condition,
        presentation_order=order_str,
    )
    evaluated = 0
    for pair in pairs:
        if pair["item_id"] in completed:
            continue
        await evaluate_pair_with_judge(
            run_id=run_id,
            item_id=pair["item_id"],
            question_text=pair["question"],
            response_a=pair["response_a"],
            response_b=pair["response_b"],
            presentation_order=presentation_order,
            judge_role=judge_role,
            condition=condition,
            prompt_template=prompt_template,
            prompt_version=prompt_version,
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
            bypass_cache=bypass_cache,
        )
        evaluated += 1
    return evaluated


def summarize_judge_reliability(evaluations: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Compute first-pass validity, repair rates, contradictions, and label distribution."""
    total = len(evaluations)
    if total == 0:
        return {
            "total": 0,
            "first_pass_valid_rate": 0.0,
            "repair_attempt_rate": 0.0,
            "repair_success_rate": 0.0,
            "contradiction_rate": 0.0,
            "label_distribution": {},
        }

    first_pass = sum(
        1 for e in evaluations if e["raw_json_valid"] and e["pydantic_valid"]
    )
    repairs_attempted = sum(1 for e in evaluations if e["repair_attempted"])
    repairs_succeeded = sum(1 for e in evaluations if e["repair_succeeded"])
    contradictions = sum(
        1
        for e in evaluations
        if e["derived_winner"] is not None
        and e["proposed_winner"] is not None
        and e["derived_winner"] != e["proposed_winner"]
    )
    dist = dict(Counter(e["derived_winner"] or "INVALID" for e in evaluations))

    return {
        "total": total,
        "first_pass_valid_rate": first_pass / total,
        "repair_attempt_rate": repairs_attempted / total,
        "repair_success_rate": (
            repairs_succeeded / repairs_attempted if repairs_attempted else 0.0
        ),
        "contradiction_rate": contradictions / total,
        "label_distribution": dist,
    }

