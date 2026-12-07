"""Evidence-based CI evaluation gate supporting PASS, FAIL, and INCONCLUSIVE."""

from dataclasses import dataclass
from typing import Literal

GateStatus = Literal["PASS", "FAIL", "INCONCLUSIVE"]


@dataclass(frozen=True)
class GateConfig:
    """Configurable thresholds for the evaluation CI gate."""

    min_samples: int = 20
    min_first_pass_valid_rate: float = 0.85
    min_agreement: float | None = None
    max_reversal_rate: float | None = None
    min_human_labels: int = 0
    min_regrade_labels: int = 0


@dataclass(frozen=True)
class GateResult:
    """Structured outcome returned by evaluate_gate."""

    status: GateStatus
    reasons: list[str]
    sample_count: int


def evaluate_gate(
    *,
    sample_count: int,
    first_pass_valid_rate: float,
    agreement: float | None = None,
    reversal_rate: float | None = None,
    human_label_count: int | None = None,
    regrade_count: int | None = None,
    config: GateConfig | None = None,
) -> GateResult:
    """Evaluate reliability/agreement metrics without forcing pass/fail on tiny samples."""
    cfg = config or GateConfig()
    if cfg.min_human_labels > 0 and (
        human_label_count is None or human_label_count < cfg.min_human_labels
    ):
        actual = 0 if human_label_count is None else human_label_count
        return GateResult(
            status="INCONCLUSIVE",
            reasons=[
                f"Blind human label count {actual} is below required "
                f"min_human_labels={cfg.min_human_labels}"
            ],
            sample_count=sample_count,
        )

    if cfg.min_regrade_labels > 0 and (
        regrade_count is None or regrade_count < cfg.min_regrade_labels
    ):
        actual_regrade = 0 if regrade_count is None else regrade_count
        return GateResult(
            status="INCONCLUSIVE",
            reasons=[
                f"Blind human regrade count {actual_regrade} is below required "
                f"min_regrade_labels={cfg.min_regrade_labels}"
            ],
            sample_count=sample_count,
        )

    if sample_count < cfg.min_samples:
        return GateResult(
            status="INCONCLUSIVE",
            reasons=[
                f"Sample count {sample_count} is below required min_samples={cfg.min_samples}"
            ],
            sample_count=sample_count,
        )

    failures: list[str] = []
    if first_pass_valid_rate < cfg.min_first_pass_valid_rate:
        failures.append(
            f"first_pass_valid_rate={first_pass_valid_rate:.3f} "
            f"< {cfg.min_first_pass_valid_rate:.3f}"
        )
    if cfg.min_agreement is not None:
        if agreement is None:
            return GateResult(
                status="INCONCLUSIVE",
                reasons=["min_agreement configured but no agreement metric available"],
                sample_count=sample_count,
            )
        if agreement < cfg.min_agreement:
            failures.append(f"agreement={agreement:.3f} < {cfg.min_agreement:.3f}")

    if cfg.max_reversal_rate is not None:
        if reversal_rate is None:
            return GateResult(
                status="INCONCLUSIVE",
                reasons=["max_reversal_rate configured but no reversal metric available"],
                sample_count=sample_count,
            )
        if reversal_rate > cfg.max_reversal_rate:
            failures.append(f"reversal_rate={reversal_rate:.3f} > {cfg.max_reversal_rate:.3f}")

    if failures:
        return GateResult(status="FAIL", reasons=failures, sample_count=sample_count)
    return GateResult(
        status="PASS",
        reasons=["All configured evaluation thresholds satisfied"],
        sample_count=sample_count,
    )
