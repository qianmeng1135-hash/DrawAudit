"""Small, deterministic statistical routines. All probabilities are fractions."""

import math
from collections.abc import Sequence
from statistics import NormalDist

Z95 = NormalDist().inv_cdf(0.975)


def wilson(hits: int, n: int) -> list[float] | None:
    """Two-sided 95% Wilson score interval without continuity correction."""
    if not 0 <= hits <= n:
        raise ValueError("invalid counts")
    if not n:
        return None
    fraction = hits / n
    z2 = Z95 * Z95
    center = fraction + z2 / (2 * n)
    half = Z95 * math.sqrt((fraction * (1 - fraction) + z2 / (4 * n)) / n)
    d = 1 + z2 / n
    return [
        0.0 if hits == 0 else max(0.0, (center - half) / d),
        1.0 if hits == n else min(1.0, (center + half) / d),
    ]


def binomial_survival(k: int, n: int, p: float) -> float:
    """P[X >= k] via PMF ratios to the mode. Avoid factorial overflow and 1-CDF."""
    if n < 0 or not 0 <= p <= 1:
        raise ValueError("invalid binomial parameters")
    if k <= 0:
        return 1.0
    if k > n or p == 0:
        return 0.0
    if p == 1:
        return 1.0
    if p == 0.5 and 2 * k == n + 1:
        return 0.5
    mode = min(n, int((n + 1) * p))
    weights = [0.0] * (n + 1)
    weights[mode] = 1.0
    q = 1.0 - p
    for i in range(mode, 0, -1):
        weights[i - 1] = weights[i] * ((i * q) / ((n - i + 1) * p))
        if not weights[i - 1]:
            break
    for i in range(mode, n):
        weights[i + 1] = weights[i] * (((n - i) * p) / ((i + 1) * q))
        if not weights[i + 1]:
            break
    return math.fsum(weights[k:]) / math.fsum(weights)


def paired(wins: int, losses: int, ties: int) -> dict:
    """One-sided conditional sign test, ignoring ties. No discordance => no test."""
    n = wins + losses
    if min(wins, losses, ties) < 0:
        raise ValueError("invalid paired counts")
    return {
        "wins": wins,
        "losses": losses,
        "ties": ties,
        "p_one_sided": binomial_survival(wins, n, 0.5) if n else None,
    }


def brier(p: Sequence[float], y: Sequence[int]) -> float:
    return math.fsum((a - b) ** 2 for a, b in zip(p, y, strict=True)) / len(y)


def probability_metrics(p: Sequence[float], y: Sequence[int]) -> dict:
    """Log loss in nats without clipping. Impossible events have infinite loss."""
    negative_logs = []
    impossible = 0
    buckets: list[list[tuple[float, int]]] = [[] for _ in range(10)]
    for prob, actual in zip(p, y, strict=True):
        if (prob == 0 and actual) or (prob == 1 and not actual):
            impossible += 1
        else:
            negative_logs.append(-math.log(prob) if actual else -math.log1p(-prob))
        buckets[min(9, int(prob * 10))].append((prob, actual))
    calibration = []
    for i, bucket in enumerate(buckets):
        if not bucket:
            continue
        n = len(bucket)
        hits = sum(v for _, v in bucket)
        calibration.append(
            {
                "bin": i,
                "n": n,
                "mean_probability": math.fsum(p for p, _ in bucket) / n,
                "observed": hits / n,
                "wilson95": wilson(hits, n),
            }
        )
    return {
        "brier": brier(p, y),
        "log_loss": None if impossible else math.fsum(negative_logs) / len(y),
        "impossible": impossible,
        "calibration": calibration,
        "ece10": math.fsum(
            row["n"] * abs(row["mean_probability"] - row["observed"]) for row in calibration
        )
        / len(y),
        "mean_probability": math.fsum(p) / len(p),
    }
