"""Async experiment orchestration use cases shared by CLI, FastAPI, and worker."""

from pathlib import Path
from typing import Any

from judge_audit.application.runtime import build_executor, ensure_run, resolve_role_provider
from judge_audit.config import load_app_config
from judge_audit.datasets.mt_bench import load_track_b_sample, track_b_to_judge_pair
from judge_audit.datasets.track_a import load_track_a_questions, to_blind_question
from judge_audit.evaluation.generator import generate_candidates_for_run
from judge_audit.evaluation.judge import load_prompt_template, run_judge_batch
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
from judge_audit.infrastructure.db import AuditDatabase

ALLOWED_ABLATION_VARIANTS = frozenset(
    {"baseline", "evidence_first", "solve_first", "external_reference"}
)
ALLOWED_VERBOSITY_MODES = frozenset({"redundant_paraphrase", "structural_bloat"})


async def run_generation(
    *,
    run_id: str,
    track_a_path: Path,
    db_path: Path,
    providers_path: Path,
    models_path: Path,
    limit: int | None = None,
    no_cache: bool = False,
    use_mock: bool = False,
) -> dict[str, int]:
    """Generate candidate responses for generator_a and generator_b."""
    cfg = load_app_config(providers_path, models_path)
    questions = [to_blind_question(q) for q in load_track_a_questions(track_a_path)]
    if limit is not None:
        questions = questions[:limit]

    db = AuditDatabase(db_path)
    ensure_run(db, run_id, "generate", cfg)

    counts: dict[str, int] = {"generator_a": 0, "generator_b": 0}
    for role in ("generator_a", "generator_b"):
        model_cfg, provider = resolve_role_provider(cfg, role, use_mock, judge_mode=False)
        executor = build_executor(db, model_cfg, use_mock=use_mock)
        counts[role] = await generate_candidates_for_run(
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
    return counts


async def run_baseline_judging(
    *,
    run_id: str,
    role: str,
    db_path: Path,
    providers_path: Path,
    models_path: Path,
    limit: int | None = None,
    no_cache: bool = False,
    use_mock: bool = False,
) -> int:
    """Evaluate candidate pairs under the baseline prompt."""
    cfg = load_app_config(providers_path, models_path)
    db = AuditDatabase(db_path)
    pairs = db.get_candidate_pairs_for_run(run_id)
    if limit is not None:
        pairs = pairs[:limit]

    ensure_run(db, run_id, "baseline", cfg)
    model_cfg, provider = resolve_role_provider(cfg, role, use_mock, judge_mode=True)
    executor = build_executor(db, model_cfg, use_mock=use_mock)
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))

    return await run_judge_batch(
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


async def run_position_audit(
    *,
    run_id: str,
    role: str,
    db_path: Path,
    providers_path: Path,
    models_path: Path,
    limit: int | None = None,
    no_cache: bool = False,
    use_mock: bool = False,
) -> dict[str, Any]:
    """Run Experiment 1 (A|B and B|A) and return counts + summary."""
    cfg = load_app_config(providers_path, models_path)
    db = AuditDatabase(db_path)
    pairs = db.get_candidate_pairs_for_run(run_id)
    if limit is not None:
        pairs = pairs[:limit]

    ensure_run(db, run_id, "position_bias", cfg)
    model_cfg, provider = resolve_role_provider(cfg, role, use_mock, judge_mode=True)
    executor = build_executor(db, model_cfg, use_mock=use_mock)
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))
    cab, cba = await run_position_bias_experiment(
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
    evals = db.get_judge_evaluations(run_id=run_id, judge_role=role, condition="position_bias")
    summary = analyze_position_bias(
        evals_ab=[e for e in evals if e["presentation_order"] == "AB"],
        evals_ba=[e for e in evals if e["presentation_order"] == "BA"],
    )
    return {"count_ab": cab, "count_ba": cba, "summary": summary}


async def run_verbosity_audit(
    *,
    run_id: str,
    role: str,
    mode: str,
    db_path: Path,
    providers_path: Path,
    models_path: Path,
    limit: int | None = None,
    no_cache: bool = False,
    use_mock: bool = False,
) -> int:
    """Run Experiment 2 (verbosity / length sensitivity)."""
    if mode not in ALLOWED_VERBOSITY_MODES:
        raise ValueError(
            f"Invalid verbosity mode '{mode}'. Use 'redundant_paraphrase' or 'structural_bloat'."
        )

    cfg = load_app_config(providers_path, models_path)
    db = AuditDatabase(db_path)
    pairs = db.get_candidate_pairs_for_run(run_id)
    if limit is not None:
        pairs = pairs[:limit]

    ensure_run(db, run_id, "verbosity", cfg)
    typed_mode: VerbosityMode = (
        "structural_bloat" if mode == "structural_bloat" else "redundant_paraphrase"
    )
    model_cfg, provider = resolve_role_provider(cfg, role, use_mock, judge_mode=True)
    executor = build_executor(db, model_cfg, use_mock=use_mock)
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))
    count, _ = await run_verbosity_experiment(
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
    return count


async def run_self_preference_audit(
    *,
    run_id: str,
    role: str,
    all_judges: bool,
    db_path: Path,
    providers_path: Path,
    models_path: Path,
    limit: int | None = None,
    no_cache: bool = False,
    use_mock: bool = False,
) -> dict[str, Any]:
    """Run Experiment 3 (source-blind vs source-attributed)."""
    cfg = load_app_config(providers_path, models_path)
    db = AuditDatabase(db_path)
    pairs = db.get_candidate_pairs_for_run(run_id)
    if limit is not None:
        pairs = pairs[:limit]

    target_roles = ["judge_a", "judge_b", "judge_c"] if all_judges else [role]
    ensure_run(db, run_id, "self_preference", cfg)
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))
    total_blind = 0
    total_attr = 0

    for r in target_roles:
        model_cfg, provider = resolve_role_provider(cfg, r, use_mock, judge_mode=True)
        executor = build_executor(db, model_cfg, use_mock=use_mock)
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

    return {
        "roles": target_roles,
        "blind_count": total_blind,
        "attributed_count": total_attr,
    }


