"""Build app/data/countries.json — all 195 countries (193 UN members + 2 observer states) with their
main international airport. Reproducible from two GitHub open-data repositories:

  mledoze/countries        countries.json   ODbL 1.0  https://github.com/mledoze/countries
  davidmegginson/ourairports-data airports.csv  public domain  https://github.com/davidmegginson/ourairports-data

Usage: python -I scripts/build_countries.py <countries.json> <airports.csv> <out.json> <countries_rev> <airports_rev>
"""
from __future__ import annotations

import csv
import json
import math
import sys

OBSERVERS = {"VAT", "PSE"}
# Editorial: countries whose main international gateway is not in the capital (reviewed list, see report).
HUBS: dict[str, str] = {
    "AU": "SYD", "BE": "BRU", "CY": "LCA", "DM": "DOM", "FM": "PNI", "GQ": "SSG", "GR": "ATH", "IS": "KEF", "MM": "RGN",
    "MY": "KUL", "PK": "ISB", "ZA": "JNB", "CH": "ZRH", "TZ": "DAR", "VE": "CCS", "YE": "ADE", "US": "IAD",
}  # mledoze marks VAT as a member; the UN lists it as an observer state


def km(a, b):
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def cap_match(municipality: str, caps: list[str]) -> bool:
    return bool(municipality) and any(municipality in cap or cap in municipality for cap in caps)


def rank(r: dict, c: dict, caps: list[str]) -> tuple:
    """Prefer: reviewed hub, large airport, in the capital, 'International', nearest the country's centre."""
    return (r["iata_code"] != HUBS.get(c["cca2"]), r["type"] != "large_airport",
            not cap_match((r["municipality"] or "").lower(), caps), "international" not in r["name"].lower(),
            km((float(r["latitude_deg"]), float(r["longitude_deg"])), c["latlng"]))


def main(cpath, apath, out, crev, arev):
    countries = json.load(open(cpath, encoding="utf-8"))
    chosen = [c for c in countries if c.get("unMember") or c["cca3"] in OBSERVERS]
    assert len(chosen) == 195, len(chosen)
    airports = [r for r in csv.DictReader(open(apath, encoding="utf-8"))
                if r["iata_code"] and r["scheduled_service"] == "yes" and r["type"] in ("large_airport", "medium_airport")]
    by_country: dict[str, list[dict]] = {}
    for r in airports:
        by_country.setdefault(r["iso_country"], []).append(r)
    largest = [r for r in airports if r["type"] == "large_airport"]

    def view(r, nearest_from=None):
        v = {"iata": r["iata_code"], "name": r["name"], "city": r["municipality"] or None, "country": r["iso_country"],
             "lat": round(float(r["latitude_deg"]), 4), "lng": round(float(r["longitude_deg"]), 4)}
        if nearest_from:
            v["note"] = f"No scheduled passenger flights in {nearest_from}; nearest major airport"
        return v

    missing = [f"{k}:{v}" for k, v in HUBS.items() if not any(r["iata_code"] == v and r["iso_country"] == k for r in airports)]
    assert not missing, f"hub overrides not in dataset: {missing}"
    NEAREST = {"VA": "FCO"}  # countries without scheduled flights whose real gateway isn't the geometric nearest
    rows = []
    for c in sorted(chosen, key=lambda c: c["name"]["common"]):
        caps = [x.lower() for x in c.get("capital") or []]
        cand = by_country.get(c["cca2"], [])
        ap = view(min(cand, key=lambda r, c=c, caps=caps: rank(r, c, caps))) if cand else view(next((r for r in largest if r["iata_code"] == NEAREST.get(c["cca2"])), None)
                    or min(largest, key=lambda r: km((float(r["latitude_deg"]), float(r["longitude_deg"])), c["latlng"])), c["name"]["common"])
        rows.append({
            "cca2": c["cca2"], "cca3": c["cca3"], "name": c["name"]["common"], "official": c["name"]["official"],
            "flag": c.get("flag"), "capital": (c.get("capital") or [None])[0], "region": c["region"], "subregion": c.get("subregion"),
            "latlng": c["latlng"], "currencies": sorted(c.get("currencies") or {}), "languages": sorted((c.get("languages") or {}).values()),
            "borders": c.get("borders") or [], "landlocked": c.get("landlocked", False),
            "un_status": "observer" if c["cca3"] in OBSERVERS else "member", "airport": ap,
        })
    meta = {"count": len(rows), "members": sum(r["un_status"] == "member" for r in rows),
            "sources": [{"repo": "mledoze/countries", "rev": crev, "license": "ODbL-1.0"},
                        {"repo": "davidmegginson/ourairports-data", "rev": arev, "license": "Public domain"}]}
    json.dump({"meta": meta, "countries": rows}, open(out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(meta, "no-airport:", [r["name"] for r in rows if r["airport"].get("note")])


if __name__ == "__main__":
    main(*sys.argv[1:6])
