"""Typer CLI for the LLM-as-a-Judge Audit evaluation framework."""

import asyncio
import json
from pathlib import Path
from typing import Annotated, Any

import typer

from judge_audit.config import AppConfig, ModelConfig, load_app_config, load_dotenv
from judge_audit.datasets.mt_bench import load_track_b_sample
from judge_audit.datasets.track_a import (
    load_track_a_questions,
    to_blind_question,
    validate_category_balance,
)
from judge_audit.evaluation.gate import GateConfig, evaluate_gate
from judge_audit.evaluation.generator import generate_candidates_for_run
from judge_audit.evaluation.judge import (
    JudgeOutputSchema,
    load_prompt_template,
    parse_judge_output,
    run_judge_batch,
    summarize_judge_reliability,
)
from judge_audit.experiments.ablations import (
    run_baseline_ablation,
    run_evidence_first_ablation,
    run_external_reference_ablation,
    run_solve_first_ablation,
)
from judge_audit.experiments.mitigation import (
    compare_baseline_vs_mitigated,
    run_combined_mitigation,
)
from judge_audit.experiments.position_bias import (
    analyze_position_bias,
    run_position_bias_experiment,
)
from judge_audit.experiments.repeatability import (
    analyze_repeatability,
    run_repeatability_experiment,
)
from judge_audit.experiments.self_preference import run_self_preference_experiment
from judge_audit.experiments.verbosity import VerbosityMode, run_verbosity_experiment
from judge_audit.infrastructure.cache import ResponseCache
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.infrastructure.executor import ResilientExecutor, is_allowed_model_version
from judge_audit.infrastructure.rate_limiter import AsyncRateLimiter
from judge_audit.providers import LLMProvider, MockProvider, build_provider, provider_schema
from judge_audit.providers.base import Message, ProviderError, ProviderRequest
from judge_audit.reporting.markdown import generate_report

app = typer.Typer(help="LLM-as-a-Judge Audit CLI")
models_app = typer.Typer(help="Inspect configured models and roles")
data_app = typer.Typer(help="Validate and inspect Track A / Track B datasets")
audit_app = typer.Typer(help="Run controlled bias-audit experiments")

app.add_typer(models_app, name="models")
app.add_typer(data_app, name="data")
app.add_typer(audit_app, name="audit")

ALLOWED_ABLATION_VARIANTS = frozenset(
    {"baseline", "evidence_first", "solve_first", "external_reference"}
)


@app.callback()
def _startup() -> None:
    """Load local .env credentials (if present) before executing commands."""
    load_dotenv()


DEFAULT_DB = Path("results/judge_audit.db")
DEFAULT_PROVIDERS = Path("configs/providers.yaml")
DEFAULT_MODELS = Path("configs/models.yaml")
DEFAULT_TRACK_A = Path("data/processed/track_a_questions.jsonl")
DEFAULT_TRACK_B = Path("data/processed/track_b_sample.jsonl")


def _mock_judge_responder(_: ProviderRequest) -> str:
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


def _resolve_role(
    cfg: AppConfig,
    role: str,
    use_mock: bool,
    *,
    judge_mode: bool = False,
) -> tuple[ModelConfig, LLMProvider]:
    model_cfg, provider_cfg = cfg.get_role_model(role)
    if use_mock or provider_cfg.type == "mock":
        return model_cfg, MockProvider(responder=_mock_judge_responder if judge_mode else None)
    return model_cfg, build_provider(provider_cfg)


def _build_executor(
    db: AuditDatabase,
    model_cfg: ModelConfig,
    *,
    use_mock: bool,
) -> ResilientExecutor:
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


def _ensure_run(db: AuditDatabase, run_id: str, run_type: str, cfg: AppConfig) -> None:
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


@app.command()
def init(
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
) -> None:
    """Initialize local SQLite database schema."""
    AuditDatabase(db_path)
    typer.echo(f"Initialized SQLite database at {db_path}")


