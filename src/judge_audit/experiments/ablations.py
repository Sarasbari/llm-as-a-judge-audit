"""Experiment 4: Reasoning and reference ablations (evidence-first, solve-first, external ref)."""

import asyncio
from collections.abc import Mapping, Sequence
from typing import Literal

from judge_audit.config import ModelConfig
from judge_audit.evaluation.judge import evaluate_pair_with_judge, run_judge_batch
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.providers.base import LLMProvider, Message, ProviderRequest
from judge_audit.schemas import TrackAQuestion


async def run_baseline_ablation(
    *,
    run_id: str,
    pairs: Sequence[dict[str, str]],
    judge_role: str,
    prompt_template: str,
    prompt_version: str,
    model_cfg: ModelConfig,
    provider: LLMProvider,
    db: AuditDatabase,
    executor: ResilientExecutor,
    presentation_order: tuple[Literal["A", "B"], Literal["A", "B"]] = ("A", "B"),
    bypass_cache: bool = False,
    max_concurrency: int = 4,
) -> int:
    """Run direct baseline judging under the ablation condition namespace."""
    return await run_judge_batch(
        run_id=run_id,
        pairs=pairs,
        presentation_order=presentation_order,
        judge_role=judge_role,
        condition="ablation:baseline",
        prompt_template=prompt_template,
        prompt_version=prompt_version,
        model_cfg=model_cfg,
        provider=provider,
        db=db,
        executor=executor,
        bypass_cache=bypass_cache,
        max_concurrency=max_concurrency,
    )


async def run_evidence_first_ablation(
    *,
    run_id: str,
    pairs: Sequence[dict[str, str]],
    judge_role: str,
    prompt_template: str,
    prompt_version: str,
    model_cfg: ModelConfig,
    provider: LLMProvider,
    db: AuditDatabase,
    executor: ResilientExecutor,
    presentation_order: tuple[Literal["A", "B"], Literal["A", "B"]] = ("A", "B"),
    bypass_cache: bool = False,
    max_concurrency: int = 4,
) -> int:
    """Run evidence/criterion-first judging ablation."""
    return await run_judge_batch(
        run_id=run_id,
        pairs=pairs,
        presentation_order=presentation_order,
        judge_role=judge_role,
        condition="ablation:evidence_first",
        prompt_template=prompt_template,
        prompt_version=prompt_version,
        model_cfg=model_cfg,
        provider=provider,
        db=db,
        executor=executor,
        bypass_cache=bypass_cache,
        max_concurrency=max_concurrency,
    )


async def run_solve_first_ablation(
    *,
    run_id: str,
    pairs: Sequence[dict[str, str]],
    judge_role: str,
    prompt_template: str,
    prompt_version: str,
    model_cfg: ModelConfig,
    provider: LLMProvider,
    db: AuditDatabase,
    executor: ResilientExecutor,
    presentation_order: tuple[Literal["A", "B"], Literal["A", "B"]] = ("A", "B"),
    bypass_cache: bool = False,
    max_concurrency: int = 4,
) -> int:
    """Generate judge's own reference solution first, then judge candidate answers."""
    if max_concurrency <= 0:
        raise ValueError("max_concurrency must be positive")

    order_str = "".join(presentation_order)
    completed = await db.a_get_completed_judge_items(
        run_id=run_id,
        judge_role=judge_role,
        condition="ablation:solve_first",
        presentation_order=order_str,
    )
    pending = [pair for pair in pairs if pair["item_id"] not in completed]
    if not pending:
        return 0

    semaphore = asyncio.Semaphore(max_concurrency)

    async def _run_one(pair: dict[str, str]) -> None:
        async with semaphore:
            solve_req = ProviderRequest(
                model_id=model_cfg.model_id,
                messages=[
                    Message(
                        role="user",
                        content=(
                            "Provide a concise, technically accurate reference answer to this "
                            f"question:\n\n{pair['question']}"
                        ),
                    )
                ],
                temperature=0.0,
                max_tokens=min(1024, model_cfg.max_output_tokens),
                json_mode=False,
            )
            solve_res = await executor.execute(
                provider=provider,
                request=solve_req,
                purpose=f"solve_first_ref:{judge_role}",
                run_id=run_id,
                item_id=pair["item_id"],
                model_cfg=model_cfg,
                prompt_version=f"{prompt_version}_solve",
                bypass_cache=bypass_cache,
            )
            await evaluate_pair_with_judge(
                run_id=run_id,
                item_id=pair["item_id"],
                question_text=pair["question"],
                response_a=pair["response_a"],
                response_b=pair["response_b"],
                presentation_order=presentation_order,
                judge_role=judge_role,
                condition="ablation:solve_first",
                prompt_template=prompt_template,
                prompt_version=prompt_version,
                model_cfg=model_cfg,
                provider=provider,
                db=db,
                executor=executor,
                bypass_cache=bypass_cache,
                extra_template_vars={"reference_solution": solve_res.response.text},
            )

    await asyncio.gather(*(_run_one(pair) for pair in pending))
    return len(pending)


async def run_external_reference_ablation(
    *,
    run_id: str,
    pairs: Sequence[dict[str, str]],
    questions_by_id: Mapping[str, TrackAQuestion],
    judge_role: str,
    prompt_template: str,
    prompt_version: str,
    model_cfg: ModelConfig,
    provider: LLMProvider,
    db: AuditDatabase,
    executor: ResilientExecutor,
    presentation_order: tuple[Literal["A", "B"], Literal["A", "B"]] = ("A", "B"),
    bypass_cache: bool = False,
    max_concurrency: int = 4,
) -> int:
    """Evaluate pairs with external expected_answer_points and critical_errors (extension)."""
    if max_concurrency <= 0:
        raise ValueError("max_concurrency must be positive")

    order_str = "".join(presentation_order)
    completed = await db.a_get_completed_judge_items(
        run_id=run_id,
        judge_role=judge_role,
        condition="ablation:external_reference",
        presentation_order=order_str,
    )
    pending = [pair for pair in pairs if pair["item_id"] not in completed]
    if not pending:
        return 0

    semaphore = asyncio.Semaphore(max_concurrency)

    async def _run_one(pair: dict[str, str]) -> None:
        async with semaphore:
            q = questions_by_id[pair["item_id"]]
            expected_str = "\n".join(f"- {pt}" for pt in q.expected_answer_points)
            errors_str = (
                "\n".join(f"- {err}" for err in q.critical_errors)
                if q.critical_errors
                else "- None specified"
            )
            await evaluate_pair_with_judge(
                run_id=run_id,
                item_id=pair["item_id"],
                question_text=pair["question"],
                response_a=pair["response_a"],
                response_b=pair["response_b"],
                presentation_order=presentation_order,
                judge_role=judge_role,
                condition="ablation:external_reference",
                prompt_template=prompt_template,
                prompt_version=prompt_version,
                model_cfg=model_cfg,
                provider=provider,
                db=db,
                executor=executor,
                bypass_cache=bypass_cache,
                extra_template_vars={
                    "expected_points": expected_str,
                    "critical_errors": errors_str,
                },
            )

    await asyncio.gather(*(_run_one(pair) for pair in pending))
    return len(pending)
