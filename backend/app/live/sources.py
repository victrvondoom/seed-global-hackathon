"""Live public data, used only as *evidence* next to supplier prices — never as a price itself.

Every result is an envelope: {status, source, url, fetched_at, data | error}. Sources are free, keyless
and receive only catalogue coordinates/currency codes — no traveller data leaves the server.
Failures degrade to status="unavailable"; callers must render that honestly rather than guess.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

# AED is not in the ECB reference set; it has been pegged to the US dollar at 3.6725 since 1997.
AED_PER_USD = 3.6725
CURRENCY_BY_COUNTRY = {"UAE": "AED", "Thailand": "THB", "Singapore": "SGD"}
DISPLAY_CURRENCIES = ("INR", "USD", "EUR", "GBP", "AED", "SGD", "THB", "AUD", "JPY", "CAD")

Envelope = dict[str, Any]


class LiveSources:
    def __init__(self, *, enabled: bool = True, transport: httpx.BaseTransport | None = None, timeout: float = 6.0,
                 contact: str | None = None) -> None:
        self.enabled = enabled
        # Wikimedia and others ask API clients to identify themselves with a way to reach the operator.
        ua = "WaypointTravelEvidence/0.1 (open-source travel planner" + (f"; {contact}" if contact else "") + ")"
        self._http = httpx.Client(timeout=timeout, transport=transport, headers={"User-Agent": ua}, follow_redirects=True)
        self._cooldown: dict[str, float] = {}
        self._next_ok: dict[str, float] = {}
        self._spacing = {"en.wikipedia.org": 1.5, "api.gdeltproject.org": 5.5}
        self._cache: dict[str, tuple[float, Envelope]] = {}
        self._lock = threading.Lock()

    # ---- plumbing -------------------------------------------------------------------------------------------
    def _polite(self, url: str) -> str | None:
        """Per-host spacing and 429 cool-down: a public API that throttles us gets left alone, not hammered."""
        host = url.split("/")[2]
        with self._lock:
            now = time.monotonic()
            until = self._cooldown.get(host, 0)
            if now < until:
                return f"Rate-limited by {host}; retrying after {int(until - now)} s"
            wait = self._next_ok.get(host, 0) - now
            self._next_ok[host] = max(now, self._next_ok.get(host, 0)) + self._spacing.get(host, 0)
        if wait > 0:
            time.sleep(wait)
        return None

    def _get(self, key: str, ttl: float, source: str, url: str, parse: Callable[[Any], Any], text: bool = False) -> Envelope:
        if not self.enabled:
            return {"status": "unavailable", "source": source, "url": url, "error": "Live data is disabled on this server"}
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(key)
        if hit and now - hit[0] < ttl:
            return {**hit[1], "status": "cached"}
        blocked = self._polite(url)
        try:
            if blocked:
                raise RuntimeError(blocked)
            r = self._http.get(url)
            if r.status_code == 429:
                retry = r.headers.get("retry-after", "")
                with self._lock:
                    self._cooldown[url.split("/")[2]] = time.monotonic() + (int(retry) if retry.isdigit() else 120)
            r.raise_for_status()
            env = {"status": "live", "source": source, "url": url,
                   "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "data": parse(r.text if text else r.json())}
        except Exception as e:  # network, HTTP or schema error: report, never invent
            if hit:  # stale beats nothing, but say so
                return {**hit[1], "status": "stale", "error": type(e).__name__}
            return {"status": "unavailable", "source": source, "url": url, "error": f"{type(e).__name__}: {str(e)[:120]}"}
        with self._lock:
            self._cache[key] = (now, env)
        return env

    # ---- sources --------------------------------------------------------------------------------------------
    def air_traffic(self, code: str, lat: float, lng: float, radius_nm: int = 60) -> Envelope:
        url = f"https://api.adsb.lol/v2/point/{lat:.4f}/{lng:.4f}/{radius_nm}"

        def parse(j: dict) -> dict:
            ac = j.get("ac") or []
            air = [a for a in ac if isinstance(a.get("alt_baro"), (int, float))]  # "ground" is a string
            sample = sorted(air, key=lambda a: a.get("alt_baro", 0))[:8]
            return {"airport": code, "radius_nm": radius_nm, "total": len(ac), "airborne": len(air),
                    "on_ground": len(ac) - len(air),
                    "sample": [{"callsign": (a.get("flight") or "").strip() or None, "type": a.get("t"),
                                "registration": a.get("r"), "altitude_ft": int(a["alt_baro"]),
                                "speed_kt": int(a["gs"]) if isinstance(a.get("gs"), (int, float)) else None} for a in sample]}
        return self._get(f"adsb:{code}", 60, "adsb.lol community ADS-B feed (ODbL)", url, parse)

    def fx(self, currency: str, today: date) -> Envelope:
        """INR per 1 unit of `currency`, now and 30 days ago (ECB reference rates via Frankfurter)."""
        sym = "USD" if currency == "AED" else currency
        start = today - timedelta(days=30)
        url = f"https://api.frankfurter.dev/v1/{start.isoformat()}..{today.isoformat()}?base=INR&symbols={sym}"

        def parse(j: dict) -> dict:
            series = sorted((d, v[sym]) for d, v in (j.get("rates") or {}).items() if sym in v)
            if len(series) < 2:
                raise ValueError("no FX series")
            conv = (lambda r: 1 / r / AED_PER_USD) if currency == "AED" else (lambda r: 1 / r)
            first, last = conv(series[0][1]), conv(series[-1][1])
            return {"currency": currency, "inr_per_unit": round(last, 4), "inr_per_unit_30d_ago": round(first, 4),
                    "change_pct": round((last / first - 1) * 100, 2), "from": series[0][0], "to": series[-1][0],
                    "note": "AED derived from USD via the 3.6725 peg" if currency == "AED" else None}
        return self._get(f"fx:{currency}:{today}", 3600, "European Central Bank reference rates (Frankfurter)", url, parse)

    def india_cpi(self) -> Envelope:
        url = "https://api.worldbank.org/v2/country/IN/indicator/FP.CPI.TOTL.ZG?format=json&per_page=8"

        def parse(j: list) -> dict:
            rows = [r for r in (j[1] if len(j) > 1 and j[1] else []) if r.get("value") is not None]
            if not rows:
                raise ValueError("no CPI rows")
            return {"series": [{"year": int(r["date"]), "pct": round(r["value"], 2)} for r in rows[:5]],
                    "latest": {"year": int(rows[0]["date"]), "pct": round(rows[0]["value"], 2)}}
        return self._get("cpi:IN", 86400, "World Bank WDI · Inflation, consumer prices (annual %)", url, parse)

    def road(self, a: tuple[float, float], b: tuple[float, float]) -> Envelope:
        """a, b as (lat, lng). Real road network distance/duration from OpenStreetMap via OSRM."""
        url = (f"https://router.project-osrm.org/route/v1/driving/{a[1]:.4f},{a[0]:.4f};{b[1]:.4f},{b[0]:.4f}"
               "?overview=false")

        def parse(j: dict) -> dict | None:
            if j.get("code") != "Ok" or not j.get("routes"):
                return None  # no road connection (islands, sea crossings)
            r = j["routes"][0]
            return {"km": round(r["distance"] / 1000, 1), "drive_hours": round(r["duration"] / 3600, 2)}
        return self._get(f"osrm:{a}:{b}", 86400, "OpenStreetMap road network (OSRM demo server)", url, parse)

    def weather(self, lat: float, lng: float, start: date, end: date, today: date) -> Envelope:
        """Open-Meteo forecast covers ~16 days; beyond that the caller falls back to catalogue climate normals."""
        if start > today + timedelta(days=15):
            return {"status": "unavailable", "source": "Open-Meteo forecast", "url": None,
                    "error": "Trip is beyond the 16-day forecast horizon"}
        url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat:.3f}&longitude={lng:.3f}"
               f"&daily=temperature_2m_max,precipitation_sum&timezone=auto&start_date={start}&end_date={min(end, today + timedelta(days=15))}")

        def parse(j: dict) -> dict:
            d = j["daily"]
            rain = [x or 0 for x in d["precipitation_sum"]]
            return {"days": len(d["time"]), "rain_mm_total": round(sum(rain), 1),
                    "max_c": max(x for x in d["temperature_2m_max"] if x is not None)}
        return self._get(f"wx:{lat}:{lng}:{start}", 3 * 3600, "Open-Meteo forecast", url, parse)


    def rates(self, symbols: tuple[str, ...]) -> Envelope:
        """Units of each currency per 1 INR (ECB reference, via Frankfurter). AED derived from the USD peg."""
        ecb = sorted({"USD" if c == "AED" else c for c in symbols if c != "INR"})
        url = f"https://api.frankfurter.dev/v1/latest?base=INR&symbols={','.join(ecb)}"

        def parse(j: dict) -> dict:
            r = j.get("rates") or {}
            if not r:
                raise ValueError("no rates")
            out = {c: r[c] for c in ecb if c in r}
            if "AED" in symbols and "USD" in r:
                out["AED"] = round(r["USD"] * AED_PER_USD, 8)
            return {"base": "INR", "date": j.get("date"), "per_inr": {"INR": 1.0, **out}}
        return self._get(f"rates:{','.join(ecb)}", 3600, "European Central Bank reference rates (Frankfurter)", url, parse)