@models_app.command("list")
def models_list(
    providers_path: Annotated[Path, typer.Option("--providers")] = DEFAULT_PROVIDERS,
    models_path: Annotated[Path, typer.Option("--models")] = DEFAULT_MODELS,
) -> None:
    """List configured models and role assignments."""
    cfg = load_app_config(providers_path, models_path)
    typer.echo("Configured Models:")
    for key, m in cfg.models.items():
        typer.echo(f"  - {key}: {m.provider}/{m.model_id} (family={m.model_family})")
    typer.echo("Role Assignments:")
    for role, key in cfg.roles.items():
        typer.echo(f"  - {role} -> {key}")


@models_app.command("preflight")
def models_preflight(
    role: Annotated[str | None, typer.Option("--role")] = None,
    mock: Annotated[bool, typer.Option("--mock")] = False,
    providers_path: Annotated[Path, typer.Option("--providers")] = DEFAULT_PROVIDERS,
    models_path: Annotated[Path, typer.Option("--models")] = DEFAULT_MODELS,
) -> None:
    """Verify strict-schema compatibility and returned model identity for configured roles."""
    cfg = load_app_config(providers_path, models_path)
    target_roles = [role] if role is not None else sorted(cfg.roles.keys())

    async def _probe_all() -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for r in target_roles:
            model_cfg, provider = _resolve_role(cfg, r, mock, judge_mode=True)
            if not mock and model_cfg.provider == "mock":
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

    outcomes = asyncio.run(_probe_all())
    typer.echo(json.dumps(outcomes, indent=2))
    if any(not (item["version_ok"] and item["schema_ok"]) for item in outcomes):
        raise typer.Exit(code=1)


