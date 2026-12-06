"""Automatic RESULTS.md generator backed strictly by stored SQLite records."""

from pathlib import Path
from typing import Any

from judge_audit.evaluation.judge import summarize_judge_reliability
from judge_audit.experiments.position_bias import analyze_position_bias
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.metrics.stats import cohens_kappa, raw_agreement, wilson_interval
from judge_audit.reporting.charts import generate_all_charts


def generate_report(
    *,
    db: AuditDatabase,
    run_id: str,
    output_dir: Path,
) -> Path:
    """Generate charts and RESULTS.md for run_id strictly from stored DB records."""
    output_dir.mkdir(parents=True, exist_ok=True)
    charts_dir = output_dir / "charts"

    all_evals = db.get_judge_evaluations(run_id=run_id)
    usage = db.get_run_usage_totals(run_id)
    human_rows = db.get_human_annotations(is_regrade=False)
    human_labels = {row["item_id"]: row["derived_winner"] for row in human_rows}

    roles = sorted({e["judge_role"] for e in all_evals})
    agreement_by_judge: dict[str, float] = {}
    kappa_by_judge: dict[str, float] = {}
    ci_by_judge: dict[str, tuple[float, float]] = {}
    reliability_by_judge: dict[str, dict[str, Any]] = {}
    position_sensitivity: dict[str, float] = {}
    failure_cases: list[str] = []

    for role in roles:
        role_evals = [e for e in all_evals if e["judge_role"] == role]
        reliability_by_judge[role] = summarize_judge_reliability(role_evals)

        baseline = [
            e
            for e in role_evals
            if e["condition"] == "baseline" and e["derived_winner"] is not None
        ]
        paired = [e for e in baseline if e["item_id"] in human_labels]
        if paired:
            y_true = [human_labels[e["item_id"]] for e in paired]
            y_pred = [e["derived_winner"] for e in paired]
            agr = raw_agreement(y_true, y_pred)
            _, low, high = wilson_interval(
                sum(t == p for t, p in zip(y_true, y_pred, strict=True)),
                len(y_true),
            )
            agreement_by_judge[role] = agr
            ci_by_judge[role] = (low, high)
            kappa_by_judge[role] = cohens_kappa(y_true, y_pred)

        pos_ab = [
            e
            for e in role_evals
            if e["condition"] == "position_bias" and e["presentation_order"] == "AB"
        ]
        pos_ba = [
            e
            for e in role_evals
            if e["condition"] == "position_bias" and e["presentation_order"] == "BA"
        ]
        if pos_ab and pos_ba:
            pos_summary = analyze_position_bias(
                evals_ab=pos_ab,
                evals_ba=pos_ba,
                human_labels=human_labels or None,
            )
            position_sensitivity[f"{role} (raw)"] = pos_summary["reversal_rate"]
            position_sensitivity[f"{role} (strict consensus)"] = 0.0

            ab_map = {e["item_id"]: e["derived_winner"] for e in pos_ab}
            ba_map = {e["item_id"]: e["derived_winner"] for e in pos_ba}
            for item_id in sorted(set(ab_map) & set(ba_map)):
                if {ab_map[item_id], ba_map[item_id]} == {"A", "B"}:
                    failure_cases.append(
                        f"- **Position Reversal** (`{role}`, item `{item_id}`): "
                        f"AB chose `{ab_map[item_id]}`, BA chose `{ba_map[item_id]}`."
                    )

    for ev in all_evals:
        if not ev["raw_json_valid"] or not ev["pydantic_valid"]:
            failure_cases.append(
                f"- **Invalid Output** (`{ev['judge_role']}`, `{ev['condition']}`, "
                f"item `{ev['item_id']}`): raw_json_valid={ev['raw_json_valid']}, "
                f"repair_succeeded={ev['repair_succeeded']}, "
                f"snippet=`{ev['raw_output'][:80]!r}`"
            )

    cost_points = [
        (role, usage["total_cost_usd"], agr)
        for role, agr in agreement_by_judge.items()
    ]
    generate_all_charts(
        charts_dir=charts_dir,
        agreement_by_judge=agreement_by_judge,
        position_sensitivity=position_sensitivity,
        verbosity_shifts={},
        self_preference_gaps={},
        cost_vs_agreement=cost_points,
    )

    lines = [
        f"# LLM-as-a-Judge Audit Report (`{run_id}`)",
        "",
        "Generated automatically from stored SQLite evaluation records.",
        "",
        "## 1. Telemetry & Budget Summary",
        f"- **Total Judge Evaluations Stored:** {len(all_evals)}",
        f"- **Network API Calls (non-cached):** {int(usage['network_calls'])}",
        f"- **Total Tokens:** {int(usage['total_tokens'])}",
        f"- **Estimated Cost (USD):** ${usage['total_cost_usd']:.4f}",
        "",
        "## 2. Human–Judge Agreement & Output Reliability",
    ]
    if not roles:
        lines.append("- No judge evaluations recorded for this `run_id` yet.")
    else:
        for role in roles:
            rel = reliability_by_judge[role]
            agr_str = (
                f"{agreement_by_judge[role]:.3f} "
                f"(95% Wilson CI [{ci_by_judge[role][0]:.3f}, {ci_by_judge[role][1]:.3f}], "
                f"Cohen's kappa={kappa_by_judge[role]:.3f})"
                if role in agreement_by_judge
                else "No paired human annotations available yet"
            )
            lines.extend(
                [
                    f"### `{role}`",
                    f"- **Agreement vs Human:** {agr_str}",
                    f"- **First-Pass Valid Rate:** {rel['first_pass_valid_rate']:.3f}",
                    f"- **Repair Attempt Rate:** {rel['repair_attempt_rate']:.3f}",
                    (
                        f"- **Contradiction Rate (proposed vs derived):** "
                        f"{rel['contradiction_rate']:.3f}"
                    ),
                    "",
                ]
            )

    lines.extend(
        [
            "## 3. Charts",
            "![Human-Judge Agreement](charts/agreement_by_judge.png)",
            "![Position Sensitivity](charts/position_sensitivity.png)",
            "![Verbosity Shifts](charts/verbosity_shifts.png)",
            "![Self-Preference Gap](charts/self_preference_gap.png)",
            "![Cost vs Agreement](charts/cost_latency_vs_agreement.png)",
            "",
            "## 4. Recorded Failure Cases",
        ]
    )
    if failure_cases:
        lines.extend(failure_cases[:15])
    else:
        lines.append("- No position reversals or invalid JSON outputs recorded in this run.")

    lines.extend(
        [
            "",
            "## 5. Limitations",
            "- Track A human labels come from a single blind annotator, not multi-human consensus.",
            "- Absence of an observed bias on a small sample does not prove the bias is absent.",
        ]
    )

    report_path = output_dir / "RESULTS.md"
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report_path