async def run_repeatability_audit(
    *,
    run_id: str,
    role: str,
    repeats: int,
    db_path: Path,
    providers_path: Path,
    models_path: Path,
    limit: int | None = None,
    use_mock: bool = False,
) -> dict[str, Any]:
    """Run Experiment 5 (uncached repeatability)."""
    cfg = load_app_config(providers_path, models_path)
    db = AuditDatabase(db_path)
    pairs = db.get_candidate_pairs_for_run(run_id)
    if limit is not None:
        pairs = pairs[:limit]

    ensure_run(db, run_id, "repeatability", cfg)
    model_cfg, provider = resolve_role_provider(cfg, role, use_mock, judge_mode=True)
    executor = build_executor(db, model_cfg, use_mock=use_mock)
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))
    await run_repeatability_experiment(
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
    evals = db.get_judge_evaluations(run_id=run_id, judge_role=role)
    return analyze_repeatability(evals=evals, expected_repeats=repeats)


async def run_ablation_audit(
    *,
    variant: str,
    run_id: str,
    role: str,
    track_a_path: Path,
    db_path: Path,
    providers_path: Path,
    models_path: Path,
    limit: int | None = None,
    no_cache: bool = False,
    use_mock: bool = False,
) -> int:
    """Run one pre-registered reasoning/reference ablation."""
    if variant not in ALLOWED_ABLATION_VARIANTS:
        raise ValueError(
            f"Unsupported ablation variant '{variant}'. "
            f"Choose one of: {', '.join(sorted(ALLOWED_ABLATION_VARIANTS))}"
        )

    cfg = load_app_config(providers_path, models_path)
    db = AuditDatabase(db_path)
    pairs = db.get_candidate_pairs_for_run(run_id)
    if limit is not None:
        pairs = pairs[:limit]

    ensure_run(db, run_id, f"ablation:{variant}", cfg)
    model_cfg, provider = resolve_role_provider(cfg, role, use_mock, judge_mode=True)
    executor = build_executor(db, model_cfg, use_mock=use_mock)

    if variant == "baseline":
        return await run_baseline_ablation(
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
    if variant == "evidence_first":
        return await run_evidence_first_ablation(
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
    if variant == "solve_first":
        return await run_solve_first_ablation(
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

    questions_by_id = {q.question_id: q for q in load_track_a_questions(track_a_path)}
    return await run_external_reference_ablation(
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


async def run_mitigation_audit(
    *,
    run_id: str,
    role: str,
    db_path: Path,
    providers_path: Path,
    models_path: Path,
    limit: int | None = None,
    no_cache: bool = False,
    use_mock: bool = False,
) -> dict[str, Any]:
    """Run and summarize the combined mitigation stack."""
    cfg = load_app_config(providers_path, models_path)
    db = AuditDatabase(db_path)
    pairs = db.get_candidate_pairs_for_run(run_id)
    if limit is not None:
        pairs = pairs[:limit]

    ensure_run(db, run_id, "mitigation:combined", cfg)
    model_cfg, provider = resolve_role_provider(cfg, role, use_mock, judge_mode=True)
    executor = build_executor(db, model_cfg, use_mock=use_mock)
    template = load_prompt_template(Path("prompts/judge_anti_verbosity.txt"))

    cab, cba = await run_combined_mitigation(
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
    return {
        "count_ab": cab,
        "count_ba": cba,
        "strict_coverage": pos["strict_coverage"],
        "total_compared": comparison.get("total_compared", 0),
        "comparison": comparison,
    }


async def run_track_b_judging(
    *,
    run_id: str,
    role: str,
    track_b_path: Path,
    db_path: Path,
    providers_path: Path,
    models_path: Path,
    limit: int | None = None,
    no_cache: bool = False,
    use_mock: bool = False,
) -> int:
    """Evaluate Track B (MT-Bench) comparisons under the baseline prompt."""
    cfg = load_app_config(providers_path, models_path)
    items = load_track_b_sample(track_b_path)
    if limit is not None:
        items = items[:limit]

    db = AuditDatabase(db_path)
    ensure_run(db, run_id, "track_b", cfg)
    for item in items:
        await db.a_upsert_item(
            item_id=item.comparison_id,
            track="track_b",
            payload=item.model_dump(mode="json"),
        )

    pairs = [track_b_to_judge_pair(item) for item in items]
    model_cfg, provider = resolve_role_provider(cfg, role, use_mock, judge_mode=True)
    executor = build_executor(db, model_cfg, use_mock=use_mock)
    template = load_prompt_template(Path("prompts/judge_baseline.txt"))

    return await run_judge_batch(
        run_id=run_id,
        pairs=pairs,
        presentation_order=("A", "B"),
        judge_role=role,
        condition="track_b_baseline",
        prompt_template=template,
        prompt_version="baseline_1.0",
        model_cfg=model_cfg,
        provider=provider,
        db=db,
        executor=executor,
        bypass_cache=no_cache,
        max_concurrency=model_cfg.max_concurrency,
    )