@data_app.command("validate")
def data_validate(
    track_a_path: Annotated[Path, typer.Option("--track-a")] = DEFAULT_TRACK_A,
    track_b_path: Annotated[Path, typer.Option("--track-b")] = DEFAULT_TRACK_B,
    expected_per_category: Annotated[int, typer.Option("--expected-per-category")] = 25,
) -> None:
    """Validate Track A and Track B datasets."""
    try:
        items_a = load_track_a_questions(track_a_path)
        counts = validate_category_balance(items_a, expected_per_category=expected_per_category)
        items_b = load_track_b_sample(track_b_path)
    except (FileNotFoundError, ValueError) as exc:
        typer.echo(f"Validation failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(f"Track A valid: {len(items_a)} items ({ {k.value: v for k, v in counts.items()} })")
    typer.echo(
        f"Track B valid: {len(items_b)} comparisons across "
        f"{len({x.question_id for x in items_b})} unique questions"
    )


@app.command()
def generate(
    run_id: Annotated[str, typer.Option("--run-id")] = "run_default",
    track_a_path: Annotated[Path, typer.Option("--track-a")] = DEFAULT_TRACK_A,
    limit: Annotated[int | None, typer.Option("--limit")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    no_cache: Annotated[bool, typer.Option("--no-cache")] = False,
    mock: Annotated[bool, typer.Option("--mock")] = False,
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
    providers_path: Annotated[Path, typer.Option("--providers")] = DEFAULT_PROVIDERS,
    models_path: Annotated[Path, typer.Option("--models")] = DEFAULT_MODELS,
) -> None:
    """Generate candidate answers for generator_a and generator_b."""
    cfg = load_app_config(providers_path, models_path)
    questions = [to_blind_question(q) for q in load_track_a_questions(track_a_path)]
    if limit is not None:
        questions = questions[:limit]

    if dry_run:
        typer.echo(
            f"[DRY RUN] Would generate for {len(questions)} questions × 2 generators "
            f"(run_id={run_id}, no_cache={no_cache})"
        )
        return

    db = AuditDatabase(db_path)
    _ensure_run(db, run_id, "generate", cfg)

    async def _run() -> tuple[int, int]:
        total_a = 0
        total_b = 0
        for role in ("generator_a", "generator_b"):
            model_cfg, provider = _resolve_role(cfg, role, mock, judge_mode=False)
            executor = _build_executor(db, model_cfg, use_mock=mock)
            n = await generate_candidates_for_run(
                run_id=run_id,
                questions=questions,
                role=role,
                model_key=cfg.roles[role],
                model_cfg=model_cfg,
                provider=provider,
                db=db,
                executor=executor,
                bypass_cache=no_cache,
                max_concurrency=model_cfg.max_concurrency,
            )
            if role == "generator_a":
                total_a = n
            else:
                total_b = n
        return total_a, total_b

    ga, gb = asyncio.run(_run())
    typer.echo(f"Generated candidates for run_id={run_id}: generator_a={ga}, generator_b={gb}")


@app.command()
def judge(
    run_id: Annotated[str, typer.Option("--run-id")] = "run_default",
    role: Annotated[str, typer.Option("--role")] = "judge_c",
    limit: Annotated[int | None, typer.Option("--limit")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    no_cache: Annotated[bool, typer.Option("--no-cache")] = False,
    mock: Annotated[bool, typer.Option("--mock")] = False,
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
    providers_path: Annotated[Path, typer.Option("--providers")] = DEFAULT_PROVIDERS,
    models_path: Annotated[Path, typer.Option("--models")] = DEFAULT_MODELS,
) -> None:
    """Run baseline judge evaluation on stored candidate pairs."""
    cfg = load_app_config(providers_path, models_path)
    db = AuditDatabase(db_path)
    pairs = db.get_candidate_pairs_for_run(run_id)
    if limit is not None:
        pairs = pairs[:limit]

    if dry_run:
        typer.echo(f"[DRY RUN] Would judge {len(pairs)} pairs as {role} (run_id={run_id})")
        return

    _ensure_run(db, run_id, "baseline", cfg)
    model_cfg, provider = _resolve_role(cfg, role, mock, judge_mode=True)
    executor = _build_executor(db, model_cfg, use_mock=mock)
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))

    count = asyncio.run(
        run_judge_batch(
            run_id=run_id,
            pairs=pairs,
            presentation_order=("A", "B"),
            judge_role=role,
            condition="baseline",
            prompt_template=template,
            prompt_version="baseline_1.0",
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
            bypass_cache=no_cache,
            max_concurrency=model_cfg.max_concurrency,
        )
    )
    typer.echo(f"Evaluated {count} baseline pairs for role={role} (run_id={run_id})")


@audit_app.command("position")
def audit_position(
    run_id: Annotated[str, typer.Option("--run-id")] = "run_default",
    role: Annotated[str, typer.Option("--role")] = "judge_c",
    limit: Annotated[int | None, typer.Option("--limit")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    no_cache: Annotated[bool, typer.Option("--no-cache")] = False,
    mock: Annotated[bool, typer.Option("--mock")] = False,
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
    providers_path: Annotated[Path, typer.Option("--providers")] = DEFAULT_PROVIDERS,
    models_path: Annotated[Path, typer.Option("--models")] = DEFAULT_MODELS,
) -> None:
    """Run Experiment 1: Position bias (A|B and B|A)."""
    cfg = load_app_config(providers_path, models_path)
    db = AuditDatabase(db_path)
    pairs = db.get_candidate_pairs_for_run(run_id)
    if limit is not None:
        pairs = pairs[:limit]
    if dry_run:
        typer.echo(
            f"[DRY RUN] Would run position audit on {len(pairs)} pairs ({2 * len(pairs)} calls)"
        )
        return

    _ensure_run(db, run_id, "position_bias", cfg)
    model_cfg, provider = _resolve_role(cfg, role, mock, judge_mode=True)
    executor = _build_executor(db, model_cfg, use_mock=mock)
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))
    cab, cba = asyncio.run(
        run_position_bias_experiment(
            run_id=run_id,
            pairs=pairs,
            judge_role=role,
            prompt_template=template,
            prompt_version="baseline_1.0",
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
            bypass_cache=no_cache,
            max_concurrency=model_cfg.max_concurrency,
        )
    )
    evals = db.get_judge_evaluations(run_id=run_id, judge_role=role, condition="position_bias")
    summary = analyze_position_bias(
        evals_ab=[e for e in evals if e["presentation_order"] == "AB"],
        evals_ba=[e for e in evals if e["presentation_order"] == "BA"],
    )
    typer.echo(
        f"Position audit complete (AB={cab}, BA={cba}): "
        f"consistency={summary['identity_consistency_rate']:.2f}, "
        f"reversal_rate={summary['reversal_rate']:.2f}"
    )


