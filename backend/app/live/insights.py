"""Transport comparison + price story. Pure functions over (trip data, evidence envelopes) so they test offline.

Evidence kinds, shown to the traveller verbatim:
  observed — what our supplier returned for this trip (seats left, fare bucket changes)
  live     — fetched from a public source just now (envelope carries source, url, fetched_at)
  model    — Waypoint's own pricing model; deterministic, documented constants
  estimate — a planning figure for a mode we do not sell; never a quote
"""
from __future__ import annotations

import math
from datetime import date
from typing import Any

from app.domain.geo import haversine_km
from app.suppliers.simulator.adapter import LEAD_POINTS, lead_factor, tod_factor

# Planning rates for modes Waypoint cannot book. Deliberately round, labelled as estimates in the UI.
BUS_INR_PER_KM = 2.0       # intercity AC sleeper, per seat
TRAIN_INR_PER_KM = 1.4     # 3-tier AC, per berth
CAB_INR_PER_KM = 13.0      # one-way outstation sedan, per vehicle (4 seats)
TRAIN_KMH = 55.0
# Approximate CO2e per passenger-km (car per vehicle-km), after UK DESNZ GHG conversion factors.
CO2 = {"flight": 0.25, "bus": 0.027, "train": 0.035, "car_vehicle": 0.17}
MAX_DETOUR = 2.2           # road km / great-circle km above this = no practical road (sea crossing, ferry loop)
AIRPORT_OVERHEAD_H = 2.5   # check-in, security, transfers at both ends

_SWEET_SPOT = min(f for _, f in LEAD_POINTS)


def _money(rupees: float) -> dict[str, Any]:
    return {"amount_minor": int(round(rupees / 10) * 10) * 100, "currency": "INR"}


def transport_options(*, origin: dict, dest: dict, international: bool, pax: int, flight: dict | None,
                      road: dict) -> dict[str, Any]:
    """Return-trip options for the whole party. `flight` = {"cost": Money, "hours": float} from the supplier plan."""
    gc = haversine_km(origin["lat"], origin["lng"], dest["lat"], dest["lng"])
    opts: list[dict[str, Any]] = []
    if flight:
        opts.append({"mode": "flight", "label": "Flight", "bookable": True, "evidence": "observed",
                     "cost": flight["cost"], "door_to_door_h": round(flight["hours"] + AIRPORT_OVERHEAD_H, 1),
                     "co2_kg": round(gc * 1.09 * CO2["flight"] * pax * 2),
                     "basis": "Supplier quote in your plan; time adds 2.5 h airport overhead"})
    r = road.get("data") if road.get("status") in ("live", "cached", "stale") else None
    overland_note = None
    if international:
        overland_note = "No overland option: international sea or border crossing"
    elif road.get("status") == "unavailable":
        overland_note = f"Road data unavailable ({road.get('error', 'no response')})"
    elif not r or r["km"] / max(gc, 1) > MAX_DETOUR:
        overland_note = "No practical road route — the map routes around open sea"
    if r and not overland_note:
        km, h = r["km"], r["drive_hours"]
        vehicles = math.ceil(pax / 4)
        if km <= 1600:
            opts.append({"mode": "bus", "label": "AC sleeper bus", "bookable": False, "evidence": "estimate",
                         "cost": _money(km * BUS_INR_PER_KM * pax * 2), "door_to_door_h": round(h * 1.3 + 0.5, 1),
                         "co2_kg": round(km * CO2["bus"] * pax * 2),
                         "basis": f"₹{BUS_INR_PER_KM}/km × {km} road km × {pax} × return"})
        opts.append({"mode": "train", "label": "Train · 3AC", "bookable": False, "evidence": "estimate",
                     "cost": _money(km * TRAIN_INR_PER_KM * pax * 2), "door_to_door_h": round(km / TRAIN_KMH + 1, 1),
                     "co2_kg": round(km * CO2["train"] * pax * 2),
                     "basis": f"₹{TRAIN_INR_PER_KM}/km × ~{km} km × {pax} × return at ~{TRAIN_KMH:.0f} km/h"})
        if km <= 1200:
            opts.append({"mode": "cab", "label": "Outstation cab", "bookable": False, "evidence": "estimate",
                         "cost": _money(km * CAB_INR_PER_KM * vehicles * 2), "door_to_door_h": round(h * 1.1, 1),
                         "co2_kg": round(km * CO2["car_vehicle"] * vehicles * 2),
                         "basis": f"₹{CAB_INR_PER_KM:.0f}/km × {km} km × {vehicles} car{'s' if vehicles > 1 else ''} × return"})
    for k in ("cost", "door_to_door_h", "co2_kg"):
        vals = [o[k]["amount_minor"] if k == "cost" else o[k] for o in opts]
        for o, v in zip(opts, vals, strict=True):
            if v == min(vals) and len(opts) > 1:
                o.setdefault("best", []).append({"cost": "cheapest", "door_to_door_h": "fastest", "co2_kg": "greenest"}[k])
    return {"options": opts, "overland_note": overland_note, "road": road, "straight_km": round(gc)}


