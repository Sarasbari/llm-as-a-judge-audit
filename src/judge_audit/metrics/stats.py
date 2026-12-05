"""Pure-Python statistical metrics: Kappa, QWK, Wilson, Bootstrap, McNemar, Holm."""

import math
import random
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any


def raw_agreement(y_true: Sequence[str], y_pred: Sequence[str]) -> float:
    """Compute exact categorical agreement rate."""
    if len(y_true) != len(y_pred) or not y_true:
        raise ValueError("Sequences must be non-empty and equal length")
    return sum(a == b for a, b in zip(y_true, y_pred, strict=True)) / len(y_true)


def label_distribution(labels: Sequence[str]) -> dict[str, float]:
    """Return normalized label proportions for auditing class imbalance."""
    if not labels:
        return {}
    total = len(labels)
    return {k: v / total for k, v in sorted(Counter(labels).items())}


def cohens_kappa(
    labels_first: Sequence[str],
    labels_second: Sequence[str],
    *,
    categories: Sequence[str] = ("A", "B", "TIE"),
) -> float:
    """Compute nominal Cohen's Kappa between two paired label sequences."""
    if len(labels_first) != len(labels_second):
        raise ValueError("Label sequences must have identical length")
    n = len(labels_first)
    if n == 0:
        raise ValueError("Cannot compute Cohen's Kappa on empty sequences")

    observed = sum(a == b for a, b in zip(labels_first, labels_second, strict=True)) / n
    counts_1 = Counter(labels_first)
    counts_2 = Counter(labels_second)
    expected = sum((counts_1[c] / n) * (counts_2[c] / n) for c in categories)

    if expected >= 1.0:
        return 1.0 if observed >= 1.0 else 0.0
    return (observed - expected) / (1.0 - expected)


def quadratic_weighted_kappa(
    y_true: Sequence[int],
    y_pred: Sequence[int],
    *,
    min_rating: int = 0,
    max_rating: int = 2,
) -> float:
    """Compute Quadratic Weighted Kappa (QWK) for ordinal criterion scores."""
    if len(y_true) != len(y_pred) or not y_true:
        raise ValueError("Rating sequences must be non-empty and equal length")
    n = len(y_true)
    k = max_rating - min_rating + 1
    if k <= 1:
        raise ValueError("max_rating must exceed min_rating")

    hist_true = [0] * k
    hist_pred = [0] * k
    observed_mat = [[0] * k for _ in range(k)]

    for t, p in zip(y_true, y_pred, strict=True):
        if not (min_rating <= t <= max_rating and min_rating <= p <= max_rating):
            raise ValueError(f"Rating out of bounds [{min_rating}, {max_rating}]: ({t}, {p})")
        ti = t - min_rating
        pi = p - min_rating
        hist_true[ti] += 1
        hist_pred[pi] += 1
        observed_mat[ti][pi] += 1

    denom = float((k - 1) ** 2)
    num_sum = 0.0
    den_sum = 0.0
    for i in range(k):
        for j in range(k):
            weight = ((i - j) ** 2) / denom
            expected_ij = (hist_true[i] * hist_pred[j]) / n
            num_sum += weight * observed_mat[i][j]
            den_sum += weight * expected_ij

    if den_sum == 0.0:
        return 1.0 if num_sum == 0.0 else 0.0
    return 1.0 - (num_sum / den_sum)


def wilson_interval(
    successes: int,
    total: int,
    *,
    z: float = 1.959963984540054,
) -> tuple[float, float, float]:
    """Return (proportion, lower, upper) using the Wilson score interval."""
    if total <= 0:
        raise ValueError("total must be positive")
    if not (0 <= successes <= total):
        raise ValueError("successes must be between 0 and total")

    p = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    margin = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total)) / denom
    return p, max(0.0, center - margin), min(1.0, center + margin)


