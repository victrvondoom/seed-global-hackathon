"""All 195 countries, with live situational data. Static facts come from vendored open data
(app/data/countries.json, see LICENSES.md); everything live is an evidence envelope from a keyless source:

  GDACS (UN/EC Global Disaster Alert and Coordination System) — earthquakes, cyclones, floods, volcanoes,
      droughts, wildfires at Orange/Red alert, tagged with affected countries
  Wikipedia "Portal:Current events" — editor-curated daily world news with sources (CC BY-SA 4.0);
      the critical/positive split is Wikipedia's own category, not our judgement
  Wikipedia REST summary — a short neutral description of the country
  Open-Meteo — current weather at the main airport
"""
from __future__ import annotations

import html
import json
import re
from datetime import date, datetime, timedelta
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from app.live.sources import Envelope, LiveSources

DATA = Path(__file__).resolve().parent.parent / "data" / "countries.json"
CRITICAL = {"Armed conflicts and attacks", "Disasters and accidents", "Law and crime"}
POSITIVE = {"Arts and culture", "Science and technology", "Sports"}
GDACS_TYPES = {"EQ": "Earthquake", "TC": "Tropical cyclone", "FL": "Flood", "VO": "Volcano", "DR": "Drought", "WF": "Wildfire"}


@lru_cache(maxsize=1)
def _load() -> dict[str, Any]:
    return json.loads(DATA.read_text(encoding="utf-8"))


def countries() -> list[dict[str, Any]]:
    return _load()["countries"]


def meta() -> dict[str, Any]:
    return _load()["meta"]


@lru_cache(maxsize=1)
def _by_code() -> dict[str, dict[str, Any]]:
    return {c["cca2"]: c for c in countries()} | {c["cca3"]: c for c in countries()}


def country(code: str) -> dict[str, Any] | None:
    return _by_code().get(code.upper())


# ---- Wikipedia current events ------------------------------------------------------------------------------

