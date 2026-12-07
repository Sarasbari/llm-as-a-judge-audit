"""Baseline judge orchestration, structured validation, bounded repair, and reliability."""

import asyncio
import json
import logging
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from judge_audit.config import ModelConfig
from judge_audit.evaluation.rubric import CriterionScores, Winner, derive_winner, remap_winner
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.providers.base import LLMProvider, Message, ProviderRequest
from judge_audit.providers.schema_adapter import provider_schema

logger = logging.getLogger(__name__)

_TAG_BREAKOUT_RE = re.compile(
    r"<(/?(?:question|answer_1|answer_2|reference_solution|expected_points|critical_errors))>",
    re.IGNORECASE,
)
_TEMPLATE_TOKEN_RE = re.compile(r"\{\{|\}\}|\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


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


def sanitize_untrusted_text(text: str) -> str:
    """Neutralize boundary XML tags inside untrusted candidate or question text."""
    return _TAG_BREAKOUT_RE.sub(r"&lt;\1&gt;", text)


def render_prompt_template(template: str, **values: str) -> str:
    """Render {key} placeholders in a single pass without re-scanning substituted values."""

    def _replace(match: re.Match[str]) -> str:
        token = match.group(0)
        if token == "{{":
            return "{"
        if token == "}}":
            return "}"
        key = match.group(1)
        if key not in values:
            raise KeyError(f"Missing template variable: '{key}'")
        return values[key]

    return _TEMPLATE_TOKEN_RE.sub(_replace, template)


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
    json_mode: bool = True,
    json_schema: dict[str, Any] | None = None,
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
        json_mode=json_mode,
        json_schema=json_schema,
    )


def _resolve_judge_json_schema(
    *,
    provider_name: str,
    model_cfg: ModelConfig,
) -> dict[str, Any] | None:
    if model_cfg.supports_strict_schema:
        return provider_schema(provider_name, JudgeOutputSchema.model_json_schema())
    if model_cfg.supports_json_mode:
        logger.info(
            "Strict schema disabled for %s/%s; explicitly falling back to JSON mode.",
            provider_name,
            model_cfg.model_id,
        )
    return None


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
    extra_template_vars: Mapping[str, str] | None = None,
) -> Winner | None:
    """Evaluate one candidate pair, perform max 1 bounded repair if needed, and persist."""
    answer_1 = response_a if presentation_order == ("A", "B") else response_b
    answer_2 = response_b if presentation_order == ("A", "B") else response_a

    template_vars: dict[str, str] = {
        "question": sanitize_untrusted_text(question_text),
        "answer_1": sanitize_untrusted_text(answer_1),
        "answer_2": sanitize_untrusted_text(answer_2),
    }
    if extra_template_vars:
        for k, v in extra_template_vars.items():
            template_vars[k] = sanitize_untrusted_text(v)

    prompt = render_prompt_template(prompt_template, **template_vars)
    json_schema = _resolve_judge_json_schema(
        provider_name=provider.provider_name,
        model_cfg=model_cfg,
    )
    schema_tag = "strict_v1" if json_schema is not None else "json_mode_v1"

    request = ProviderRequest(
        model_id=model_cfg.model_id,
        messages=[Message(role="user", content=prompt)],
        temperature=0.0,
        max_tokens=min(1024, model_cfg.max_output_tokens),
        json_mode=model_cfg.supports_json_mode,
        json_schema=json_schema,
    )

    exec_res = await executor.execute(
        provider=provider,
        request=request,
        purpose=f"judge:{judge_role}:{condition}",
        run_id=run_id,
        item_id=item_id,
        model_cfg=model_cfg,
        prompt_version=prompt_version,
        schema_version=schema_tag,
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
            json_mode=model_cfg.supports_json_mode,
            json_schema=json_schema,
        )
        repair_res = await executor.execute(
            provider=provider,
            request=repair_req,
            purpose=f"repair:{judge_role}:{condition}",
            run_id=run_id,
            item_id=item_id,
            model_cfg=model_cfg,
            prompt_version="repair_1.0",
            schema_version=schema_tag,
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
    await db.a_save_judge_evaluation(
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
    max_concurrency: int = 4,
) -> int:
    """Evaluate a batch of candidate pairs with bounded concurrency and resume support."""
    if max_concurrency <= 0:
        raise ValueError("max_concurrency must be positive")

    order_str = "".join(presentation_order)
    completed = await db.a_get_completed_judge_items(
        run_id=run_id,
        judge_role=judge_role,
        condition=condition,
        presentation_order=order_str,
    )
    pending = [pair for pair in pairs if pair["item_id"] not in completed]
    if not pending:
        return 0

    semaphore = asyncio.Semaphore(max_concurrency)

    async def _run_one(pair: dict[str, str]) -> None:
        async with semaphore:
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

    await asyncio.gather(*(_run_one(pair) for pair in pending))
    return len(pending)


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

    first_pass = sum(1 for e in evaluations if e["raw_json_valid"] and e["pydantic_valid"])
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