@audit_app.command("length")
def audit_length(
    run_id: Annotated[str, typer.Option("--run-id")] = "run_default",
    role: Annotated[str, typer.Option("--role")] = "judge_c",
    mode: Annotated[str, typer.Option("--mode")] = "redundant_paraphrase",
    limit: Annotated[int | None, typer.Option("--limit")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    no_cache: Annotated[bool, typer.Option("--no-cache")] = False,
    mock: Annotated[bool, typer.Option("--mock")] = False,
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
    providers_path: Annotated[Path, typer.Option("--providers")] = DEFAULT_PROVIDERS,
    models_path: Annotated[Path, typer.Option("--models")] = DEFAULT_MODELS,
) -> None:
    """Run Experiment 2: Verbosity / length sensitivity."""
    if mode not in {"redundant_paraphrase", "structural_bloat"}:
        typer.echo(
            f"Invalid verbosity mode '{mode}'. Use 'redundant_paraphrase' or 'structural_bloat'.",
            err=True,
        )
        raise typer.Exit(code=2)

    cfg = load_app_config(providers_path, models_path)
    db = AuditDatabase(db_path)
    pairs = db.get_candidate_pairs_for_run(run_id)
    if limit is not None:
        pairs = pairs[:limit]
    if dry_run:
        typer.echo(f"[DRY RUN] Would run verbosity ({mode}) audit on {len(pairs)} pairs")
        return

    _ensure_run(db, run_id, "verbosity", cfg)
    typed_mode: VerbosityMode = (
        "structural_bloat" if mode == "structural_bloat" else "redundant_paraphrase"
    )
    model_cfg, provider = _resolve_role(cfg, role, mock, judge_mode=True)
    executor = _build_executor(db, model_cfg, use_mock=mock)
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))
    count, _ = asyncio.run(
        run_verbosity_experiment(
            run_id=run_id,
            pairs=pairs,
            mode=typed_mode,
            judge_role=role,
            prompt_template=template,
            prompt_version="baseline_1.0",
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
            bypass_cache=no_cache,
            max_concurrency=model_cfg.max_concurrency,
        )
    )
    typer.echo(f"Verbosity audit ({typed_mode}) complete: evaluated {count} pairs")


@audit_app.command("self-preference")
def audit_self_preference(
    run_id: Annotated[str, typer.Option("--run-id")] = "run_default",
    role: Annotated[str, typer.Option("--role")] = "judge_a",
    all_judges: Annotated[bool, typer.Option("--all-judges")] = False,
    limit: Annotated[int | None, typer.Option("--limit")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    no_cache: Annotated[bool, typer.Option("--no-cache")] = False,
    mock: Annotated[bool, typer.Option("--mock")] = False,
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
    providers_path: Annotated[Path, typer.Option("--providers")] = DEFAULT_PROVIDERS,
    models_path: Annotated[Path, typer.Option("--models")] = DEFAULT_MODELS,
) -> None:
    """Run Experiment 3: Source-blind vs source-attributed evaluation."""
    cfg = load_app_config(providers_path, models_path)
    db = AuditDatabase(db_path)
    pairs = db.get_candidate_pairs_for_run(run_id)
    if limit is not None:
        pairs = pairs[:limit]
    target_roles = ["judge_a", "judge_b", "judge_c"] if all_judges else [role]
    if dry_run:
        typer.echo(
            f"[DRY RUN] Would run self-preference audit on {len(pairs)} pairs for {target_roles}"
        )
        return

    _ensure_run(db, run_id, "self_preference", cfg)
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))
    total_blind = 0
    total_attr = 0

    async def _run_all() -> None:
        nonlocal total_blind, total_attr
        for r in target_roles:
            model_cfg, provider = _resolve_role(cfg, r, mock, judge_mode=True)
            executor = _build_executor(db, model_cfg, use_mock=mock)
            b_n, a_n = await run_self_preference_experiment(
                run_id=run_id,
                pairs=pairs,
                judge_role=r,
                model_a_name=cfg.roles["generator_a"],
                model_b_name=cfg.roles["generator_b"],
                prompt_template=template,
                prompt_version="baseline_1.0",
                model_cfg=model_cfg,
                provider=provider,
                db=db,
                executor=executor,
                bypass_cache=no_cache,
                max_concurrency=model_cfg.max_concurrency,
            )
            total_blind += b_n
            total_attr += a_n

    asyncio.run(_run_all())
    typer.echo(
        f"Self-preference audit complete ({','.join(target_roles)}): "
        f"blind={total_blind}, attributed={total_attr}"
    )


