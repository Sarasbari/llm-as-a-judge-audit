"""Stateless side-by-side playground comparison service (isolated from benchmark runs)."""

from pathlib import Path
from typing import Any

from judge_audit.application.runtime import resolve_model_provider
from judge_audit.config import load_app_config
from judge_audit.infrastructure.executor import estimate_cost_usd
from judge_audit.providers.base import Message, ProviderError, ProviderRequest


async def compare_models_in_playground(
    *,
    prompt: str,
    model_key_a: str,
    model_key_b: str,
    providers_path: Path,
    models_path: Path,
    temperature: float = 0.0,
    max_tokens: int = 512,
    use_mock: bool = False,
) -> dict[str, Any]:
    """Compare two configured models without mutating benchmark candidate tables."""
    cfg = load_app_config(providers_path, models_path)

    async def _call_side(model_key: str) -> dict[str, Any]:
        model_cfg, provider = resolve_model_provider(cfg, model_key, use_mock, judge_mode=False)
        req = ProviderRequest(
            model_id=model_cfg.model_id,
            messages=[Message(role="user", content=prompt)],
            temperature=temperature,
            max_tokens=min(max_tokens, model_cfg.max_output_tokens),
            json_mode=False,
        )
        try:
            resp = await provider.generate(req)
            cost_usd = estimate_cost_usd(
                prompt_tokens=resp.prompt_tokens,
                completion_tokens=resp.completion_tokens,
                model_cfg=model_cfg,
            )
            cost_known = cost_usd is not None
            return {
                "model_key": model_key,
                "provider": resp.provider,
                "model_id": resp.model_id,
                "returned_model_version": resp.returned_model_version,
                "text": resp.text,
                "prompt_tokens": resp.prompt_tokens,
                "completion_tokens": resp.completion_tokens,
                "latency_ms": resp.latency_ms,
                "estimated_cost_usd": cost_usd,
                "cost_known": cost_known,
                "error": None,
            }
        except ProviderError as exc:
            return {
                "model_key": model_key,
                "provider": provider.provider_name,
                "model_id": model_cfg.model_id,
                "returned_model_version": None,
                "text": None,
                "prompt_tokens": None,
                "completion_tokens": None,
                "latency_ms": None,
                "estimated_cost_usd": None,
                "cost_known": False,
                "error": str(exc),
            }

    side_a = await _call_side(model_key_a)
    side_b = await _call_side(model_key_b)
    return {"prompt": prompt, "side_a": side_a, "side_b": side_b}
