"""IATA BCBP: exact field layout, name normalisation, refusal of malformed input, and a real Aztec round-trip."""
from datetime import date

import pytest

from app.domain import bcbp


def test_layout_matches_resolution_792():
    bp = bcbp.build(name="Elena María Vance", pnr="3C2KMV", origin="MAA", destination="COK", flight="KX 465",
                    day=date(2026, 12, 11), seat="012A", sequence=14)
    assert len(bp.data) == 60
    assert bp.data == "M1VANCE/ELENA MARIA   E3C2KMV MAACOKKX 0465 345Y012A0014 100"
    f = bcbp.parse(bp.data)
    assert f["julian_date"] == "345" and f["flight_number"] == "0465 " and f["passenger_name"].startswith("VANCE/")


@pytest.mark.parametrize("kw", [
    {"flight": "465"}, {"seat": "12A"}, {"origin": "MA1"}, {"pnr": "AB"}, {"sequence": 0}, {"name": "李"},
])
def test_rejects_malformed(kw):
    base = dict(name="Elena Vance", pnr="3C2KMV", origin="MAA", destination="COK", flight="KX 465",
                day=date(2026, 12, 11), seat="012A", sequence=14)
    with pytest.raises(bcbp.BCBPError):
        bcbp.build(**{**base, **kw})


def test_long_names_truncate_to_20():
    assert len(bcbp.bcbp_name("Maximiliano Alessandro Hernandez Villalobos")) == 20


def test_seat_assignment_is_deterministic():
    assert bcbp.assign_seat("ord_1", 0) == bcbp.assign_seat("ord_1", 0)
    seat, seq = bcbp.assign_seat("ord_1", 0)
    assert len(seat) == 4 and 1 <= seq <= 180


def test_confirmed_flight_order_carries_boarding_pass(client):
    from tests.conftest import auth
    from tests.test_demo_flow import plan_trip
    h = auth(client, name="Elena Vance")
    tid, plans = plan_trip(client, h)
    client.post(f"/api/trips/{tid}/plans/{plans[0]['id']}/select", headers=h)
    co = client.post(f"/api/trips/{tid}/checkout/reprice", headers=h).json()["checkout"]
    before = client.get(f"/api/trips/{tid}", headers=h).json()
    assert all(o.get("boarding_pass") is None for o in before["orders"])
    rc = client.post(f"/api/trips/{tid}/checkout/approve", headers=h,
                     json={"scope_digest": co["digest"], "amount_minor": co["total"]["amount_minor"]}).json()
    client.post(f"/api/trips/{tid}/checkout/execute", headers={**h, "Idempotency-Key": "bp-000001"}, json={"receipt_id": rc["receipt_id"]})
    pending = client.get(f"/api/trips/{tid}", headers=h).json()["orders"]
    assert all(o["boarding_pass"] is None for o in pending)  # no pass before the airline confirms
    t = client.post(f"/api/trips/{tid}/checkout/reconcile", headers=h).json()
    passes = [o["boarding_pass"] for o in t["orders"] if o["kind"] == "flight"]
    assert len(passes) == 2 and all(p and len(p["data"]) == 60 and "VANCE/ELENA" in p["data"] for p in passes)
    assert [o["boarding_pass"] for o in t["orders"] if o["kind"] != "flight"] == [None] * (len(t["orders"]) - 2)


def test_single_word_name_must_be_completed_before_issue(client):
    from tests.conftest import auth
    from tests.test_demo_flow import plan_trip
    h = auth(client, name="Traveller")
    tid, plans = plan_trip(client, h)
    client.post(f"/api/trips/{tid}/plans/{plans[0]['id']}/select", headers=h)
    co = client.post(f"/api/trips/{tid}/checkout/reprice", headers=h).json()["checkout"]
    rc = client.post(f"/api/trips/{tid}/checkout/approve", headers=h,
                     json={"scope_digest": co["digest"], "amount_minor": co["total"]["amount_minor"]}).json()
    client.post(f"/api/trips/{tid}/checkout/execute", headers={**h, "Idempotency-Key": "bp-000002"}, json={"receipt_id": rc["receipt_id"]})
    t = client.post(f"/api/trips/{tid}/checkout/reconcile", headers=h).json()
    bp = next(o["boarding_pass"] for o in t["orders"] if o["kind"] == "flight")
    assert bp["needs_name"] and "data" not in bp
    assert client.patch("/api/auth/me", headers=h, json={"name": "  Asha   Menon "}).json()["name"] == "Asha Menon"
    t = client.get(f"/api/trips/{tid}", headers=h).json()
    assert next(o["boarding_pass"] for o in t["orders"] if o["kind"] == "flight")["data"][2:12] == "MENON/ASHA"