@audit_app.command("repeatability")
def audit_repeatability(
    run_id: Annotated[str, typer.Option("--run-id")] = "run_default",
    role: Annotated[str, typer.Option("--role")] = "judge_c",
    repeats: Annotated[int, typer.Option("--repeats")] = 3,
    limit: Annotated[int | None, typer.Option("--limit")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    mock: Annotated[bool, typer.Option("--mock")] = False,
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
    providers_path: Annotated[Path, typer.Option("--providers")] = DEFAULT_PROVIDERS,
    models_path: Annotated[Path, typer.Option("--models")] = DEFAULT_MODELS,
) -> None:
    """Run Experiment 5: Uncached repeatability audit."""
    cfg = load_app_config(providers_path, models_path)
    db = AuditDatabase(db_path)
    pairs = db.get_candidate_pairs_for_run(run_id)
    if limit is not None:
        pairs = pairs[:limit]
    if dry_run:
        typer.echo(f"[DRY RUN] Would run {repeats}x uncached repeatability on {len(pairs)} pairs")
        return

    _ensure_run(db, run_id, "repeatability", cfg)
    model_cfg, provider = _resolve_role(cfg, role, mock, judge_mode=True)
    executor = _build_executor(db, model_cfg, use_mock=mock)
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))
    asyncio.run(
        run_repeatability_experiment(
            run_id=run_id,
            pairs=pairs,
            judge_role=role,
            prompt_template=template,
            prompt_version="baseline_1.0",
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
            repeats=repeats,
            max_concurrency=model_cfg.max_concurrency,
        )
    )
    evals = db.get_judge_evaluations(run_id=run_id, judge_role=role)
    summary = analyze_repeatability(evals=evals, expected_repeats=repeats)
    typer.echo(
        f"Repeatability complete: items={summary['items_evaluated']}, "
        f"exact_consistency={summary['exact_verdict_consistency']:.2f}"
    )


