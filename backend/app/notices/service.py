"""Builds the traveller notice for a disruption: facts from the backend, wording from the AI, locked by the template."""
from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from app.models import Disruption, Trip
from app.notices import template
from app.services.runtime import Ctx


def facts_for(ctx: Ctx, trip: Trip, d: Disruption) -> template.Facts:
    amounts = {o["delta"]["amount_minor"] for o in d.options} | {o["new_total"]["amount_minor"] for o in d.options}
    base = ctx.settings.public_app_url.rstrip("/")
    return template.Facts(trip_url=f"{base}/trips/{trip.id}", allowed_hosts=(urlparse(base).hostname or "",),
                          amounts_minor=frozenset(a for a in amounts if a))


def draft(trip: Trip, d: Disruption, facts: template.Facts) -> dict[str, Any]:
    """Deterministic fill: always valid, used when no AI is configured or the AI's fill is rejected."""
    det = d.details or {}
    new_arrive = (det.get("new_arrive") or "")[11:16] or None
    flight = d.summary.split(" delayed")[0]
    rec = next((o for o in d.options if o.get("recommended")), d.options[0] if d.options else None)
    impacts = "; ".join(i["title"] for i in (d.impacts or []) if i.get("severity") in ("high", "medium")) or "No other plans are affected"
    text = f"{impacts}."
    if rec and rec["delta"]["amount_minor"]:
        text += f" Our suggestion: {rec['title'].lower()} for ₹{rec['delta']['amount_minor'] // 100:,}. Nothing changes until you approve it."
    return {"kind": "delay", "flight": flight, "new_time": new_arrive, "delay_min": det.get("delay_min"),
            "preview": f"{flight} now lands {new_arrive}. Review your options in Waypoint."[:140],
            "slot": [{"type": "heading", "text": f"{flight} is running late"},
                     {"type": "text", "text": text},
                     {"type": "button", "text": "Review your options", "href": facts.trip_url}]}


def build(ctx: Ctx, trip: Trip, d: Disruption) -> dict[str, Any]:
    facts = facts_for(ctx, trip, d)
    fill, author, rejected = draft(trip, d, facts), "template", None
    errs, _, _ = template.check(fill, facts)
    if errs:  # our own draft must always pass; failing here is a bug, not a user error
        raise AssertionError(f"Draft notice failed its own template: {errs}")
    phrased = ctx.rt.ai.phrase({"notice": fill["slot"][1]["text"], "flight": fill["flight"]}, fill["slot"][1]["text"])
    if phrased and phrased != fill["slot"][1]["text"]:
        candidate = {**fill, "slot": [fill["slot"][0], {"type": "text", "text": phrased}, fill["slot"][2]]}
        cerrs, _, _ = template.check(candidate, facts)
        if cerrs:
            rejected = cerrs  # keep the safe draft, report why the AI's version was refused
        else:
            fill, author = candidate, "ai"
    return {**render_checked(fill, facts), "author": author, "ai_rejected": rejected,
            "facts": {"allowed_hosts": list(facts.allowed_hosts), "amounts_minor": sorted(facts.amounts_minor)}}


def render_checked(raw: dict[str, Any], facts: template.Facts) -> dict[str, Any]:
    errs, fill, blocks = template.check(raw, facts)
    if errs or not fill:
        return {"ok": False, "errors": errs, "fill": raw}
    doc, text = template.render(fill, blocks)
    return {"ok": True, "errors": [], "fill": raw, "html": doc, "text": text}
