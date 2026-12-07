"""Model registry inspection and preflight check services."""

import os
from pathlib import Path
from typing import Any

from judge_audit.application.runtime import resolve_role_provider
from judge_audit.config import load_app_config
from judge_audit.evaluation.judge import JudgeOutputSchema, parse_judge_output
from judge_audit.infrastructure.executor import is_allowed_model_version
from judge_audit.providers import provider_schema
from judge_audit.providers.base import Message, ProviderError, ProviderRequest


def list_models_and_roles(
    *,
    providers_path: Path,
    models_path: Path,
) -> dict[str, Any]:
    """Return configured providers, models, and roles with boolean-only credential status."""
    cfg = load_app_config(providers_path, models_path)
    providers_out: dict[str, dict[str, Any]] = {}
    for key, p in cfg.providers.items():
        cred_configured = (
            True if not p.api_key_env else bool(os.environ.get(p.api_key_env, "").strip())
        )
        providers_out[key] = {
            "type": p.type,
            "base_url": p.base_url,
            "api_key_env": p.api_key_env,
            "credential_configured": cred_configured,
            "timeout_seconds": p.timeout_seconds,
            "verified_at": p.verified_at,
            "docs_url": p.docs_url,
        }

    models_out = {key: m.model_dump() for key, m in cfg.models.items()}
    return {
        "providers": providers_out,
        "models": models_out,
        "roles": dict(cfg.roles),
    }


async def run_preflight(
    *,
    providers_path: Path,
    models_path: Path,
    role: str | None = None,
    use_mock: bool = False,
) -> list[dict[str, Any]]:
    """Run bounded strict-schema + model-version verification for one or all roles."""
    cfg = load_app_config(providers_path, models_path)
    target_roles = [role] if role is not None else sorted(cfg.roles.keys())

    results: list[dict[str, Any]] = []
    for r in target_roles:
        model_cfg, provider = resolve_role_provider(cfg, r, use_mock, judge_mode=True)
        if not use_mock and model_cfg.provider == "mock":
            continue
        schema = (
            provider_schema(provider.provider_name, JudgeOutputSchema.model_json_schema())
            if model_cfg.supports_strict_schema
            else None
        )
        probe_req = ProviderRequest(
            model_id=model_cfg.model_id,
            messages=[
                Message(
                    role="user",
                    content=(
                        "Return a valid JSON judge evaluation for Answer 1='ok' vs "
                        "Answer 2='no' with answer_1_scores correctness=2, completeness=2, "
                        "clarity=2, has_critical_error=false; answer_2_scores correctness=1, "
                        "completeness=1, clarity=1, has_critical_error=false; "
                        "proposed_winner='1'; justification='preflight'."
                    ),
                )
            ],
            temperature=0.0,
            max_tokens=min(512, model_cfg.max_output_tokens),
            json_mode=model_cfg.supports_json_mode,
            json_schema=schema,
        )
        try:
            resp = await provider.generate(probe_req)
            parsed, raw_ok, pydantic_ok = parse_judge_output(resp.text)
            version_ok = is_allowed_model_version(
                requested_model_id=model_cfg.model_id,
                returned_model_version=resp.returned_model_version,
                model_cfg=model_cfg,
            )
            results.append(
                {
                    "role": r,
                    "provider": provider.provider_name,
                    "requested_model_id": model_cfg.model_id,
                    "returned_model_version": resp.returned_model_version,
                    "version_ok": version_ok,
                    "schema_ok": parsed is not None and raw_ok and pydantic_ok,
                    "error": None,
                }
            )
        except ProviderError as exc:
            results.append(
                {
                    "role": r,
                    "provider": provider.provider_name,
                    "requested_model_id": model_cfg.model_id,
                    "returned_model_version": None,
                    "version_ok": False,
                    "schema_ok": False,
                    "error": str(exc),
                }
            )
    return results
