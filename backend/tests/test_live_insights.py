"""Live evidence: parsing, graceful failure, transport rules and the /insights contract — all offline."""
from datetime import date

import httpx

from app.live.insights import transport_options
from app.live.sources import LiveSources
from tests.conftest import auth
from tests.test_demo_flow import plan_trip

CHENNAI, KOCHI, PORT_BLAIR = {"lat": 12.99, "lng": 80.17}, {"lat": 10.15, "lng": 76.40}, {"lat": 11.64, "lng": 92.73}
FLIGHT = {"cost": {"amount_minor": 1_096_000, "currency": "INR"}, "hours": 1.2}


def _road(km, h=10.0):
    return {"status": "live", "source": "osrm", "url": "u", "data": {"km": km, "drive_hours": h}}


def test_overland_modes_are_estimates_and_ranked():
    t = transport_options(origin=CHENNAI, dest=KOCHI, international=False, pax=2, flight=FLIGHT, road=_road(698.2, 9.4))
    modes = {o["mode"]: o for o in t["options"]}
    assert set(modes) == {"flight", "bus", "train", "cab"}
    assert modes["flight"]["bookable"] and all(not o["bookable"] for m, o in modes.items() if m != "flight")
    assert all(o["evidence"] == "estimate" for m, o in modes.items() if m != "flight")
    assert "fastest" in modes["flight"]["best"] and "greenest" in modes["bus"]["best"]
    assert modes["train"]["cost"]["amount_minor"] == round(698.2 * 1.4 * 2 * 2 / 10) * 10 * 100


def test_sea_crossing_and_international_have_no_overland():
    # OSRM really returns ~3,879 km Chennai→Port Blair by looping the coast; that is not a road trip.
    island = transport_options(origin=CHENNAI, dest=PORT_BLAIR, international=False, pax=2, flight=FLIGHT, road=_road(3879.1, 51))
    assert [o["mode"] for o in island["options"]] == ["flight"] and "sea" in island["overland_note"]
    intl = transport_options(origin=CHENNAI, dest=KOCHI, international=True, pax=1, flight=FLIGHT, road=_road(700))
    assert [o["mode"] for o in intl["options"]] == ["flight"]


def _client(routes):
    def handler(req: httpx.Request) -> httpx.Response:
        for frag, resp in routes.items():
            if frag in str(req.url):
                return resp
        return httpx.Response(404)
    return LiveSources(transport=httpx.MockTransport(handler))


def test_sources_parse_and_degrade():
    s = _client({
        "adsb.lol": httpx.Response(200, json={"ac": [{"flight": "AIC512 ", "t": "A320", "r": "VT-X", "alt_baro": 4200, "gs": 210},
                                                      {"flight": "IGO1", "alt_baro": "ground"}]}),
        "frankfurter": httpx.Response(200, json={"rates": {"2026-10-30": {"USD": 0.0114}, "2026-11-30": {"USD": 0.0110}}}),
        "worldbank": httpx.Response(500),
    })
    air = s.air_traffic("COK", 10.15, 76.40)
    assert air["status"] == "live" and air["data"]["airborne"] == 1 and air["data"]["on_ground"] == 1
    assert air["data"]["sample"][0]["callsign"] == "AIC512"
    fx = s.fx("AED", date(2026, 11, 30))["data"]
    assert abs(fx["inr_per_unit"] - 1 / 0.0110 / 3.6725) < 1e-3 and fx["change_pct"] > 0  # rupee weakened
    cpi = s.india_cpi()
    assert cpi["status"] == "unavailable" and "500" in cpi["error"]
    assert s.air_traffic("COK", 10.15, 76.40)["status"] == "cached"
    assert LiveSources(enabled=False).india_cpi()["status"] == "unavailable"


def test_insights_endpoint_without_network(client):
    h = auth(client)
    tid, plans = plan_trip(client, h)
    r = client.get(f"/api/trips/{tid}/insights", headers=h)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["sky"]["status"] == "unavailable"
    assert [o["mode"] for o in j["transport"]["options"]] == ["flight"]  # road unavailable → only the real quote
    assert "unavailable" in j["transport"]["overland_note"].lower()
    keys = {s["key"] for s in j["price_story"]}
    assert {"seats", "lead", "season", "tod", "weather"} <= keys
    assert all(s["evidence"] in ("observed", "live", "cached", "stale", "model", "unavailable") for s in j["price_story"])
    fresh = client.post("/api/trips", headers=h).json()["id"]
    assert client.get(f"/api/trips/{fresh}/insights", headers=h).status_code in (400, 409, 422)
