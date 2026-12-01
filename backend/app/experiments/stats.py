"""Statistics for conversion experiments. Pure functions, standard library only."""
from __future__ import annotations

import math

Z95 = 1.959964
Z80_POWER = 0.841621


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """95% Wilson score interval: well-behaved at small n and at 0% / 100%, unlike the normal approximation."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def two_proportion_p(k1: int, n1: int, k2: int, n2: int) -> float | None:
    """Two-sided p-value of a pooled two-proportion z-test; None when undefined."""
    if not n1 or not n2:
        return None
    p = (k1 + k2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return None
    z = (k2 / n2 - k1 / n1) / se
    return math.erfc(abs(z) / math.sqrt(2))


def chi2_sf(x: float, df: int) -> float:
    """Chi-square survival function: exact for df=1, Wilson–Hilferty approximation above."""
    if x <= 0:
        return 1.0
    if df == 1:
        return math.erfc(math.sqrt(x / 2))
    z = ((x / df) ** (1 / 3) - (1 - 2 / (9 * df))) / math.sqrt(2 / (9 * df))
    return 0.5 * math.erfc(z / math.sqrt(2))


def srm_p(observed: list[int], weights: list[float]) -> float | None:
    """Sample-ratio-mismatch test: are exposures split as configured? p < 0.001 means assignment is broken."""
    n = sum(observed)
    if n == 0:
        return None
    tot = sum(weights)
    x = sum((o - n * w / tot) ** 2 / (n * w / tot) for o, w in zip(observed, weights, strict=True))
    return chi2_sf(x, len(observed) - 1)


def n_per_arm(baseline: float, mde_abs: float) -> int | None:
    """Users per arm to detect an absolute lift of mde_abs at α=0.05 (two-sided) with 80% power."""
    p1, p2 = baseline, baseline + mde_abs
    if not (0 < p1 < 1 and 0 < p2 < 1) or mde_abs == 0:
        return None
    pbar = (p1 + p2) / 2
    num = (Z95 * math.sqrt(2 * pbar * (1 - pbar)) + Z80_POWER * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
    return math.ceil(num / mde_abs ** 2)


def compare(k0: int, n0: int, k1: int, n1: int, need: int | None) -> dict:
    """Treatment vs control, with the verdict withheld until both arms reach the planned sample."""
    p = two_proportion_p(k0, n0, k1, n1)
    lift = (k1 / n1 - k0 / n0) if n1 and n0 else None
    enough = bool(need and n1 >= need and n0 >= need)
    verdict = ("not enough data yet" if not enough else
               "significant win" if p is not None and p < 0.05 and lift and lift > 0 else
               "significant loss" if p is not None and p < 0.05 else "no detectable difference")
    return {"lift_abs": lift, "p_value": p, "enough_data": enough, "verdict": verdict}
