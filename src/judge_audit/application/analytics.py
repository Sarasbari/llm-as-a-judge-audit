"""Analytics, CI gate, and report-generation application services."""

from pathlib import Path
from typing import Any

from judge_audit.datasets.mt_bench import compute_track_b_agreement
from judge_audit.evaluation.gate import GateConfig, GateResult, evaluate_gate
from judge_audit.evaluation.judge import summarize_judge_reliability
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.metrics.stats import cohens_kappa, raw_agreement, wilson_interval
from judge_audit.reporting.markdown import generate_report


def analyze_run(
    *,
    db_path: Path,
    run_id: str,
    role: str = "judge_c",
) -> dict[str, Any]:
    """Summarize stored reliability, human agreement, and usage telemetry for a run."""
    db = AuditDatabase(db_path)
    evals = db.get_judge_evaluations(run_id=run_id, judge_role=role)
    reliability = summarize_judge_reliability(evals)
    usage = db.get_run_usage_totals(run_id)
    role_usage = db.get_role_usage_and_latency(run_id)

    human_rows = db.get_human_annotations(is_regrade=False)
    human_labels = {row["item_id"]: row["derived_winner"] for row in human_rows}
    baseline = [
        e for e in evals if e["condition"] == "baseline" and e["derived_winner"] is not None
    ]
    paired = [e for e in baseline if e["item_id"] in human_labels]

    agreement_summary: dict[str, Any] | None = None
    if paired:
        y_true = [human_labels[e["item_id"]] for e in paired]
        y_pred = [str(e["derived_winner"]) for e in paired]
        agr = raw_agreement(y_true, y_pred)
        _, ci_low, ci_high = wilson_interval(
            sum(t == p for t, p in zip(y_true, y_pred, strict=True)),
            len(y_true),
        )
        agreement_summary = {
            "sample_size": len(paired),
            "raw_agreement": agr,
            "wilson_ci95": [ci_low, ci_high],
            "cohens_kappa": cohens_kappa(y_true, y_pred),
        }

    track_b_items = db.get_items_by_track("track_b")
    track_b_summary = (
        compute_track_b_agreement(evals=evals, track_b_items=track_b_items)
        if track_b_items
        else None
    )

    return {
        "run_id": run_id,
        "role": role,
        "reliability": reliability,
        "usage": usage,
        "role_usage": role_usage,
        "agreement_track_a": agreement_summary,
        "agreement_track_b": track_b_summary,
    }


def evaluate_run_gate(
    *,
    db_path: Path,
    run_id: str,
    role: str = "judge_c",
    min_samples: int = 20,
    min_first_pass: float = 0.85,
    min_human_labels: int = 0,
    scientific: bool = False,
) -> GateResult:
    """Evaluate evidence-based CI gate for a run."""
    db = AuditDatabase(db_path)
    evals = db.get_judge_evaluations(run_id=run_id, judge_role=role)
    rel = summarize_judge_reliability(evals)
    primary_annotations = db.get_human_annotations(is_regrade=False)
    regrade_annotations = db.get_human_annotations(is_regrade=True)

    required_human_labels = max(100, min_human_labels) if scientific else min_human_labels
    required_regrades = 25 if scientific else 0

    return evaluate_gate(
        sample_count=int(rel["total"]),
        first_pass_valid_rate=float(rel["first_pass_valid_rate"]),
        human_label_count=len(primary_annotations),
        regrade_count=len(regrade_annotations),
        config=GateConfig(
            min_samples=min_samples,
            min_first_pass_valid_rate=min_first_pass,
            min_human_labels=required_human_labels,
            min_regrade_labels=required_regrades,
        ),
    )


def generate_run_report(
    *,
    db_path: Path,
    run_id: str,
    output_dir: Path,
) -> Path:
    """Generate markdown report and charts for a run."""
    db = AuditDatabase(db_path)
    return generate_report(db=db, run_id=run_id, output_dir=output_dir)