def paired_bootstrap_ci(
    values_a: Sequence[float],
    values_b: Sequence[float],
    *,
    n_resamples: int = 1000,
    confidence: float = 0.95,
    seed: int = 42,
) -> tuple[float, float, float]:
    """Compute paired bootstrap CI for mean(values_b) - mean(values_a)."""
    if len(values_a) != len(values_b) or not values_a:
        raise ValueError("Paired sequences must be non-empty and equal length")
    if n_resamples <= 0:
        raise ValueError("n_resamples must be positive")

    n = len(values_a)
    diffs = [b - a for a, b in zip(values_a, values_b, strict=True)]
    observed = sum(diffs) / n
    rng = random.Random(seed)

    boot_means: list[float] = []
    for _ in range(n_resamples):
        sample = [diffs[rng.randrange(n)] for _ in range(n)]
        boot_means.append(sum(sample) / n)

    boot_means.sort()
    alpha = (1.0 - confidence) / 2.0
    low_idx = max(0, int(alpha * n_resamples))
    high_idx = min(n_resamples - 1, int((1.0 - alpha) * n_resamples))
    return observed, boot_means[low_idx], boot_means[high_idx]


def cluster_bootstrap_ci(
    clusters: Sequence[Sequence[Any]],
    metric_fn: Callable[[list[Any]], float],
    *,
    n_resamples: int = 1000,
    confidence: float = 0.95,
    seed: int = 42,
) -> tuple[float, float, float]:
    """Resample entire question clusters (for clustered Track B data)."""
    if not clusters:
        raise ValueError("clusters must be non-empty")
    if n_resamples <= 0:
        raise ValueError("n_resamples must be positive")

    flat_orig = [item for group in clusters for item in group]
    observed = metric_fn(flat_orig)
    rng = random.Random(seed)
    k = len(clusters)

    boot_vals: list[float] = []
    for _ in range(n_resamples):
        sampled_flat = [item for _ in range(k) for item in clusters[rng.randrange(k)]]
        boot_vals.append(metric_fn(sampled_flat))

    boot_vals.sort()
    alpha = (1.0 - confidence) / 2.0
    low_idx = max(0, int(alpha * n_resamples))
    high_idx = min(n_resamples - 1, int((1.0 - alpha) * n_resamples))
    return observed, boot_vals[low_idx], boot_vals[high_idx]


@dataclass(frozen=True)
class McNemarResult:
    """Result of paired McNemar's test (exact binomial or continuity-corrected chi2)."""

    b_improved: int
    c_regressed: int
    p_value: float
    method: str


def mcnemar_test(
    correct_before: Sequence[bool],
    correct_after: Sequence[bool],
    *,
    exact_threshold: int = 25,
) -> McNemarResult:
    """Run Exact McNemar when discordant b+c < exact_threshold, else continuity-corrected chi2."""
    if len(correct_before) != len(correct_after) or not correct_before:
        raise ValueError("Sequences must be non-empty and equal length")

    b_improved = sum(
        (not bef) and aft for bef, aft in zip(correct_before, correct_after, strict=True)
    )
    c_regressed = sum(
        bef and (not aft) for bef, aft in zip(correct_before, correct_after, strict=True)
    )
    discordant = b_improved + c_regressed

    if discordant == 0:
        return McNemarResult(b_improved=0, c_regressed=0, p_value=1.0, method="exact_binomial")

    if discordant < exact_threshold:
        k = min(b_improved, c_regressed)
        tail = sum(math.comb(discordant, i) * (0.5**discordant) for i in range(k + 1))
        p_val = min(1.0, 2.0 * tail)
        return McNemarResult(
            b_improved=b_improved,
            c_regressed=c_regressed,
            p_value=p_val,
            method="exact_binomial",
        )

    chi2_cc = ((abs(b_improved - c_regressed) - 1.0) ** 2) / discordant
    p_val = math.erfc(math.sqrt(max(0.0, chi2_cc) / 2.0))
    return McNemarResult(
        b_improved=b_improved,
        c_regressed=c_regressed,
        p_value=min(1.0, p_val),
        method="chi2_cc",
    )


def holm_correction(
    p_values: Sequence[float],
    *,
    alpha: float = 0.05,
) -> list[tuple[float, bool]]:
    """Apply Holm-Bonferroni step-down correction; return (adjusted_p, reject_null)."""
    m = len(p_values)
    if m == 0:
        return []

    indexed = sorted(enumerate(p_values), key=lambda pair: pair[1])
    adjusted = [0.0] * m
    running_max = 0.0

    for rank, (orig_idx, p_val) in enumerate(indexed):
        adj = min(1.0, p_val * (m - rank))
        running_max = max(running_max, adj)
        adjusted[orig_idx] = running_max

    return [(adj_p, adj_p <= alpha) for adj_p in adjusted]

