"""Headless matplotlib chart generators for audit reports."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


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


def generate_all_charts(
    *,
    charts_dir: Path,
    agreement_by_judge: dict[str, float],
    position_sensitivity: dict[str, float],
    verbosity_shifts: dict[str, float],
    self_preference_gaps: dict[str, float],
    cost_vs_agreement: list[tuple[str, float, float]],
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
        ylabel="Judge Self Win Rate - Human Rate",
        out_path=charts_dir / "self_preference_gap.png",
        ylim=(-1.0, 1.0),
    )

    cost_path = charts_dir / "cost_latency_vs_agreement.png"
    cost_path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(7, 4))
    if cost_vs_agreement:
        for name, cost, agr in cost_vs_agreement:
            ax.scatter([cost], [agr], s=80, label=name)
            ax.annotate(name, (cost, agr), textcoords="offset points", xytext=(5, 5))
        ax.set_ylim(0.0, 1.05)
        ax.legend(loc="best", fontsize=8)
    else:
        ax.text(0.5, 0.5, "No recorded data yet", ha="center", va="center", transform=ax.transAxes)
    ax.set_title("Agreement vs Estimated Cost (USD)")
    ax.set_xlabel("Estimated Cost (USD)")
    ax.set_ylabel("Agreement Rate")
    fig.tight_layout()
    fig.savefig(cost_path, dpi=150)
    plt.close(fig)
    charts["cost_latency_vs_agreement"] = cost_path

    return charts

