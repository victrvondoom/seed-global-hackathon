"""Regressions found by driving the API like real users (see docs/SPEC.md §10)."""
import concurrent.futures as cf

import pytest
from fastapi.testclient import TestClient

from tests.conftest import auth
from tests.test_demo_flow import plan_trip, say


@pytest.mark.parametrize("text,bad", [("goa for 0 nights", 0), ("goa for 40 nights", 40)])
def test_out_of_range_nights_are_refused_politely(client, text, bad):
    h = auth(client)
    tid = client.post("/api/trips", headers=h).json()["id"]
    r = say(client, h, tid, text)  # used to 500 on TripIntent validation
    notice = next(p["text"] for p in r["messages"][-1]["parts"] if p["type"] == "notice")
    assert f"ignored “{bad} nights”" in notice and r["trip"]["intent"]["nights"] is None


@pytest.mark.parametrize("text,country", [("Trip to Paris from Delhi", "FR"), ("london trip", "GB")])
def test_gateway_cities_are_not_silently_accepted_as_destinations(client, text, country):
    h = auth(client)
    tid = client.post("/api/trips", headers=h).json()["id"]
    r = say(client, h, tid, text)  # used to accept CDG/LHR, then fail three steps later
    assert r["trip"]["intent"]["destination"] is None
    msg = " ".join(p.get("text", "") for p in r["messages"][-1]["parts"])
    assert "can't plan" in msg and f"/world/{country}" in msg


def test_unexpected_errors_return_json_with_reference(app):
    from app.services import copilot

    def boom(*a, **k):
        raise RuntimeError("simulated bug")
    real = copilot.handle
    copilot.handle = boom
    try:
        with TestClient(app, raise_server_exceptions=False) as c:
            h = auth(c)
            tid = c.post("/api/trips", headers=h).json()["id"]
            r = c.post(f"/api/trips/{tid}/messages", headers=h, json={"text": "goa"})
    finally:
        copilot.handle = real
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal" and r.json()["error"]["details"]["ref"]
    assert "simulated bug" not in r.text  # internals are logged, not leaked


def test_parallel_execute_never_double_books(client):
    h = auth(client)
    tid, plans = plan_trip(client, h)
    client.post(f"/api/trips/{tid}/plans/{plans[0]['id']}/select", headers=h)
    co = client.post(f"/api/trips/{tid}/checkout/reprice", headers=h).json()["checkout"]
    rc = client.post(f"/api/trips/{tid}/checkout/approve", headers=h,
                     json={"scope_digest": co["digest"], "amount_minor": co["total"]["amount_minor"]}).json()["receipt_id"]
    keys = ["same-key-001", "same-key-001", "diff-key-002", "diff-key-003"]
    with cf.ThreadPoolExecutor(4) as ex:
        codes = list(ex.map(lambda k: client.post(f"/api/trips/{tid}/checkout/execute", headers={**h, "Idempotency-Key": k},
                                                  json={"receipt_id": rc}).status_code, keys))
    assert codes.count(200) >= 1 and all(c in (200, 409) for c in codes)
    t = client.post(f"/api/trips/{tid}/checkout/reconcile", headers=h).json()
    comps = [o["component"] for o in t["orders"]]
    assert comps and len(comps) == len(set(comps))
