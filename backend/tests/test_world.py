"""195 countries from vendored open data, live feeds parsed offline, polite on rate limits."""
from datetime import date

import httpx

from app.live import world
from app.live.sources import LiveSources

DAY_HTML = """<section><p><b>Armed conflicts and attacks</b></p>
<ul><li><a rel="mw:WikiLink" href="./Sudanese_civil_war">Sudanese civil war</a>
  <ul><li>The <a href="./Sudan">Sudanese</a> Army reports fighting near Kurmuk. (<a href="https://apnews.com/x">AP</a>)</li></ul></li></ul>
<p><b>Science and technology</b></p>
<ul><li>Kenya launches its second earth-observation satellite. (<a href="https://reuters.com/y">Reuters</a>)</li></ul>
<p><b>Sports</b></p><ul><li>Japan wins the Asian rugby title.</li></ul></section>"""

GDACS = {"features": [
    {"geometry": {"type": "Point", "coordinates": [80.1, 13.0]}, "properties": {
        "eventtype": "TC", "alertlevel": "Red", "name": "Tropical Cyclone TEST-26", "iscurrent": "true", "todate": "2026-12-01T00:00:00",
        "fromdate": "2026-11-29T00:00:00", "affectedcountries": [{"iso2": "IN", "iso3": "IND"}], "severitydata": {"severitytext": "Cat 3"},
        "url": {"report": "https://www.gdacs.org/report.aspx?x"}}},
    {"geometry": {"type": "Point", "coordinates": [0, 0]}, "properties": {
        "eventtype": "DR", "alertlevel": "Orange", "name": "Old drought", "iscurrent": "false", "todate": "2020-01-01T00:00:00",
        "affectedcountries": [{"iso2": "KE"}]}},
]}


def mock_live():
    def handler(req: httpx.Request) -> httpx.Response:
        u = str(req.url)
        if "gdacs" in u:
            return httpx.Response(200, json=GDACS)
        if "Current_events" in u:
            return httpx.Response(200, text=DAY_HTML) if "November_30" in u else httpx.Response(404)
        if "page/summary" in u:
            return httpx.Response(200, json={"extract": "A country.", "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/X"}}})
        if "open-meteo" in u:
            return httpx.Response(200, json={"current": {"temperature_2m": 30.1, "precipitation": 0, "wind_speed_10m": 9, "weather_code": 1,
                                                         "time": "2026-12-01T12:00"}, "timezone": "Asia/Kolkata"})
        if "frankfurter" in u:
            return httpx.Response(200, json={"date": "2026-11-30", "rates": {"USD": 0.0108}})
        return httpx.Response(404)
    return LiveSources(transport=httpx.MockTransport(handler))


def test_all_195_countries_with_gateways():
    cs = world.countries()
    assert len(cs) == 195 and world.meta()["members"] == 193
    assert {c["cca3"] for c in cs if c["un_status"] == "observer"} == {"PSE", "VAT"}
    assert all(c["airport"]["iata"] and len(c["airport"]["iata"]) == 3 for c in cs)
    assert world.country("us")["airport"]["iata"] == "IAD" and world.country("AUS")["airport"]["iata"] == "SYD"
    assert "No scheduled" in world.country("UA")["airport"]["note"]


def test_current_events_parsing_and_classification():
    live = mock_live()
    sd = world.news_for(live, world.country("SD"), date(2026, 12, 1), days=2)
    assert sd["status"] == "partial" and sd["days_loaded"] == 1 and sd["counts"]["critical"] == 1  # Dec 1 page 404s in the mock
    it = sd["items"][0]
    assert it["topic"] == "Sudanese civil war" and it["sources"] == ["https://apnews.com/x"] and it["day"] == "2026-11-30"
    ke = world.news_for(live, world.country("KE"), date(2026, 12, 1), days=2)
    assert [i["kind"] for i in ke["items"]] == ["positive"]  # Science and technology, by Wikipedia's category
    assert world.news_for(live, world.country("FR"), date(2026, 12, 1), days=2)["items"] == []


def test_alerts_drop_stale_events():
    g = world.gdacs(mock_live())
    assert [a["name"] for a in g["data"]] == ["Tropical Cyclone TEST-26"]
    assert world.alerts_for(g, "IN")[0]["alert"] == "Red"


def test_rate_limit_cools_down_instead_of_hammering():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(429, headers={"retry-after": "60"})
    live = LiveSources(transport=httpx.MockTransport(handler))
    assert world.summary(live, world.country("KE"))["status"] == "unavailable"
    again = world.summary(live, world.country("JP"))
    assert again["status"] == "unavailable" and "Rate-limited" in again["error"] and len(calls) == 1


def test_country_endpoints(client, app):
    app.state.rt.live = mock_live()
    lst = client.get("/api/countries").json()
    assert len(lst["countries"]) == 195 and next(c for c in lst["countries"] if c["cca2"] == "IN")["alerts"] == 1
    india = client.get("/api/countries/IN?origin=lhr").json()
    assert india["plannable"] and india["alerts"]["items"][0]["type"] == "Tropical cyclone"
    assert india["weather"]["data"]["temp_c"] == 30.1 and india["flights"][0]["name"] == "Google Flights"
    assert "LHR" in india["flights"][0]["url"] and "DEL" in india["flights"][0]["url"]
    uae = client.get("/api/countries/ae").json()
    assert uae["plannable"] and uae["flights"] == []
    assert not client.get("/api/countries/KE").json()["plannable"]
    assert client.get("/api/countries/ZZ").status_code == 404
    ke = client.get("/api/countries/KE?passport=GB").json()["entry"]
    assert ke["status"] == "check_required" and ke["sources"][0]["url"].startswith("https://www.gov.uk/")
    assert client.get("/api/countries/AE?passport=US").json()["entry"]["sources"][0]["url"].startswith("https://u.ae/")
    assert client.get("/api/countries/IN/news").json()["items"] == []  # India not in the sample day