def price_story(*, travel_date: date, days_out: int, demand: tuple[float, ...], city: str, flight_hour: int | None,
                changes: list[dict], fare: dict | None, cpi: dict, fx: dict | None, wx: dict, climate_rain_mm: int,
                model_inflation_pct: float) -> list[dict[str, Any]]:
    """Every driver of this trip's price, each tagged with its evidence. Order: observed → live → model."""
    out: list[dict[str, Any]] = []
    # observed: what actually moved on the last supplier recheck
    for c in changes:
        d = c["delta"]["amount_minor"]
        out.append({"key": f"change:{c['component']}", "direction": "up" if d > 0 else "down",
                    "title": f"{c['title']}: {'+' if d > 0 else '−'}₹{abs(d) // 100:,}",
                    "why": c.get("reason") or "Supplier rate changed on recheck", "evidence": "observed",
                    "source": "Supplier recheck"})
    if fare and fare.get("seats_left") is not None:
        left = fare["seats_left"]
        out.append({"key": "seats", "direction": "up" if left <= 4 else "neutral",
                    "title": f"{left} seat{'s' if left != 1 else ''} left in the {fare.get('fare_family', 'current')} fare",
                    "why": ("Airlines sell seats in price buckets. When this bucket empties, the next one is dearer — "
                            "that is the usual cause of a sudden jump." if left <= 4 else
                            "Plenty of seats in this bucket, so a sudden jump is unlikely before your quote expires."),
                    "evidence": "observed", "source": "Supplier availability"})
    # live: macro evidence
    if cpi.get("data"):
        lat = cpi["data"]["latest"]
        out.append({"key": "cpi", "direction": "up" if lat["pct"] > 0 else "down",
                    "title": f"India consumer inflation {lat['pct']}% in {lat['year']}",
                    "why": (f"General prices rise each year, and hotels and fares follow. Our forecast assumes "
                            f"{model_inflation_pct:.1f}%/yr for travel; the latest official figure is "
                            f"{'below' if lat['pct'] < model_inflation_pct else 'above'} that."),
                    "evidence": cpi["status"], "source": cpi["source"], "url": cpi["url"], "fetched_at": cpi.get("fetched_at"),
                    "series": cpi["data"]["series"]})
    if fx and fx.get("data"):
        f = fx["data"]
        weaker = f["change_pct"] > 0  # more INR per unit → rupee weakened
        out.append({"key": "fx", "direction": "up" if weaker else "down",
                    "title": f"₹{f['inr_per_unit']:.2f} per {f['currency']} ({'+' if weaker else ''}{f['change_pct']}% in 30 days)",
                    "why": (f"Hotels and activities abroad are priced in {f['currency']}. The rupee "
                            f"{'weakened, so the same room costs more in rupees' if weaker else 'strengthened, so the same room costs fewer rupees'}."
                            + (f" {f['note']}." if f.get("note") else "")),
                    "evidence": fx["status"], "source": fx["source"], "url": fx["url"], "fetched_at": fx.get("fetched_at")})
    elif fx and fx.get("status") == "unavailable":
        out.append({"key": "fx", "direction": "neutral", "title": "Exchange rate unavailable right now",
                    "why": fx.get("error", ""), "evidence": "unavailable", "source": fx["source"]})
    # model: our own deterministic drivers, with the numbers
    lf = lead_factor(days_out)
    gap = (lf / _SWEET_SPOT - 1) * 100
    out.append({"key": "lead", "direction": "up" if gap > 3 else "neutral",
                "title": f"Booking {days_out} days out: fares {gap:.0f}% above the cheapest window",
                "why": ("Fares are lowest roughly 45–90 days before departure and climb steeply inside three weeks, "
                        "as price-insensitive late bookers arrive." if gap > 3 else
                        "You are in or near the cheapest booking window."),
                "evidence": "model", "source": "Waypoint booking curve"})
    avg = sum(demand) / 12
    s = demand[travel_date.month - 1] / avg - 1
    out.append({"key": "season", "direction": "up" if s > 0.05 else "down" if s < -0.05 else "neutral",
                "title": f"{travel_date:%B} demand in {city} is {abs(s) * 100:.0f}% {'above' if s >= 0 else 'below'} average",
                "why": ("Peak season: hotels and flights reprice upward as rooms fill." if s > 0.05 else
                        "Off-peak: suppliers cut prices to fill rooms — the usual reason a price is suddenly low." if s < -0.05
                        else "Shoulder season: prices near the yearly average."),
                "evidence": "model", "source": "Waypoint seasonal demand index"})
    if flight_hour is not None:
        t = tod_factor(flight_hour)
        out.append({"key": "tod", "direction": "down" if t < 0.97 else "up" if t > 1.03 else "neutral",
                    "title": f"{flight_hour:02d}:00 departure: {abs(t - 1) * 100:.0f}% {'below' if t < 1 else 'above'} a midday fare",
                    "why": ("Early and late flights are less popular, so they are cheaper." if t < 1 else
                            "Popular business-hour departures carry a premium."),
                    "evidence": "model", "source": "Waypoint time-of-day curve"})
    if wx.get("data"):
        rain = wx["data"]["rain_mm_total"]
        out.append({"key": "weather", "direction": "down" if rain > 40 else "neutral",
                    "title": f"Forecast: {rain} mm rain over {wx['data']['days']} days, highs {wx['data']['max_c']}°C",
                    "why": "Wet weather softens demand and prices." if rain > 40 else "Dry forecast — no weather discount expected.",
                    "evidence": wx["status"], "source": wx["source"], "url": wx["url"], "fetched_at": wx.get("fetched_at")})
    else:
        out.append({"key": "weather", "direction": "down" if climate_rain_mm > 150 else "neutral",
                    "title": f"{travel_date:%B} normally brings {climate_rain_mm} mm of rain in {city}",
                    "why": ("Monsoon months are off-season, so stays get cheaper." if climate_rain_mm > 150 else
                            "Typically dry, so no weather discount.") + f" ({wx.get('error', 'Live forecast unavailable')})",
                    "evidence": "model", "source": "Catalogue climate normals"})
    return out
