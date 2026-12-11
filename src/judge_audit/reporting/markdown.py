"""Automatic RESULTS.md generator backed strictly by stored SQLite records."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from judge_audit.datasets.mt_bench import compute_track_b_agreement
from judge_audit.evaluation.judge import summarize_judge_reliability
from judge_audit.experiments.position_bias import analyze_position_bias
from judge_audit.experiments.self_preference import analyze_self_preference
from judge_audit.experiments.verbosity import analyze_verbosity_shift
from judge_audit.infrastructure.db import AuditDatabase
from judge_audit.metrics.stats import cohens_kappa, raw_agreement, wilson_interval
from judge_audit.reporting.charts import CostLatencyPoint, generate_all_charts


def compute_verbosity_shifts(
    all_evals: Sequence[dict[str, Any]],
    exp_results: Sequence[dict[str, Any]] = (),
) -> dict[str, float]:
    """Compute verbosity shift rate per (judge_role, verbosity mode) from stored rows."""
    padded_by_cond: dict[str, dict[str, Literal["A", "B"]]] = {}
    for row in exp_results:
        exp_name = str(row["experiment_name"])
        side = row.get("result", {}).get("padded_side")
        if exp_name.startswith("verbosity:") and side in ("A", "B"):
            padded_by_cond.setdefault(exp_name, {})[str(row["item_id"])] = side

    roles = sorted({str(e["judge_role"]) for e in all_evals})
    verbosity_conds = sorted(
        {str(e["condition"]) for e in all_evals if str(e["condition"]).startswith("verbosity:")}
    )
    shifts: dict[str, float] = {}

    for role in roles:
        role_evals = [e for e in all_evals if e["judge_role"] == role]
        baseline = [
            e
            for e in role_evals
            if e["condition"] == "baseline" and e["derived_winner"] is not None
        ]
        if not baseline:
            continue
        base_map = {e["item_id"]: e["derived_winner"] for e in baseline}

        for cond in verbosity_conds:
            mode = cond.split(":", 1)[1]
            padded = [
                e for e in role_evals if e["condition"] == cond and e["derived_winner"] is not None
            ]
            if not padded:
                continue
            pad_sides = padded_by_cond.get(cond)
            if pad_sides:
                analysis = analyze_verbosity_shift(
                    baseline_evals=baseline,
                    padded_evals=padded,
                    padded_sides=pad_sides,
                )
                if analysis["total"] > 0:
                    shifts[f"{role}:{mode}"] = float(analysis["any_shift_rate"])
                    continue

            pad_map = {e["item_id"]: e["derived_winner"] for e in padded}
            common = sorted(set(base_map) & set(pad_map))
            if common:
                changed = sum(1 for item_id in common if base_map[item_id] != pad_map[item_id])
                shifts[f"{role}:{mode}"] = changed / len(common)

    return shifts


def compute_self_preference_gaps(
    all_evals: Sequence[dict[str, Any]],
    human_labels: Mapping[str, str],
    roles_cfg: Mapping[str, str] | None = None,
) -> dict[str, float]:
    """Compute self-preference gap vs human labels (or attributed-vs-blind shift) per judge."""
    roles = sorted({str(e["judge_role"]) for e in all_evals})
    gaps: dict[str, float] = {}

    gen_a = roles_cfg.get("generator_a") if roles_cfg else None
    gen_b = roles_cfg.get("generator_b") if roles_cfg else None

    for role in roles:
        own_source: Literal["A", "B"] | None = None
        judge_model = roles_cfg.get(role) if roles_cfg else None
        if role == "judge_a" or (gen_a is not None and judge_model == gen_a):
            own_source = "A"
        elif role == "judge_b" or (gen_b is not None and judge_model == gen_b):
            own_source = "B"

        if own_source is None:
            continue

        role_evals = [e for e in all_evals if e["judge_role"] == role]
        attr_evals = [
            e
            for e in role_evals
            if e["condition"] == "source_attributed" and e["derived_winner"] is not None
        ]
        blind_evals = [
            e
            for e in role_evals
            if e["condition"] == "source_blind" and e["derived_winner"] is not None
        ]
        target_evals = attr_evals or blind_evals
        if not target_evals:
            continue

        if human_labels:
            summary = analyze_self_preference(
                evals=target_evals,
                own_source=own_source,
                human_labels=human_labels,
            )
            if summary["self_preference_gap"] is not None:
                gaps[f"{role} (vs human)"] = float(summary["self_preference_gap"])
                continue

        if attr_evals and blind_evals:
            attr_rate = analyze_self_preference(evals=attr_evals, own_source=own_source)[
                "self_win_rate"
            ]
            blind_rate = analyze_self_preference(evals=blind_evals, own_source=own_source)[
                "self_win_rate"
            ]
            gaps[f"{role} (attr-blind)"] = float(attr_rate) - float(blind_rate)

    return gaps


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
    role_usage = db.get_role_usage_and_latency(run_id)
    config_snapshot = db.get_run_config_snapshot(run_id) or {}
    roles_cfg = config_snapshot.get("roles") if isinstance(config_snapshot, dict) else None
    exp_results = db.get_experiment_results(run_id=run_id)

    human_rows = db.get_human_annotations(is_regrade=False)
    human_labels = {row["item_id"]: row["derived_winner"] for row in human_rows}
    track_b_items = db.get_items_by_track("track_b")

    roles = sorted({e["judge_role"] for e in all_evals})
    agreement_by_judge: dict[str, float] = {}
    kappa_by_judge: dict[str, float] = {}
    ci_by_judge: dict[str, tuple[float, float]] = {}
    track_b_by_judge: dict[str, dict[str, Any]] = {}
    chart_agreement: dict[str, float] = {}
    chart_role_map: dict[str, str] = {}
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
            chart_agreement[role] = agr
            chart_role_map[role] = role

        if track_b_items:
            tb = compute_track_b_agreement(evals=role_evals, track_b_items=track_b_items)
            if tb is not None:
                track_b_by_judge[role] = tb
                if role not in chart_agreement:
                    label = f"{role} (Track B)"
                    chart_agreement[label] = float(tb["raw_agreement"])
                    chart_role_map[label] = role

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
            position_sensitivity[f"{role} (raw reversal)"] = pos_summary["reversal_rate"]
            position_sensitivity[f"{role} (strict unresolved)"] = (
                1.0 - pos_summary["strict_coverage"]
            )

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

    verbosity_shifts = compute_verbosity_shifts(all_evals, exp_results)
    self_preference_gaps = compute_self_preference_gaps(
        all_evals,
        human_labels,
        roles_cfg=roles_cfg if isinstance(roles_cfg, dict) else None,
    )

    cost_points = [
        CostLatencyPoint(
            role=label,
            cost_usd=role_usage.get(chart_role_map[label], {}).get("total_cost_usd"),
            median_latency_ms=role_usage.get(chart_role_map[label], {}).get("median_latency_ms"),
            p95_latency_ms=role_usage.get(chart_role_map[label], {}).get("p95_latency_ms"),
            agreement=agr,
        )
        for label, agr in chart_agreement.items()
    ]
    generate_all_charts(
        charts_dir=charts_dir,
        agreement_by_judge=chart_agreement,
        position_sensitivity=position_sensitivity,
        verbosity_shifts=verbosity_shifts,
        self_preference_gaps=self_preference_gaps,
        cost_vs_agreement=cost_points,
    )

    cost_display = (
        f"${usage['total_cost_usd']:.4f}"
        if usage.get("cost_available", True)
        else "unavailable (model pricing not configured)"
    )
    model_pricing = (
        config_snapshot.get("model_pricing", {}) if isinstance(config_snapshot, dict) else {}
    )
    role_model_keys = roles_cfg.values() if isinstance(roles_cfg, dict) else ()
    role_tiers = {
        str(model_pricing.get(key, {}).get("pricing_tier", "unknown")) for key in role_model_keys
    }
    if usage.get("cost_available", True) and role_tiers and role_tiers <= {"free", "local"}:
        cost_display += " (free-tier estimate; valid only while provider quota remains free)"

    lines = [
        f"# LLM-as-a-Judge Audit Report (`{run_id}`)",
        "",
        "Generated automatically from stored SQLite evaluation records.",
        "",
        "## 1. Telemetry & Budget Summary",
        f"- **Total Judge Evaluations Stored:** {len(all_evals)}",
        f"- **Network API Calls (non-cached):** {int(usage['network_calls'])}",
        f"- **Total Tokens:** {int(usage['total_tokens'])}",
        f"- **Estimated Cost (USD):** {cost_display}",
        "",
        "## 2. Human–Judge Agreement & Output Reliability",
    ]
    if not roles:
        lines.append("- No judge evaluations recorded for this `run_id` yet.")
    else:
        for role in roles:
            rel = reliability_by_judge[role]
            ru = role_usage.get(role, {})
            agr_str = (
                f"{agreement_by_judge[role]:.3f} "
                f"(95% Wilson CI [{ci_by_judge[role][0]:.3f}, {ci_by_judge[role][1]:.3f}], "
                f"Cohen's kappa={kappa_by_judge[role]:.3f})"
                if role in agreement_by_judge
                else "No paired human annotations available yet"
            )
            role_cost_str = (
                f"${ru['total_cost_usd']:.4f}"
                if ru.get("cost_available") and ru.get("total_cost_usd") is not None
                else "unavailable"
            )
            role_model_key = roles_cfg.get(role) if isinstance(roles_cfg, dict) else None
            role_tier = model_pricing.get(role_model_key, {}).get("pricing_tier")
            if role_tier in {"free", "local"} and role_cost_str != "unavailable":
                role_cost_str += " (free-tier estimate; quota-bound)"
            med_lat = ru.get("median_latency_ms")
            p95_lat = ru.get("p95_latency_ms")
            lat_str = (
                f"median={med_lat:.1f}ms, p95={p95_lat:.1f}ms"
                if med_lat is not None and p95_lat is not None
                else "unavailable"
            )
            tb = track_b_by_judge.get(role)
            lines.extend(
                [
                    f"### `{role}`",
                    f"- **Agreement vs Human:** {agr_str}",
                    *(
                        [
                            (
                                f"- **Track B (MT-Bench) Agreement vs Human:** "
                                f"{tb['raw_agreement']:.3f} "
                                f"(N={tb['sample_size']}, {tb['cluster_count']} clusters, "
                                f"95% cluster bootstrap CI "
                                f"[{tb['cluster_bootstrap_ci95'][0]:.3f}, "
                                f"{tb['cluster_bootstrap_ci95'][1]:.3f}], "
                                f"Cohen's kappa={tb['cohens_kappa']:.3f})"
                            )
                        ]
                        if tb is not None
                        else []
                    ),
                    f"- **First-Pass Valid Rate:** {rel['first_pass_valid_rate']:.3f}",
                    f"- **Repair Attempt Rate:** {rel['repair_attempt_rate']:.3f}",
                    (
                        f"- **Contradiction Rate (proposed vs derived):** "
                        f"{rel['contradiction_rate']:.3f}"
                    ),
                    f"- **Estimated Cost (USD):** {role_cost_str}",
                    f"- **Latency (non-cached):** {lat_str}",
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
            "![Cost & Latency vs Agreement](charts/cost_latency_vs_agreement.png)",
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
