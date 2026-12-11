"""Typer CLI for the LLM-as-a-Judge Audit evaluation framework."""

import asyncio
import json
from pathlib import Path
from typing import Annotated

import typer

from judge_audit.application.analytics import (
    analyze_run,
    evaluate_run_gate,
    generate_run_report,
)
from judge_audit.application.datasets import validate_datasets
from judge_audit.application.experiments import (
    ALLOWED_ABLATION_VARIANTS,
    ALLOWED_VERBOSITY_MODES,
    run_ablation_audit,
    run_baseline_judging,
    run_generation,
    run_mitigation_audit,
    run_position_audit,
    run_repeatability_audit,
    run_self_preference_audit,
    run_track_b_judging,
    run_verbosity_audit,
)
from judge_audit.application.models import list_models_and_roles, run_preflight
from judge_audit.application.runs import init_database
from judge_audit.application.runtime import (
    DEFAULT_DB,
    DEFAULT_MODELS,
    DEFAULT_PROVIDERS,
    DEFAULT_TRACK_A,
    DEFAULT_TRACK_B,
)
from judge_audit.config import load_dotenv
from judge_audit.datasets.track_a import load_track_a_questions
from judge_audit.infrastructure.db import AuditDatabase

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


@app.command()
def init(
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
) -> None:
    """Initialize local SQLite database schema."""
    init_database(db_path=db_path)
    typer.echo(f"Initialized SQLite database at {db_path}")


@models_app.command("list")
def models_list(
    providers_path: Annotated[Path, typer.Option("--providers")] = DEFAULT_PROVIDERS,
    models_path: Annotated[Path, typer.Option("--models")] = DEFAULT_MODELS,
) -> None:
    """List configured models and role assignments."""
    registry = list_models_and_roles(providers_path=providers_path, models_path=models_path)
    typer.echo("Configured Models:")
    for key, m in registry["models"].items():
        typer.echo(f"  - {key}: {m['provider']}/{m['model_id']} (family={m['model_family']})")
    typer.echo("Role Assignments:")
    for role, key in registry["roles"].items():
        typer.echo(f"  - {role} -> {key}")