class _CurrentEvents(HTMLParser):
    """Leaf <li> items of a Current events day page, with their category, topic path and linked articles."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.category: str | None = None
        self.in_b = self.in_p = False
        self.stack: list[dict[str, Any]] = []  # open <li>s
        self.items: list[dict[str, Any]] = []
        self.links_stack: list[list[str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "p":
            self.in_p = True
        elif tag == "b" and self.in_p:
            self.in_b, self._cat = True, ""
        elif tag == "li" and self.category:
            self.stack.append({"text": "", "links": [], "has_child": False})
        elif tag == "ul" and self.stack:
            self.stack[-1]["has_child"] = True
        elif tag == "a" and self.stack:
            href = a.get("href") or ""
            if href.startswith(("/wiki/", "./")):  # action API and REST (Parsoid) link styles
                self.stack[-1]["links"].append(unquote(href.split("/", 2)[-1] if href.startswith("/wiki/") else href[2:]).split("#")[0].replace("_", " "))
            elif href.startswith("http") and "wikipedia.org" not in href:
                self.stack[-1].setdefault("sources", []).append(href)

    def handle_endtag(self, tag: str) -> None:
        if tag == "b" and self.in_b:
            self.in_b = False
            self.category = self._cat.strip() or self.category
        elif tag == "p":
            self.in_p = False
        elif tag == "li" and self.stack:
            li = self.stack.pop()
            if not li["has_child"] and li["text"].strip():
                path = [re.split(r"\s{2,}|\n", p["text"].strip())[0] for p in self.stack]
                self.items.append({"category": self.category, "topic": " › ".join(x for x in path if x),
                                   "text": " ".join(li["text"].split()), "links": li["links"] + [link for p in self.stack for link in p["links"]],
                                   "sources": li.get("sources", [])})

    def handle_data(self, data: str) -> None:
        if self.in_b:
            self._cat += data
        elif self.stack:
            for li in self.stack[-1:]:
                li["text"] += data


def current_events(live: LiveSources, day: date) -> Envelope:
    page = f"Portal:Current_events/{day.year}_{day:%B}_{day.day}"
    url = f"https://en.wikipedia.org/api/rest_v1/page/html/{quote(page, safe='')}"

    def parse(body: str) -> list[dict[str, Any]]:
        p = _CurrentEvents()
        p.feed(body)
        for it in p.items:
            it["day"] = day.isoformat()
            it["kind"] = "critical" if it["category"] in CRITICAL else "positive" if it["category"] in POSITIVE else "general"
        return p.items
    ttl = 900 if day >= date.today() - timedelta(days=1) else 6 * 3600  # recent pages are still being edited
    env = live._get(f"wce:{day}", ttl, "Wikipedia Current events portal (CC BY-SA 4.0)", url, parse, text=True)
    if env.get("status") in ("live", "cached", "stale"):
        env["page"] = f"https://en.wikipedia.org/wiki/{quote(page)}"
    return env


def news_for(live: LiveSources, c: dict[str, Any], today: date, days: int = 7) -> dict[str, Any]:
    names = {c["name"], c["official"]}
    rx = re.compile(r"\b(" + "|".join(re.escape(n) for n in names) + r")\b", re.I)
    items, statuses, pages = [], [], []
    for i in range(days):
        env = current_events(live, today - timedelta(days=i))
        statuses.append(env.get("status"))
        if env.get("page"):
            pages.append(env["page"])
        for it in env.get("data") or []:
            if names & set(it["links"]) or rx.search(it["text"]) or rx.search(it["topic"]):
                items.append({k: it[k] for k in ("day", "category", "kind", "topic", "text", "sources")})
    ok = [s for s in statuses if s in ("live", "cached", "stale")]
    status = "unavailable" if not ok else "partial" if len(ok) < days else ("live" if "live" in ok else "cached")
    return {"status": status, "days_loaded": len(ok),
            "source": "Wikipedia Current events portal (CC BY-SA 4.0)", "pages": pages[:days], "days": days,
            "items": items[:40], "counts": {k: sum(i["kind"] == k for i in items) for k in ("critical", "positive", "general")}}


# ---- GDACS disaster alerts ---------------------------------------------------------------------------------

def gdacs(live: LiveSources) -> Envelope:
    url = "https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH?alertlevel=Orange;Red"

    def parse(j: dict) -> list[dict[str, Any]]:
        out = []
        cutoff = (datetime.utcnow() - timedelta(days=30)).isoformat()
        for f in j.get("features", []):
            p = f["properties"]
            if p.get("iscurrent") != "true" and (p.get("todate") or "") < cutoff:
                continue  # ended more than 30 days ago
            out.append({"type": GDACS_TYPES.get(p["eventtype"], p["eventtype"]), "alert": p["alertlevel"], "name": p["name"],
                        "countries": sorted({x["iso2"] for x in p.get("affectedcountries") or [] if x.get("iso2")}),
                        "from": p.get("fromdate"), "to": p.get("todate"), "current": p.get("iscurrent") == "true",
                        "severity": (p.get("severitydata") or {}).get("severitytext"), "report": (p.get("url") or {}).get("report"),
                        "lat": f["geometry"]["coordinates"][1] if f.get("geometry", {}).get("type") == "Point" else None,
                        "lng": f["geometry"]["coordinates"][0] if f.get("geometry", {}).get("type") == "Point" else None})
        return out
    return live._get("gdacs", 900, "GDACS — Global Disaster Alert and Coordination System (UN/EC)", url, parse)


def alerts_for(env: Envelope, cca2: str) -> list[dict[str, Any]]:
    return [a for a in env.get("data") or [] if cca2 in a["countries"]]


# ---- description & weather ----------------------------------------------------------------------------------

def summary(live: LiveSources, c: dict[str, Any]) -> Envelope:
    title = quote(c["name"].replace(" ", "_"))
    url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{title}"

    def parse(j: dict) -> dict[str, Any]:
        return {"extract": j.get("extract"), "page": (j.get("content_urls") or {}).get("desktop", {}).get("page"),
                "thumbnail": (j.get("thumbnail") or {}).get("source")}
    return live._get(f"wsum:{c['cca2']}", 86400, "Wikipedia (CC BY-SA 4.0)", url, parse)


def weather_now(live: LiveSources, lat: float, lng: float) -> Envelope:
    url = f"https://api.open-meteo.com/v1/forecast?latitude={lat:.3f}&longitude={lng:.3f}&current=temperature_2m,precipitation,wind_speed_10m,weather_code&timezone=auto"

    def parse(j: dict) -> dict[str, Any]:
        cur = j["current"]
        return {"temp_c": cur["temperature_2m"], "precip_mm": cur["precipitation"], "wind_kmh": cur["wind_speed_10m"],
                "code": cur["weather_code"], "time": cur["time"], "timezone": j.get("timezone")}
    return live._get(f"wnow:{lat:.2f}:{lng:.2f}", 1800, "Open-Meteo", url, parse)


def clean(s: str | None) -> str | None:
    return html.unescape(s) if s else s


def find(place: str) -> dict[str, Any] | None:
    """A country by its name, official name or capital ('paris' → France). For chat hand-offs."""
    q = place.strip().lower()
    for c in countries():
        if q in (c["name"].lower(), c["official"].lower(), (c["capital"] or "").lower(), c["cca2"].lower(), c["cca3"].lower()):
            return c
    return None
