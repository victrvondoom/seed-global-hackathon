"""Contract: a client holding only public API responses can independently re-derive every hash the
server asks it to trust — the audit chain and each approval scope digest. The web app does exactly
this in the browser, so these responses must carry everything needed and nothing JS can't reproduce."""
from datetime import datetime

from app.core.canonical import canonical_json, digest, sha256_hex
from app.domain.ledger import GENESIS
from tests.conftest import auth
from tests.test_demo_flow import plan_trip


def _no_floats(obj, path="$"):
    # JSON.stringify renders 1.0 as "1" while Python renders "1.0": floats would break browser hashing.
    if isinstance(obj, float):
        raise AssertionError(f"float at {path}: {obj!r}")
    if isinstance(obj, dict):
        for k, v in obj.items():
            _no_floats(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _no_floats(v, f"{path}[{i}]")


def test_client_can_reverify_ledger_and_scopes(client):
    h = auth(client)
    tid, plans = plan_trip(client, h)
    t = client.post(f"/api/trips/{tid}/plans/{plans[0]['id']}/select", headers=h).json()
    t = client.post(f"/api/trips/{tid}/checkout/reprice", headers=h).json()
    co = t["checkout"]

    # Booking scope: what the traveller is shown is exactly what the digest commits to.
    _no_floats(co["scope"])
    assert digest(co["scope"]) == co["digest"]
    assert co["scope"]["total_minor"] == co["total"]["amount_minor"]

    rc = client.post(f"/api/trips/{tid}/checkout/approve", headers=h,
                     json={"scope_digest": co["digest"], "amount_minor": co["total"]["amount_minor"]}).json()
    client.post(f"/api/trips/{tid}/checkout/execute", headers={**h, "Idempotency-Key": "verify-0001"},
                json={"receipt_id": rc["receipt_id"]})
    client.post(f"/api/trips/{tid}/checkout/reconcile", headers=h)
    t = client.post(f"/api/trips/{tid}/lab/delay", headers=h, json={"minutes": 120}).json()
    for opt in t["disruptions"][-1]["options"]:
        _no_floats(opt["scope"])
        assert digest(opt["scope"]) == opt["scope_digest"], opt["id"]

    # Server time is exposed so clients can count down quote validity on the business clock.
    datetime.fromisoformat(t["server_now"])

    # Ledger: recompute the whole chain from the response alone.
    led = client.get(f"/api/trips/{tid}/ledger", headers=h).json()
    prev = GENESIS
    for i, e in enumerate(led["events"], start=1):
        _no_floats(e["payload"], f"event[{e['seq']}]")
        body = canonical_json({k: e[k] for k in ("seq", "type", "actor", "summary", "payload", "ts")})
        assert e["seq"] == i and e["prev_hash"] == prev and e["hash"] == sha256_hex(prev + body), e["seq"]
        prev = e["hash"]
    assert prev == led["head"] and led["verified"]
