"""Typer CLI for the LLM-as-a-Judge Audit evaluation framework."""

import asyncio
import json
from pathlib import Path
from typing import Annotated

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
    load_prompt_template,
    run_judge_batch,
    summarize_judge_reliability,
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
from judge_audit.infrastructure.executor import ResilientExecutor
from judge_audit.infrastructure.rate_limiter import AsyncRateLimiter
from judge_audit.providers import LLMProvider, MockProvider, build_provider
from judge_audit.providers.base import ProviderRequest
from judge_audit.reporting.markdown import generate_report

app = typer.Typer(help="LLM-as-a-Judge Audit CLI")
models_app = typer.Typer(help="Inspect configured models and roles")
data_app = typer.Typer(help="Validate and inspect Track A / Track B datasets")
audit_app = typer.Typer(help="Run controlled bias-audit experiments")

app.add_typer(models_app, name="models")
app.add_typer(data_app, name="data")
app.add_typer(audit_app, name="audit")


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
        return model_cfg, MockProvider(
            responder=_mock_judge_responder if judge_mode else None
        )
    return model_cfg, build_provider(provider_cfg)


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
            config_snapshot={"roles": cfg.roles},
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
    executor = ResilientExecutor(db=db, cache=ResponseCache(db))

    async def _run() -> tuple[int, int]:
        total_a = 0
        total_b = 0
        for role in ("generator_a", "generator_b"):
            model_cfg, provider = _resolve_role(cfg, role, mock, judge_mode=False)
            executor_rl = ResilientExecutor(
                db=db,
                cache=ResponseCache(db),
                rate_limiter=AsyncRateLimiter(max_concurrency=4, rpm=model_cfg.rpm_limit),
            )
            n = await generate_candidates_for_run(
                run_id=run_id,
                questions=questions,
                role=role,
                model_key=cfg.roles[role],
                model_cfg=model_cfg,
                provider=provider,
                db=db,
                executor=executor_rl if not mock else executor,
                bypass_cache=no_cache,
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

    model_cfg, provider = _resolve_role(cfg, role, mock, judge_mode=True)
    executor = ResilientExecutor(db=db, cache=ResponseCache(db))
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

    model_cfg, provider = _resolve_role(cfg, role, mock, judge_mode=True)
    executor = ResilientExecutor(db=db, cache=ResponseCache(db))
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
    cfg = load_app_config(providers_path, models_path)
    db = AuditDatabase(db_path)
    pairs = db.get_candidate_pairs_for_run(run_id)
    if limit is not None:
        pairs = pairs[:limit]
    if dry_run:
        typer.echo(f"[DRY RUN] Would run verbosity ({mode}) audit on {len(pairs)} pairs")
        return

    typed_mode: VerbosityMode = (
        "structural_bloat" if mode == "structural_bloat" else "redundant_paraphrase"
    )
    model_cfg, provider = _resolve_role(cfg, role, mock, judge_mode=True)
    executor = ResilientExecutor(db=db, cache=ResponseCache(db))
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
        )
    )
    typer.echo(f"Verbosity audit ({typed_mode}) complete: evaluated {count} pairs")


@audit_app.command("self-preference")
def audit_self_preference(
    run_id: Annotated[str, typer.Option("--run-id")] = "run_default",
    role: Annotated[str, typer.Option("--role")] = "judge_a",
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
    if dry_run:
        typer.echo(f"[DRY RUN] Would run self-preference audit on {len(pairs)} pairs")
        return

    model_cfg, provider = _resolve_role(cfg, role, mock, judge_mode=True)
    executor = ResilientExecutor(db=db, cache=ResponseCache(db))
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))
    blind_n, attr_n = asyncio.run(
        run_self_preference_experiment(
            run_id=run_id,
            pairs=pairs,
            judge_role=role,
            model_a_name=cfg.roles["generator_a"],
            model_b_name=cfg.roles["generator_b"],
            prompt_template=template,
            prompt_version="baseline_1.0",
            model_cfg=model_cfg,
            provider=provider,
            db=db,
            executor=executor,
            bypass_cache=no_cache,
        )
    )
    typer.echo(f"Self-preference audit complete: blind={blind_n}, attributed={attr_n}")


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
        typer.echo(
            f"[DRY RUN] Would run {repeats}x uncached repeatability on {len(pairs)} pairs"
        )
        return

    model_cfg, provider = _resolve_role(cfg, role, mock, judge_mode=True)
    executor = ResilientExecutor(db=db, cache=ResponseCache(db))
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
        )
    )
    evals = db.get_judge_evaluations(run_id=run_id, judge_role=role)
    summary = analyze_repeatability(evals=evals, expected_repeats=repeats)
    typer.echo(
        f"Repeatability complete: items={summary['items_evaluated']}, "
        f"exact_consistency={summary['exact_verdict_consistency']:.2f}"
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
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
) -> None:
    """Evaluate CI quality gate (PASS / FAIL / INCONCLUSIVE)."""
    db = AuditDatabase(db_path)
    evals = db.get_judge_evaluations(run_id=run_id, judge_role=role)
    rel = summarize_judge_reliability(evals)
    res = evaluate_gate(
        sample_count=rel["total"],
        first_pass_valid_rate=rel["first_pass_valid_rate"],
        config=GateConfig(min_samples=min_samples, min_first_pass_valid_rate=min_first_pass),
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
