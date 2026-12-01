"""Teaching scenarios for A/B testing, simulated through the *same* statistics the live results use.

Each scenario is seeded and deterministic, so the charts in the app and the README are reproducible:
  aa           same true rate in both arms → the test should find nothing
  lift         a real +5-point lift at the planned sample size → the test should find it
  underpowered the same lift with far too few users → verdict withheld
  srm          a broken 54/46 split on a 50/50 design → results must not be trusted
  peeking      2,000 A/A experiments checked after every 100 users → false positives balloon
  power        users needed per arm vs. the smallest lift worth detecting
"""
from __future__ import annotations

import random
from functools import lru_cache
from typing import Any

from app.experiments import stats

BASE, LIFT, MDE = 0.20, 0.05, 0.05


def _arm(rng: random.Random, n: int, p: float) -> int:
    return rng.binomialvariate(n, p)


def _two_arms(name: str, title: str, p0: float, p1: float, n0: int, n1: int, seed: int, need: int | None) -> dict[str, Any]:
    rng = random.Random(seed)
    k0, k1 = _arm(rng, n0, p0), _arm(rng, n1, p1)
    arms = []
    for label, k, n, true in (("control", k0, n0, p0), ("treatment", k1, n1, p1)):
        lo, hi = stats.wilson(k, n)
        arms.append({"variant": label, "users": n, "conversions": k, "rate": k / n, "ci95": [lo, hi], "true_rate": true})
    res = {"key": name, "title": title, "arms": arms, "needed_per_arm": need, **stats.compare(k0, n0, k1, n1, need),
           "srm_p": stats.srm_p([n0, n1], [50, 50])}
    if res["srm_p"] is not None and res["srm_p"] < 0.001:  # a broken split invalidates any verdict
        res["verdict"] = "untrustworthy: sample ratio mismatch"
    return res


@lru_cache(maxsize=1)
def all_scenarios(seed: int = 4242) -> dict[str, Any]:
    need = stats.n_per_arm(BASE, MDE)
    out: dict[str, Any] = {"seed": seed, "baseline": BASE, "mde": MDE, "needed_per_arm": need, "scenarios": [
        _two_arms("aa", "A/A check: no real difference", BASE, BASE, need, need, seed + 1, need),
        _two_arms("lift", f"Real +{LIFT * 100:.0f}-point lift, planned sample", BASE, BASE + LIFT, need, need, seed + 2, need),
        _two_arms("underpowered", "Same lift, only 150 users per arm", BASE, BASE + LIFT, 150, 150, seed + 3, need),
        _two_arms("srm", "Broken assignment: 54/46 on a 50/50 design", BASE, BASE, 5400, 4600, seed + 4, need),
    ]}
    # peeking: many A/A experiments, test after every block; count how many ever look "significant"
    rng, sims, block, looks = random.Random(seed + 5), 2000, 100, 20
    ever = [0] * looks
    fixed = 0
    for _ in range(sims):
        k0 = k1 = n = 0
        hit = False
        for i in range(looks):
            k0 += _arm(rng, block, BASE)
            k1 += _arm(rng, block, BASE)
            n += block
            p = stats.two_proportion_p(k0, n, k1, n)
            hit = hit or (p is not None and p < 0.05)
            ever[i] += hit
        fixed += p is not None and p < 0.05
    out["peeking"] = {"simulations": sims, "block": block, "looks": looks, "alpha": 0.05,
                      "cumulative_false_positive": [{"users_per_arm": (i + 1) * block, "rate": ever[i] / sims} for i in range(looks)],
                      "fixed_horizon_false_positive": fixed / sims}
    out["power"] = [{"mde": m / 100, "users_per_arm": stats.n_per_arm(BASE, m / 100)} for m in range(2, 11)]
    return out
