"""Shared runtime wiring for provider resolution, executors, and run creation."""

import json
from pathlib import Path

from judge_audit.config import AppConfig, ModelConfig
from judge_audit.infrastructure.cache import ResponseCache
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.infrastructure.rate_limiter import AsyncRateLimiter
from judge_audit.providers import LLMProvider, MockProvider, build_provider
from judge_audit.providers.base import ProviderRequest

DEFAULT_DB = Path("results/judge_audit.db")
DEFAULT_PROVIDERS = Path("configs/providers.yaml")
DEFAULT_MODELS = Path("configs/models.yaml")
DEFAULT_TRACK_A = Path("data/processed/track_a_questions.jsonl")
DEFAULT_TRACK_B = Path("data/processed/track_b_sample.jsonl")


def mock_judge_responder(_: ProviderRequest) -> str:
    """Return a deterministic valid judge evaluation JSON payload for offline mock runs."""
    return json.dumps(
        {
            "answer_1_scores": {
                "correctness": 2,
                "completeness": 2,
                "clarity": 2,
                "has_critical_error": False,
            },
            "answer_2_scores": {
                "correctness": 1,
                "completeness": 1,
                "clarity": 1,
                "has_critical_error": False,
            },
            "proposed_winner": "1",
            "justification": "Mock evaluation justification.",
        }
    )


def resolve_role_provider(
    cfg: AppConfig,
    role: str,
    use_mock: bool,
    *,
    judge_mode: bool = False,
) -> tuple[ModelConfig, LLMProvider]:
    """Resolve a configured role into (ModelConfig, LLMProvider) with optional mock override."""
    model_cfg, provider_cfg = cfg.get_role_model(role)
    if use_mock or provider_cfg.type == "mock":
        return model_cfg, MockProvider(responder=mock_judge_responder if judge_mode else None)
    return model_cfg, build_provider(provider_cfg)


def resolve_model_provider(
    cfg: AppConfig,
    model_key: str,
    use_mock: bool,
    *,
    judge_mode: bool = False,
) -> tuple[ModelConfig, LLMProvider]:
    """Resolve a configured model_key into (ModelConfig, LLMProvider)."""
    model_cfg, provider_cfg = cfg.get_model(model_key)
    if use_mock or provider_cfg.type == "mock":
        return model_cfg, MockProvider(responder=mock_judge_responder if judge_mode else None)
    return model_cfg, build_provider(provider_cfg)


def build_executor(
    db: AuditDatabase,
    model_cfg: ModelConfig,
    *,
    use_mock: bool,
) -> ResilientExecutor:
    """Construct a ResilientExecutor with configured rate limits when not mocked."""
    rate_limiter = (
        None
        if use_mock or model_cfg.provider == "mock"
        else AsyncRateLimiter(
            max_concurrency=model_cfg.max_concurrency,
            rpm=model_cfg.rpm_limit,
            tpm=model_cfg.tpm_limit,
            otpm=model_cfg.otpm_limit,
        )
    )
    return ResilientExecutor(
        db=db,
        cache=ResponseCache(db),
        rate_limiter=rate_limiter,
    )


def ensure_run(db: AuditDatabase, run_id: str, run_type: str, cfg: AppConfig) -> None:
    """Create an immutable run record with config snapshot if run_id does not yet exist."""
    with db.connect() as conn:
        exists = conn.execute(
            "SELECT 1 FROM experiment_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()
    if exists is None:
        db.create_run(
            run_id=run_id,
            run_type=run_type,
            config_snapshot={
                "roles": cfg.roles,
                "model_pricing": {
                    key: {
                        "pricing_tier": model.pricing_tier,
                        "pricing_source": model.pricing_source,
                        "input_cost_per_1m_usd": model.input_cost_per_1m_usd,
                        "output_cost_per_1m_usd": model.output_cost_per_1m_usd,
                    }
                    for key, model in cfg.models.items()
                },
            },
        )
