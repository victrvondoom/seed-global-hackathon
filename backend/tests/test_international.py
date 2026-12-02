"""World origins: DST-correct time zones, long-haul connections, cross-border rules."""
from datetime import date, datetime

import pytest

from app.suppliers.simulator.catalog import AIRPORTS, cross_border
from tests.conftest import auth
from tests.test_demo_flow import say


def test_real_time_zones_with_dst():
    assert AIRPORTS["LHR"].offset_on(date(2026, 12, 11)) == 0 and AIRPORTS["LHR"].offset_on(date(2026, 6, 11)) == 60
    assert AIRPORTS["JFK"].offset_on(date(2026, 12, 11)) == -300 and AIRPORTS["JFK"].offset_on(date(2026, 6, 11)) == -240
    assert AIRPORTS["SYD"].offset_on(date(2026, 12, 11)) == 660  # southern summer
    assert AIRPORTS["DEL"].offset_on(date(2026, 6, 11)) == 330


def test_cross_border_is_relative_to_the_traveller():
    assert cross_border("LHR", "COK") and cross_border("DEL", "DXB")
    assert not cross_border("DEL", "COK")


@pytest.mark.parametrize("text,origin,dest", [
    ("4 days in Kochi from London, 2 adults", "LHR", "COK"),
    ("5 days in Jaipur from New York, 2 adults", "JFK", "JAI"),
    ("4 days in Bangkok from Sydney, 2 adults", "SYD", "BKK"),
])
def test_plans_from_world_origins(client, text, origin, dest):
    h = auth(client, "Asha Menon")
    tid = client.post("/api/trips", headers=h).json()["id"]
    r = say(client, h, tid, text)
    assert r["trip"]["intent"]["origin"] == origin and r["trip"]["intent"]["destination"] == dest
    r = say(client, h, tid, action={"slot": "start_date", "value": {"start_date": "2026-12-11", "nights": 4}})
    plans = r["trip"]["search"]["plans"]
    assert plans, r["messages"][-1]
    flights = [i for i in plans[0]["itinerary"] if i["kind"] == "flight"]
    out = flights[0]
    assert out["place"]["name"].startswith(AIRPORTS[origin].city) or origin in out["title"]
    dep, arr = datetime.fromisoformat(out["start"]), datetime.fromisoformat(out["end"])
    # local times: true elapsed = arrival − departure − (dest offset − origin offset) must be a plausible long haul
    elapsed_h = ((arr - dep).total_seconds() / 60 - (AIRPORTS[dest].offset_on(arr.date()) - AIRPORTS[origin].offset_on(dep.date()))) / 60
    assert 6 < elapsed_h < 36, elapsed_h
    ins = client.get(f"/api/trips/{tid}/insights", headers=h).json()
    assert [o["mode"] for o in ins["transport"]["options"]] == ["flight"]
    assert "international" in ins["transport"]["overland_note"]


def test_entry_links_follow_passport_and_connections(client):
    h = auth(client, "Asha Menon")
    tid = client.post("/api/trips", headers=h).json()["id"]
    say(client, h, tid, "5 days in Jaipur from New York, 2 adults")
    say(client, h, tid, action={"slot": "start_date", "value": {"start_date": "2026-12-11", "nights": 4}})
    us = client.get(f"/api/trips/{tid}/entry?passport=us", headers=h).json()
    assert us["status"] == "check_required" and us["destination_country"] == "India"
    urls = [x["url"] for x in us["sources"]]
    assert "https://indianvisaonline.gov.in/evisa/" in urls and any("travel.state.gov" in u for u in urls)
    assert all(x["checked"] in ("loaded", "unverified") for x in us["sources"])
    assert "visa" not in us["message"].lower().split("check")[0]  # never asserts a rule, only says where to check
    indian = client.get(f"/api/trips/{tid}/entry?passport=IN", headers=h).json()
    assert indian["status"] in ("no_border", "check_required")
    if indian["status"] == "check_required":  # only when the plan connects abroad (e.g. via Dubai)
        assert indian["transit_countries"] and "India" not in indian["transit_countries"]
    assert client.get(f"/api/trips/{tid}/entry", headers=h).json()["status"] == "needs_passport"
    assert client.get(f"/api/trips/{tid}/entry?passport=ZZ", headers=h).json()["status"] == "unsupported_passport"


def test_fx_is_display_only_and_degrades(client):
    r = client.get("/api/fx").json()
    assert r["status"] == "unavailable" and "INR" in r["currencies"]  # live data off in tests


def test_fx_rates_parse_with_aed_peg():
    import httpx

    from app.live.sources import LiveSources
    s = LiveSources(transport=httpx.MockTransport(lambda req: httpx.Response(200, json={
        "date": "2026-11-30", "rates": {"USD": 0.0110, "GBP": 0.0090, "EUR": 0.0105}})))
    d = s.rates(("INR", "USD", "GBP", "EUR", "AED"))["data"]["per_inr"]
    assert d["INR"] == 1.0 and d["GBP"] == 0.009 and abs(d["AED"] - 0.0110 * 3.6725) < 1e-9
