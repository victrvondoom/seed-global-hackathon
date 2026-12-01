"""Experiments: deterministic assignment, exposure logging, server-side conversions, results.

Assignment is a pure function of (experiment, user id), so it needs no storage and never flips.
A user enters an experiment's results only when the client confirms the variant was actually shown
(exposure); conversions are recorded by the server at the real business event, never by the client.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.ids import new_id
from app.experiments import stats
from app.models import ExperimentEvent, ExperimentExposure


@dataclass(frozen=True)
class Experiment:
    key: str
    question: str
    variants: tuple[tuple[str, float], ...]  # (name, weight); the first is the control
    metrics: tuple[str, ...]
    mde_abs: float = 0.05  # smallest absolute lift worth detecting


REGISTRY: dict[str, Experiment] = {e.key: e for e in [
    Experiment("landing_ideas", "Do one-click trip ideas on the landing page get more people to start planning?",
               (("ideas_shown", 50), ("ideas_hidden", 50)), ("trip_started", "booked")),
]}


def assign(key: str, user_id: str) -> str:
    exp = REGISTRY[key]
    bucket = int(hashlib.sha256(f"{key}:{user_id}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    total, acc = sum(w for _, w in exp.variants), 0.0
    for name, w in exp.variants:
        acc += w / total
        if bucket <= acc:
            return name
    return exp.variants[-1][0]


def expose(db: Any, key: str, user_id: str, now: Any) -> str:
    variant = assign(key, user_id)
    if not db.scalar(select(ExperimentExposure.id).where(ExperimentExposure.experiment == key, ExperimentExposure.user_id == user_id)):
        try:
            with db.begin_nested():
                db.add(ExperimentExposure(id=new_id("exp"), experiment=key, variant=variant, user_id=user_id, created_at=now))
        except IntegrityError:
            pass  # a concurrent request logged it first; the unique constraint keeps one row
    return variant


def track(db: Any, user_id: str | None, event: str, now: Any) -> None:
    """Called by the server at the real event. Counts once per user, only for users who were exposed."""
    if not user_id:
        return
    for exp in REGISTRY.values():
        if event not in exp.metrics:
            continue
        ex = db.scalar(select(ExperimentExposure).where(ExperimentExposure.experiment == exp.key, ExperimentExposure.user_id == user_id))
        if not ex or db.scalar(select(ExperimentEvent.id).where(ExperimentEvent.experiment == exp.key,
                                                               ExperimentEvent.user_id == user_id, ExperimentEvent.event == event)):
            continue
        try:
            with db.begin_nested():
                db.add(ExperimentEvent(id=new_id("evt"), experiment=exp.key, variant=ex.variant, user_id=user_id, event=event, created_at=now))
        except IntegrityError:
            pass


def results(db: Any, key: str) -> dict[str, Any]:
    exp = REGISTRY[key]
    n = dict(db.execute(select(ExperimentExposure.variant, func.count()).where(ExperimentExposure.experiment == key)
                        .group_by(ExperimentExposure.variant)).all())
    conv = {(v, e): c for v, e, c in db.execute(select(ExperimentEvent.variant, ExperimentEvent.event, func.count())
                                                 .where(ExperimentEvent.experiment == key)
                                                 .group_by(ExperimentEvent.variant, ExperimentEvent.event)).all()}
    names = [v for v, _ in exp.variants]
    control = names[0]
    metrics = []
    for m in exp.metrics:
        k0, n0 = conv.get((control, m), 0), n.get(control, 0)
        base = k0 / n0 if n0 else 0.0
        need = stats.n_per_arm(base, exp.mde_abs) if n0 else None
        rows = []
        for v in names:
            k, nv = conv.get((v, m), 0), n.get(v, 0)
            lo, hi = stats.wilson(k, nv)
            row = {"variant": v, "users": nv, "conversions": k, "rate": k / nv if nv else None, "ci95": [lo, hi]}
            if v != control:
                p = stats.two_proportion_p(k0, n0, k, nv)
                lift = (k / nv - base) if nv and n0 else None
                enough = bool(need and nv >= need and n0 >= need)
                row |= {"lift_abs": lift, "p_value": p, "enough_data": enough,
                        "verdict": ("not enough data yet" if not enough else
                                    "significant win" if p is not None and p < 0.05 and lift and lift > 0 else
                                    "significant loss" if p is not None and p < 0.05 else "no detectable difference")}
            rows.append(row)
        metrics.append({"metric": m, "baseline": base, "needed_per_arm": need, "variants": rows})
    srm = stats.srm_p([n.get(v, 0) for v in names], [w for _, w in exp.variants])
    return {"key": key, "question": exp.question, "variants": [{"name": v, "weight": w} for v, w in exp.variants],
            "mde_abs": exp.mde_abs, "metrics": metrics,
            "srm": {"p_value": srm, "ok": srm is None or srm >= 0.001,
                    "meaning": "Exposures split as configured" if srm is None or srm >= 0.001 else
                               "Sample ratio mismatch: assignment or logging is broken; do not trust these results"}}
