"""Assembles the Live tab: transport comparison, price story and live sky for a trip."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

from app.core.errors import DomainError
from app.domain import forge
from app.domain.geo import estimate_leg
from app.domain.types import Place
from app.live import insights, platforms
from app.live.sources import CURRENCY_BY_COUNTRY
from app.models import Trip
from app.services import trips
from app.services.runtime import Ctx
from app.suppliers.simulator.catalog import AIRPORTS, DESTINATIONS, cross_border


def build(ctx: Ctx, trip: Trip) -> dict[str, Any]:
    intent = trips.intent_of(trip)
    dest = DESTINATIONS.get(intent.destination or "")
    if not dest or not intent.origin or not intent.travellers:
        raise DomainError("insights.needs_intent", "Tell the copilot where you're going and from where first")
    today = ctx.clock.today()
    start = intent.start_date or (today + timedelta(days=30))
    end = start + timedelta(days=intent.nights or 3)
    o, d = AIRPORTS[intent.origin], AIRPORTS[dest.code]
    live = ctx.rt.live
    intl = cross_border(o.code, d.code)
    currency = CURRENCY_BY_COUNTRY.get(dest.country)
    with ThreadPoolExecutor(max_workers=5) as ex:  # independent sources: total latency = slowest one
        f_air = ex.submit(live.air_traffic, dest.code, d.lat, d.lng)
        f_road = None if intl else ex.submit(live.road, (o.lat, o.lng), (d.lat, d.lng))
        f_cpi = ex.submit(live.india_cpi)
        f_fx = ex.submit(live.fx, currency, today) if currency else None
        f_wx = ex.submit(live.weather, d.lat, d.lng, start, end, today)
        air, cpi, wx = f_air.result(), f_cpi.result(), f_wx.result()
        road = f_road.result() if f_road else {"status": "skipped", "source": "OSRM", "url": None}
        fx = f_fx.result() if f_fx else None

    rev = trips.current_revision(ctx, trip)
    plans = (trip.search or {}).get("plans") or []
    plan = next((p for p in plans if p["id"] == trip.selected_plan_id), plans[0] if plans else None)
    items = rev.itinerary if rev else (plan["itinerary"] if plan else [])
    costs = rev.costs if rev else (plan["costs"] if plan else None)
    flights = [i for i in items if i.get("kind") == "flight"]
    flight = None
    if flights and costs:
        line = next((ln for ln in costs["lines"] if ln["key"] == "flights"), None)
        out_f = flights[0]
        hours = (datetime.fromisoformat(out_f["end"]) - datetime.fromisoformat(out_f["start"])).total_seconds() / 3600
        if line:
            flight = {"cost": line["amount"], "hours": hours}
    pax = intent.travellers.total
    transport = insights.transport_options(origin={"lat": o.lat, "lng": o.lng}, dest={"lat": d.lat, "lng": d.lng},
                                           international=intl, pax=pax, flight=flight, road=road)
    overland = any(x["mode"] != "flight" for x in transport["options"])
    hand_offs = platforms.intercity(o_code=o.code, d_code=d.code, o_city=o.city, d_city=dest.city, day=start,
                                    adults=intent.travellers.adults, children=intent.travellers.children,
                                    international=intl, overland=overland,
                                    o_ll=(o.lat, o.lng), d_ll=(d.lat, d.lng))
    for opt in transport["options"]:
        opt["platforms"] = hand_offs.get(opt["mode"], [])
    return {
        "route": {"from": {"code": o.code, "city": o.city}, "to": {"code": d.code, "city": dest.city},
                  "travel_date": start.isoformat(), "days_out": (start - today).days, "pax": pax},
        "transport": transport,
        "rides": {"legs": _rides(dest.code, items), "note": platforms.NO_APP_NOTE.get(dest.code)},
        "price_story": insights.price_story(
            travel_date=start, days_out=(start - today).days, demand=dest.demand, city=dest.city,
            flight_hour=datetime.fromisoformat(flights[0]["start"]).hour if flights else None,
            changes=(trip.checkout or {}).get("changes") or [], fare=flights[0].get("meta") if flights else None,
            cpi=cpi, fx=fx, wx=wx, climate_rain_mm=dest.climate[start.month - 1][1],
            model_inflation_pct=forge.FARE_INFLATION * 100),
        "sky": air,
        "basis": "selected plan" if trip.selected_plan_id else ("best plan" if plan else "no plan yet"),
        "generated_at": ctx.clock.now().isoformat(),
    }


BIKE_BASE, BIKE_PER_KM = 25, 7  # bike-taxi planning rate (Rapido-style); a planning estimate, not a quote


def _rides(dest_code: str, items: list[dict]) -> list[dict[str, Any]]:
    """Every motorised leg at the destination, with app hand-offs and per-vehicle estimates."""
    out = []
    for it in items:
        if it.get("kind") not in ("transfer", "leg") or not it.get("place") or not it.get("to_place"):
            continue
        if it.get("meta", {}).get("mode") in ("walk", "boat"):
            continue
        a, b = Place(**it["place"]), Place(**it["to_place"])
        at = datetime.fromisoformat(it["start"])
        auto, car = estimate_leg(a, b, mode="auto", at=at), estimate_leg(a, b, mode="car", at=at)
        est = {"auto": auto.fare.model_dump(), "cab": car.fare.model_dump()}
        if auto.distance_km <= 25:
            est["bike"] = {"amount_minor": round((BIKE_BASE + BIKE_PER_KM * auto.distance_km) / 10) * 1000, "currency": "INR"}
        out.append({"item_id": it["id"], "day": it["day"], "start": it["start"], "title": it["title"],
                    "booked_by_waypoint": it.get("kind") == "transfer",
                    "from": {"name": a.name, "lat": a.lat, "lng": a.lng}, "to": {"name": b.name, "lat": b.lat, "lng": b.lng},
                    "km": auto.distance_km, "estimates": est,
                    "links": platforms.ride_links(dest_code, (a.lat, a.lng), (b.lat, b.lng))})
    return out
