"""Hand-offs to the platforms travellers actually use (Rapido, Uber, Ola, redBus, IRCTC, MakeMyTrip…).

None of these publish a public price or booking API, so Waypoint never shows their prices. It builds links
that open each platform with as much as possible pre-filled, and says exactly what each link pre-fills.

`check` records how we know a link works, as of 2026-12-01:
  tested     — opened in a real browser from our servers and landed on the prefilled search
  documented — the platform's own published link format (e.g. Uber universal links)
  unverified — standard public URL pattern; the site blocks automated checks, so not tested by us
  home       — platform has no prefill support; opens its home page, the UI copies the addresses first
Only catalogue codes, dates, counts and coordinates go into URLs — never names, emails or phone numbers.
"""
from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import quote, urlencode

STATION = {"DEL": "NDLS", "BOM": "CSMT", "BLR": "SBC", "MAA": "MAS", "HYD": "SC", "CCU": "HWH", "PNQ": "PUNE",
           "AMD": "ADI", "COK": "ERS", "GOI": "MAO", "JAI": "JP", "UDR": "UDZ", "VNS": "BSB"}

# App-hailing reality differs by city; where unions or state rules restrict app cabs we say so instead of linking.
RIDE_APPS_DEFAULT_IN = ("rapido", "uber", "ola")
RIDE_APPS = {
    "GOI": (), "IXL": (), "IXZ": (),
    "DXB": ("careem", "uber"), "BKK": ("grab", "bolt"), "SIN": ("grab", "gojek"),
}
NO_APP_NOTE = {
    "GOI": "App cabs are restricted in Goa — use the state's GoaMiles app or the prepaid taxi counter",
    "IXL": "Leh runs on union taxis at fixed rates — use the taxi stand or ask your hotel",
    "IXZ": "Port Blair has no app cabs — use the prepaid taxi or auto counter",
}


def _l(name: str, url: str, prefills: list[str], check: str, note: str | None = None) -> dict[str, Any]:
    return {"name": name, "url": url, "prefills": prefills, "check": check, "note": note}


def intercity(*, o_code: str, d_code: str, o_city: str, d_city: str, day: date, adults: int, children: int,
              international: bool, overland: bool, o_ll: tuple[float, float], d_ll: tuple[float, float]) -> dict[str, list]:
    pax = adults + children
    out: dict[str, list] = {"flight": [
        _l("Google Flights", "https://www.google.com/travel/flights?" + urlencode(
            {"q": f"Flights to {d_code} from {o_code} on {day.isoformat()} for {pax} passengers"}), ["route", "date"], "tested"),
        _l("Skyscanner", f"https://www.skyscanner.co.in/transport/flights/{o_code.lower()}/{d_code.lower()}/{day:%y%m%d}/?"
           + urlencode({"adultsv2": adults, "childrenv2": "|".join(["8"] * children)} if children else {"adultsv2": adults}),
           ["route", "date", "travellers"], "unverified"),
        _l("MakeMyTrip", "https://www.makemytrip.com/flight/search?" + urlencode(
            {"itinerary": f"{o_code}-{d_code}-{day:%d/%m/%Y}", "tripType": "O", "paxType": f"A-{adults}_C-{children}_I-0",
             "intl": str(international).lower(), "cabinClass": "E"}), ["route", "date", "travellers"], "unverified"),
        _l("ixigo", "https://www.ixigo.com/search/result/flight?" + urlencode(
            {"from": o_code, "to": d_code, "date": f"{day:%d%m%Y}", "adults": adults, "children": children,
             "infants": 0, "class": "e"}), ["route", "date", "travellers"], "unverified"),
    ]}
    if international or not overland:
        return out
    s_o, s_d = STATION.get(o_code), STATION.get(d_code)
    if s_o and s_d:
        out["train"] = [
            _l("ConfirmTkt", f"https://www.confirmtkt.com/rbooking-d/trains/from/{s_o}/to/{s_d}/{day:%d-%m-%Y}",
               ["route", "date"], "tested"),
            _l("ixigo Trains", f"https://www.ixigo.com/search/result/train/{s_o}/{s_d}/{day:%d%m%Y}//1/0/0/0/ALL",
               ["route", "date"], "tested"),
            _l("IRCTC", "https://www.irctc.co.in/nget/train-search", [], "home",
               f"Official booking. Search {s_o} → {s_d} on {day:%d %b}"),
        ]
    out["bus"] = [
        _l("redBus", f"https://www.redbus.in/bus-tickets/{quote(o_city.lower())}-to-{quote(d_city.lower())}?"
           + urlencode({"onward": f"{day:%d-%b-%Y}"}), ["route", "date"], "unverified"),
    ]
    out["cab"] = [
        _l("Uber Intercity", _uber(o_ll, d_ll), ["pickup", "drop"], "documented"),
        _l("Ola Outstation", _ola(o_ll, d_ll), ["pickup", "drop"], "tested"),
    ]
    return out


def _uber(a: tuple[float, float], b: tuple[float, float]) -> str:
    return "https://m.uber.com/ul/?" + urlencode({"action": "setPickup", "pickup[latitude]": f"{a[0]:.5f}",
                                                  "pickup[longitude]": f"{a[1]:.5f}", "dropoff[latitude]": f"{b[0]:.5f}",
                                                  "dropoff[longitude]": f"{b[1]:.5f}"})


def _ola(a: tuple[float, float], b: tuple[float, float]) -> str:
    return "https://book.olacabs.com/?" + urlencode({"lat": f"{a[0]:.5f}", "lng": f"{a[1]:.5f}",
                                                     "drop_lat": f"{b[0]:.5f}", "drop_lng": f"{b[1]:.5f}"})


def ride_links(dest_code: str, a: tuple[float, float], b: tuple[float, float]) -> list[dict[str, Any]]:
    apps = RIDE_APPS.get(dest_code, RIDE_APPS_DEFAULT_IN)
    make = {
        "rapido": lambda: _l("Rapido", "https://www.rapido.bike/", [], "home", "bike · auto · cab — copies pickup & drop"),
        "uber": lambda: _l("Uber", _uber(a, b), ["pickup", "drop"], "documented"),
        "ola": lambda: _l("Ola", _ola(a, b), ["pickup", "drop"], "tested"),
        "careem": lambda: _l("Careem", "https://www.careem.com/en-ae/rides/", [], "home", "copies pickup & drop"),
        "grab": lambda: _l("Grab", "https://www.grab.com/", [], "home", "copies pickup & drop"),
        "bolt": lambda: _l("Bolt", "https://bolt.eu/", [], "home", "copies pickup & drop"),
        "gojek": lambda: _l("Gojek", "https://www.gojek.com/sg/", [], "home", "copies pickup & drop"),
    }
    return [make[x]() for x in apps]