@models_app.command("preflight")
def models_preflight(
    role: Annotated[str | None, typer.Option("--role")] = None,
    mock: Annotated[bool, typer.Option("--mock")] = False,
    providers_path: Annotated[Path, typer.Option("--providers")] = DEFAULT_PROVIDERS,
    models_path: Annotated[Path, typer.Option("--models")] = DEFAULT_MODELS,
) -> None:
    """Verify strict-schema compatibility and returned model identity for configured roles."""
    outcomes = asyncio.run(
        run_preflight(
            providers_path=providers_path,
            models_path=models_path,
            role=role,
            use_mock=mock,
        )
    )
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
        summary = validate_datasets(
            track_a_path=track_a_path,
            track_b_path=track_b_path,
            expected_per_category=expected_per_category,
        )
    except (FileNotFoundError, ValueError) as exc:
        typer.echo(f"Validation failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(f"Track A valid: {summary.track_a_count} items ({summary.track_a_categories})")
    typer.echo(
        f"Track B valid: {summary.track_b_count} comparisons across "
        f"{summary.track_b_unique_questions} unique questions"
    )


def _preview_pair_count(db_path: Path, run_id: str, limit: int | None) -> int:
    pairs = AuditDatabase(db_path).get_candidate_pairs_for_run(run_id)
    return len(pairs[:limit]) if limit is not None else len(pairs)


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
    if dry_run:
        questions = load_track_a_questions(track_a_path)
        count = len(questions[:limit]) if limit is not None else len(questions)
        typer.echo(
            f"[DRY RUN] Would generate for {count} questions × 2 generators "
            f"(run_id={run_id}, no_cache={no_cache})"
        )
        return

    counts = asyncio.run(
        run_generation(
            run_id=run_id,
            track_a_path=track_a_path,
            db_path=db_path,
            providers_path=providers_path,
            models_path=models_path,
            limit=limit,
            no_cache=no_cache,
            use_mock=mock,
        )
    )
    typer.echo(
        f"Generated candidates for run_id={run_id}: "
        f"generator_a={counts['generator_a']}, generator_b={counts['generator_b']}"
    )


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
    if dry_run:
        n = _preview_pair_count(db_path, run_id, limit)
        typer.echo(f"[DRY RUN] Would judge {n} pairs as {role} (run_id={run_id})")
        return

    count = asyncio.run(
        run_baseline_judging(
            run_id=run_id,
            role=role,
            db_path=db_path,
            providers_path=providers_path,
            models_path=models_path,
            limit=limit,
            no_cache=no_cache,
            use_mock=mock,
        )
    )
    typer.echo(f"Evaluated {count} baseline pairs for role={role} (run_id={run_id})")


@app.command("track-b")
def track_b(
    run_id: Annotated[str, typer.Option("--run-id")] = "track_b_run",
    role: Annotated[str, typer.Option("--role")] = "judge_c",
    track_b_path: Annotated[Path, typer.Option("--track-b")] = DEFAULT_TRACK_B,
    limit: Annotated[int | None, typer.Option("--limit")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    no_cache: Annotated[bool, typer.Option("--no-cache")] = False,
    mock: Annotated[bool, typer.Option("--mock")] = False,
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
    providers_path: Annotated[Path, typer.Option("--providers")] = DEFAULT_PROVIDERS,
    models_path: Annotated[Path, typer.Option("--models")] = DEFAULT_MODELS,
) -> None:
    """Evaluate Track B (MT-Bench human-judgment) comparisons with a judge role."""
    from judge_audit.datasets.mt_bench import load_track_b_sample

    if dry_run:
        items = load_track_b_sample(track_b_path)
        count = len(items[:limit]) if limit is not None else len(items)
        typer.echo(f"[DRY RUN] Would judge {count} Track B pairs as {role} (run_id={run_id})")
        return

    count = asyncio.run(
        run_track_b_judging(
            run_id=run_id,
            role=role,
            track_b_path=track_b_path,
            db_path=db_path,
            providers_path=providers_path,
            models_path=models_path,
            limit=limit,
            no_cache=no_cache,
            use_mock=mock,
        )
    )
    typer.echo(f"Evaluated {count} Track B pairs for role={role} (run_id={run_id})")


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
    if dry_run:
        n = _preview_pair_count(db_path, run_id, limit)
        typer.echo(f"[DRY RUN] Would run position audit on {n} pairs ({2 * n} calls)")
        return

    res = asyncio.run(
        run_position_audit(
            run_id=run_id,
            role=role,
            db_path=db_path,
            providers_path=providers_path,
            models_path=models_path,
            limit=limit,
            no_cache=no_cache,
            use_mock=mock,
        )
    )
    summary = res["summary"]
    typer.echo(
        f"Position audit complete (AB={res['count_ab']}, BA={res['count_ba']}): "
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
    if mode not in ALLOWED_VERBOSITY_MODES:
        typer.echo(
            f"Invalid verbosity mode '{mode}'. Use 'redundant_paraphrase' or 'structural_bloat'.",
            err=True,
        )
        raise typer.Exit(code=2)

    if dry_run:
        n = _preview_pair_count(db_path, run_id, limit)
        typer.echo(f"[DRY RUN] Would run verbosity ({mode}) audit on {n} pairs")
        return

    count = asyncio.run(
        run_verbosity_audit(
            run_id=run_id,
            role=role,
            mode=mode,
            db_path=db_path,
            providers_path=providers_path,
            models_path=models_path,
            limit=limit,
            no_cache=no_cache,
            use_mock=mock,
        )
    )
    typer.echo(f"Verbosity audit ({mode}) complete: evaluated {count} pairs")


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
    target_roles = ["judge_a", "judge_b", "judge_c"] if all_judges else [role]
    if dry_run:
        n = _preview_pair_count(db_path, run_id, limit)
        typer.echo(f"[DRY RUN] Would run self-preference audit on {n} pairs for {target_roles}")
        return

    res = asyncio.run(
        run_self_preference_audit(
            run_id=run_id,
            role=role,
            all_judges=all_judges,
            db_path=db_path,
            providers_path=providers_path,
            models_path=models_path,
            limit=limit,
            no_cache=no_cache,
            use_mock=mock,
        )
    )
    typer.echo(
        f"Self-preference audit complete ({','.join(res['roles'])}): "
        f"blind={res['blind_count']}, attributed={res['attributed_count']}"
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
    if dry_run:
        n = _preview_pair_count(db_path, run_id, limit)
        typer.echo(f"[DRY RUN] Would run {repeats}x uncached repeatability on {n} pairs")
        return

    summary = asyncio.run(
        run_repeatability_audit(
            run_id=run_id,
            role=role,
            repeats=repeats,
            db_path=db_path,
            providers_path=providers_path,
            models_path=models_path,
            limit=limit,
            use_mock=mock,
        )
    )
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

    if dry_run:
        n = _preview_pair_count(db_path, run_id, limit)
        typer.echo(f"[DRY RUN] Would run ablation '{variant}' on {n} pairs as {role}")
        return

    count = asyncio.run(
        run_ablation_audit(
            variant=variant,
            run_id=run_id,
            role=role,
            track_a_path=track_a_path,
            db_path=db_path,
            providers_path=providers_path,
            models_path=models_path,
            limit=limit,
            no_cache=no_cache,
            use_mock=mock,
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
    if dry_run:
        n = _preview_pair_count(db_path, run_id, limit)
        typer.echo(
            f"[DRY RUN] Would run combined mitigation on {n} pairs ({2 * n} calls) as {role}"
        )
        return

    res = asyncio.run(
        run_mitigation_audit(
            run_id=run_id,
            role=role,
            db_path=db_path,
            providers_path=providers_path,
            models_path=models_path,
            limit=limit,
            no_cache=no_cache,
            use_mock=mock,
        )
    )
    typer.echo(
        f"Combined mitigation complete (AB={res['count_ab']}, BA={res['count_ba']}, role={role}): "
        f"strict_coverage={res['strict_coverage']:.2f}, "
        f"compared={res['total_compared']}"
    )


@app.command()
def analyze(
    run_id: Annotated[str, typer.Option("--run-id")] = "run_default",
    role: Annotated[str, typer.Option("--role")] = "judge_c",
    db_path: Annotated[Path, typer.Option("--db-path")] = DEFAULT_DB,
) -> None:
    """Summarize stored reliability and usage telemetry for a run."""
    res = analyze_run(db_path=db_path, run_id=run_id, role=role)
    payload: dict[str, object] = {"reliability": res["reliability"], "usage": res["usage"]}
    if res.get("agreement_track_a") is not None:
        payload["agreement_track_a"] = res["agreement_track_a"]
    if res.get("agreement_track_b") is not None:
        payload["agreement_track_b"] = res["agreement_track_b"]
    typer.echo(json.dumps(payload, indent=2))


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
    res = evaluate_run_gate(
        db_path=db_path,
        run_id=run_id,
        role=role,
        min_samples=min_samples,
        min_first_pass=min_first_pass,
        min_human_labels=min_human_labels,
        scientific=scientific,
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
    report_path = generate_run_report(db_path=db_path, run_id=run_id, output_dir=output_dir)
    typer.echo(f"Generated report at {report_path}")
