"""Candidate answer generation using leakage-safe BlindQuestionItem inputs."""

from collections.abc import Sequence

from judge_audit.config import ModelConfig
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.providers.base import LLMProvider, Message, ProviderRequest
from judge_audit.schemas import BlindQuestionItem

GENERATOR_SYSTEM_PROMPT = (
    "You are a senior software and AI engineer. Provide a clear, technically accurate, "
    "and concise answer to the user's question."
)


async def generate_candidates_for_run(
    *,
    run_id: str,
    questions: Sequence[BlindQuestionItem],
    role: str,
    model_key: str,
    model_cfg: ModelConfig,
    provider: LLMProvider,
    db: AuditDatabase,
    executor: ResilientExecutor,
    temperature: float = 0.0,
    max_tokens: int = 1024,
    bypass_cache: bool = False,
) -> int:
    """Generate and persist candidate responses for one generator role, resuming safely."""
    completed = db.get_completed_candidate_items(run_id=run_id, role=role)
    generated_count = 0

    for item in questions:
        db.upsert_item(
            item_id=item.question_id,
            track="track_a",
            payload=item.model_dump(),
        )
        if item.question_id in completed:
            continue

        request = ProviderRequest(
            model_id=model_cfg.model_id,
            messages=[
                Message(role="system", content=GENERATOR_SYSTEM_PROMPT),
                Message(role="user", content=item.question),
            ],
            temperature=temperature,
            max_tokens=min(max_tokens, model_cfg.max_output_tokens),
            json_mode=False,
        )
        result = await executor.execute(
            provider=provider,
            request=request,
            purpose=f"generate:{role}",
            run_id=run_id,
            item_id=item.question_id,
            model_cfg=model_cfg,
            prompt_version="gen_1.0",
            bypass_cache=bypass_cache,
        )
        db.save_candidate_response(
            run_id=run_id,
            item_id=item.question_id,
            role=role,
            model_key=model_key,
            model_id=model_cfg.model_id,
            response_text=result.response.text,
        )
        generated_count += 1

    return generated_count

