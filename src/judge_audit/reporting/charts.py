"""Headless matplotlib chart generators for audit reports."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


@dataclass(frozen=True)
class CostLatencyPoint:
    """Per-judge point combining agreement, cost, and latency telemetry."""

    role: str
    cost_usd: float | None
    median_latency_ms: float | None
    p95_latency_ms: float | None
    agreement: float


def _save_bar_chart(
    *,
    labels: list[str],
    values: list[float],
    title: str,
    ylabel: str,
    out_path: Path,
    ylim: tuple[float, float] | None = (0.0, 1.05),
) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(7, 4))
    if labels:
        ax.bar(labels, values, color="#2563eb", alpha=0.88)
        if ylim is not None:
            ax.set_ylim(*ylim)
        if len(labels) > 3:
            ax.tick_params(axis="x", labelrotation=15)
    else:
        ax.text(0.5, 0.5, "No recorded data yet", ha="center", va="center", transform=ax.transAxes)
        ax.set_xticks([])
        ax.set_yticks([])
    ax.set_title(title)
    ax.set_ylabel(ylabel)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path


def _normalize_points(
    points: Sequence[CostLatencyPoint | tuple[str, float | None, float]],
) -> list[CostLatencyPoint]:
    normalized: list[CostLatencyPoint] = []
    for pt in points:
        if isinstance(pt, CostLatencyPoint):
            normalized.append(pt)
        else:
            role, cost, agr = pt
            normalized.append(
                CostLatencyPoint(
                    role=role,
                    cost_usd=cost,
                    median_latency_ms=None,
                    p95_latency_ms=None,
                    agreement=agr,
                )
            )
    return normalized


def generate_all_charts(
    *,
    charts_dir: Path,
    agreement_by_judge: dict[str, float],
    position_sensitivity: dict[str, float],
    verbosity_shifts: dict[str, float],
    self_preference_gaps: dict[str, float],
    cost_vs_agreement: Sequence[CostLatencyPoint | tuple[str, float | None, float]],
) -> dict[str, Path]:
    """Generate all 5 required audit charts as PNG files."""
    charts: dict[str, Path] = {}

    charts["agreement_by_judge"] = _save_bar_chart(
        labels=list(agreement_by_judge.keys()),
        values=list(agreement_by_judge.values()),
        title="Human-Judge Agreement by Judge",
        ylabel="Agreement Rate",
        out_path=charts_dir / "agreement_by_judge.png",
    )
    charts["position_sensitivity"] = _save_bar_chart(
        labels=list(position_sensitivity.keys()),
        values=list(position_sensitivity.values()),
        title="Position Sensitivity (Reversal Rate Before vs After Mitigation)",
        ylabel="Reversal / Unresolved Rate",
        out_path=charts_dir / "position_sensitivity.png",
    )
    charts["verbosity_shifts"] = _save_bar_chart(
        labels=list(verbosity_shifts.keys()),
        values=list(verbosity_shifts.values()),
        title="Verbosity-Induced Winner Shifts by Mode",
        ylabel="Shift Rate",
        out_path=charts_dir / "verbosity_shifts.png",
    )
    charts["self_preference_gap"] = _save_bar_chart(
        labels=list(self_preference_gaps.keys()),
        values=list(self_preference_gaps.values()),
        title="Self-Source Preference Gap by Judge",
        ylabel="Self-Preference Delta",
        out_path=charts_dir / "self_preference_gap.png",
        ylim=(-1.0, 1.0),
    )

    cost_path = charts_dir / "cost_latency_vs_agreement.png"
    cost_path.parent.mkdir(parents=True, exist_ok=True)
    points = _normalize_points(cost_vs_agreement)

    fig, (ax_cost, ax_lat) = plt.subplots(1, 2, figsize=(11, 4))

    cost_points = [p for p in points if p.cost_usd is not None]
    if cost_points:
        for pt in cost_points:
            ax_cost.scatter([pt.cost_usd], [pt.agreement], s=80, label=pt.role)
            ax_cost.annotate(
                pt.role,
                (pt.cost_usd, pt.agreement),
                textcoords="offset points",
                xytext=(5, 5),
            )
        ax_cost.set_ylim(0.0, 1.05)
        ax_cost.legend(loc="best", fontsize=8)
    else:
        msg = "Cost pricing unavailable" if points else "No recorded data yet"
        ax_cost.text(0.5, 0.5, msg, ha="center", va="center", transform=ax_cost.transAxes)
        ax_cost.set_xticks([])
        ax_cost.set_yticks([])
    ax_cost.set_title("Agreement vs Estimated Cost (USD)")
    ax_cost.set_xlabel("Estimated Cost (USD)")
    ax_cost.set_ylabel("Agreement Rate")

    lat_points = [p for p in points if p.median_latency_ms is not None]
    if lat_points:
        for pt in lat_points:
            assert pt.median_latency_ms is not None
            ax_lat.scatter(
                [pt.median_latency_ms],
                [pt.agreement],
                s=80,
                label=f"{pt.role} (median)",
            )
            ax_lat.annotate(
                pt.role,
                (pt.median_latency_ms, pt.agreement),
                textcoords="offset points",
                xytext=(5, 5),
            )
            if pt.p95_latency_ms is not None:
                ax_lat.plot(
                    [pt.median_latency_ms, pt.p95_latency_ms],
                    [pt.agreement, pt.agreement],
                    linestyle="--",
                    linewidth=1.5,
                    alpha=0.75,
                )
                ax_lat.scatter(
                    [pt.p95_latency_ms],
                    [pt.agreement],
                    marker="x",
                    s=60,
                    label=f"{pt.role} (p95)",
                )
        ax_lat.set_ylim(0.0, 1.05)
        ax_lat.legend(loc="best", fontsize=8)
    else:
        msg = "No latency telemetry recorded" if points else "No recorded data yet"
        ax_lat.text(0.5, 0.5, msg, ha="center", va="center", transform=ax_lat.transAxes)
        ax_lat.set_xticks([])
        ax_lat.set_yticks([])
    ax_lat.set_title("Agreement vs Latency (median / p95 ms)")
    ax_lat.set_xlabel("Latency (ms)")
    ax_lat.set_ylabel("Agreement Rate")

    fig.tight_layout()
    fig.savefig(cost_path, dpi=150)
    plt.close(fig)
    charts["cost_latency_vs_agreement"] = cost_path

    return charts
