"""Paired binary comparisons: Wilson intervals, exact McNemar test, paired bootstrap CIs."""
import math

import numpy as np
from scipy.stats import binomtest

Z = 1.959963984540054


def wilson_ci(k, n, z=Z):
    if n == 0:
        return {"numerator": k, "denominator": n, "rate": None, "ci95_low": None, "ci95_high": None}
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return {
        "numerator": k,
        "denominator": n,
        "rate": p,
        "ci95_low": max(0.0, center - half),
        "ci95_high": min(1.0, center + half),
        "ci_method": "Wilson score",
    }


def mcnemar_exact(b, c):
    n = b + c
    if n == 0:
        return 1.0
    return float(binomtest(min(b, c), n, 0.5, alternative="two-sided").pvalue)


def paired_comparison(xs, ys, n_boot=10000, seed=42):
    """Compare paired binary outcomes xs (method X) vs ys (method Y) on the same items."""
    assert len(xs) == len(ys)
    xs = [1 if v else 0 for v in xs]
    ys = [1 if v else 0 for v in ys]
    n = len(xs)
    if n == 0:
        return {"n_pairs": 0, "n_x_true": 0, "n_y_true": 0, "rate_x": None, "rate_y": None,
                "diff": None, "ci95_low": None, "ci95_high": None, "discordant_x1_y0": 0,
                "discordant_x0_y1": 0, "mcnemar_exact_p": None}
    b = sum(1 for x, y in zip(xs, ys) if x == 1 and y == 0)
    c = sum(1 for x, y in zip(xs, ys) if x == 0 and y == 1)
    n_x, n_y = sum(xs), sum(ys)
    rate_x, rate_y = n_x / n, n_y / n
    rng = np.random.default_rng(seed)
    xa, ya = np.array(xs), np.array(ys)
    idx = rng.integers(0, n, size=(n_boot, n))
    boot = xa[idx].mean(axis=1) - ya[idx].mean(axis=1)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    return {
        "n_pairs": n,
        "n_x_true": n_x,
        "n_y_true": n_y,
        "rate_x": rate_x,
        "rate_y": rate_y,
        "diff": rate_x - rate_y,
        "ci95_low": float(lo),
        "ci95_high": float(hi),
        "discordant_x1_y0": b,
        "discordant_x0_y1": c,
        "mcnemar_exact_p": mcnemar_exact(b, c),
        "test": "McNemar exact two-sided (binomial test on discordant pairs)",
        "ci_method": "paired bootstrap percentile, 10000 resamples over questions, seed 42",
    }