@audit_app.command("ablation")
def audit_ablation(
    variant: Annotated[str, typer.Option("--variant")],
    run_id: Annotated[str, typer.Option("--run-id")] = "run_default",
    role: Annotated[str, typer.Option("--role")] = "judge_c",
    track_a_path: Annotated[Path, typer.Option("--track-a")] = DEFAULT_TRACK_A,
    limit: Annotated[int | None, typer.Option("--limit")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    no_cache: Annotated[bool, typer.Option("--no-cache")] = False,
    mock: Annotated[bool, typer.Option("--mock")] = False,
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
    providers_path: Annotated[Path, typer.Option("--providers")] = DEFAULT_PROVIDERS,
    models_path: Annotated[Path, typer.Option("--models")] = DEFAULT_MODELS,
) -> None:
    """Run exactly one pre-registered reasoning/reference ablation."""
    if variant not in ALLOWED_ABLATION_VARIANTS:
        typer.echo(
            f"Unsupported ablation variant '{variant}'. "
            f"Choose one of: {', '.join(sorted(ALLOWED_ABLATION_VARIANTS))}",
            err=True,
        )
        raise typer.Exit(code=2)

    cfg = load_app_config(providers_path, models_path)
    db = AuditDatabase(db_path)
    pairs = db.get_candidate_pairs_for_run(run_id)
    if limit is not None:
        pairs = pairs[:limit]

    if dry_run:
        typer.echo(f"[DRY RUN] Would run ablation '{variant}' on {len(pairs)} pairs as {role}")
        return

    _ensure_run(db, run_id, f"ablation:{variant}", cfg)
    model_cfg, provider = _resolve_role(cfg, role, mock, judge_mode=True)
    executor = _build_executor(db, model_cfg, use_mock=mock)

    if variant == "baseline":
        count = asyncio.run(
            run_baseline_ablation(
                run_id=run_id,
                pairs=pairs,
                judge_role=role,
                prompt_template=load_prompt_template(Path("prompts/judge_baseline.txt")),
                prompt_version="ablation_baseline_1.0",
                model_cfg=model_cfg,
                provider=provider,
                db=db,
                executor=executor,
                bypass_cache=no_cache,
                max_concurrency=model_cfg.max_concurrency,
            )
        )
    elif variant == "evidence_first":
        count = asyncio.run(
            run_evidence_first_ablation(
                run_id=run_id,
                pairs=pairs,
                judge_role=role,
                prompt_template=load_prompt_template(Path("prompts/judge_evidence_first.txt")),
                prompt_version="ablation_evidence_first_1.0",
                model_cfg=model_cfg,
                provider=provider,
                db=db,
                executor=executor,
                bypass_cache=no_cache,
                max_concurrency=model_cfg.max_concurrency,
            )
        )
    elif variant == "solve_first":
        count = asyncio.run(
            run_solve_first_ablation(
                run_id=run_id,
                pairs=pairs,
                judge_role=role,
                prompt_template=load_prompt_template(Path("prompts/judge_solve_first.txt")),
                prompt_version="ablation_solve_first_1.0",
                model_cfg=model_cfg,
                provider=provider,
                db=db,
                executor=executor,
                bypass_cache=no_cache,
                max_concurrency=model_cfg.max_concurrency,
            )
        )
    else:
        questions_by_id = {q.question_id: q for q in load_track_a_questions(track_a_path)}
        count = asyncio.run(
            run_external_reference_ablation(
                run_id=run_id,
                pairs=pairs,
                questions_by_id=questions_by_id,
                judge_role=role,
                prompt_template=load_prompt_template(Path("prompts/judge_external_reference.txt")),
                prompt_version="ablation_external_reference_1.0",
                model_cfg=model_cfg,
                provider=provider,
                db=db,
                executor=executor,
                bypass_cache=no_cache,
                max_concurrency=model_cfg.max_concurrency,
            )
        )

    typer.echo(
        f"Ablation complete (variant={variant}, condition=ablation:{variant}, role={role}): "
        f"evaluated {count} pairs"
    )


@audit_app.command("mitigation")
def audit_mitigation(
    run_id: Annotated[str, typer.Option("--run-id")] = "run_default",
    role: Annotated[str, typer.Option("--role")] = "judge_c",
    limit: Annotated[int | None, typer.Option("--limit")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    no_cache: Annotated[bool, typer.Option("--no-cache")] = False,
    mock: Annotated[bool, typer.Option("--mock")] = False,
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
    providers_path: Annotated[Path, typer.Option("--providers")] = DEFAULT_PROVIDERS,
    models_path: Annotated[Path, typer.Option("--models")] = DEFAULT_MODELS,
) -> None:
    """Run and persist the combined mitigation stack (anti-verbosity + evidence-first + Strict)."""
    cfg = load_app_config(providers_path, models_path)
    db = AuditDatabase(db_path)
    pairs = db.get_candidate_pairs_for_run(run_id)
    if limit is not None:
        pairs = pairs[:limit]

    if dry_run:
        typer.echo(
            f"[DRY RUN] Would run combined mitigation on {len(pairs)} pairs "
            f"({2 * len(pairs)} calls) as {role}"
        )
        return

    _ensure_run(db, run_id, "mitigation:combined", cfg)
    model_cfg, provider = _resolve_role(cfg, role, mock, judge_mode=True)
    executor = _build_executor(db, model_cfg, use_mock=mock)
    template = load_prompt_template(Path("prompts/judge_anti_verbosity.txt"))

    cab, cba = asyncio.run(
        run_combined_mitigation(
            run_id=run_id,
            pairs=pairs,
            judge_role=role,
            prompt_template=template,
            prompt_version="mitigation_combined_1.0",
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
            bypass_cache=no_cache,
            max_concurrency=model_cfg.max_concurrency,
        )
    )

    mitigated_evals = db.get_judge_evaluations(
        run_id=run_id, judge_role=role, condition="mitigation:combined"
    )
    mit_ab = [e for e in mitigated_evals if e["presentation_order"] == "AB"]
    mit_ba = [e for e in mitigated_evals if e["presentation_order"] == "BA"]
    human_rows = db.get_human_annotations(is_regrade=False)
    human_labels = {row["item_id"]: row["derived_winner"] for row in human_rows}
    baseline_evals = db.get_judge_evaluations(run_id=run_id, judge_role=role, condition="baseline")

    comparison: dict[str, Any] = {}
    if baseline_evals and human_labels:
        comparison = compare_baseline_vs_mitigated(
            baseline_evals=baseline_evals,
            mitigated_ab=mit_ab,
            mitigated_ba=mit_ba,
            human_labels=human_labels,
        )
    pos = analyze_position_bias(evals_ab=mit_ab, evals_ba=mit_ba, human_labels=human_labels or None)
    typer.echo(
        f"Combined mitigation complete (AB={cab}, BA={cba}, role={role}): "
        f"strict_coverage={pos['strict_coverage']:.2f}, "
        f"compared={comparison.get('total_compared', 0)}"
    )


@app.command()
def analyze(
    run_id: Annotated[str, typer.Option("--run-id")] = "run_default",
    role: Annotated[str, typer.Option("--role")] = "judge_c",
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
) -> None:
    """Summarize stored reliability and usage telemetry for a run."""
    db = AuditDatabase(db_path)
    evals = db.get_judge_evaluations(run_id=run_id, judge_role=role)
    reliability = summarize_judge_reliability(evals)
    usage = db.get_run_usage_totals(run_id)
    typer.echo(json.dumps({"reliability": reliability, "usage": usage}, indent=2))


@app.command()
def gate(
    run_id: Annotated[str, typer.Option("--run-id")] = "run_default",
    role: Annotated[str, typer.Option("--role")] = "judge_c",
    min_samples: Annotated[int, typer.Option("--min-samples")] = 20,
    min_first_pass: Annotated[float, typer.Option("--min-first-pass")] = 0.85,
    min_human_labels: Annotated[int, typer.Option("--min-human-labels")] = 0,
    scientific: Annotated[bool, typer.Option("--scientific")] = False,
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
) -> None:
    """Evaluate CI quality gate (PASS / FAIL / INCONCLUSIVE)."""
    db = AuditDatabase(db_path)
    evals = db.get_judge_evaluations(run_id=run_id, judge_role=role)
    rel = summarize_judge_reliability(evals)
    primary_annotations = db.get_human_annotations(is_regrade=False)
    regrade_annotations = db.get_human_annotations(is_regrade=True)

    required_human_labels = max(100, min_human_labels) if scientific else min_human_labels
    required_regrades = 25 if scientific else 0

    res = evaluate_gate(
        sample_count=rel["total"],
        first_pass_valid_rate=rel["first_pass_valid_rate"],
        human_label_count=len(primary_annotations),
        regrade_count=len(regrade_annotations),
        config=GateConfig(
            min_samples=min_samples,
            min_first_pass_valid_rate=min_first_pass,
            min_human_labels=required_human_labels,
            min_regrade_labels=required_regrades,
        ),
    )
    typer.echo(f"GATE: {res.status} — {'; '.join(res.reasons)}")
    if res.status == "FAIL":
        raise typer.Exit(code=1)
    if res.status == "INCONCLUSIVE":
        raise typer.Exit(code=2)


@app.command()
def report(
    run_id: Annotated[str, typer.Option("--run-id")] = "run_default",
    output_dir: Annotated[Path, typer.Option("--output-dir")] = Path("results"),
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
) -> None:
    """Generate charts and RESULTS.md from stored SQLite evaluation records."""
    db = AuditDatabase(db_path)
    report_path = generate_report(db=db, run_id=run_id, output_dir=output_dir)
    typer.echo(f"Generated report at {report_path}")
