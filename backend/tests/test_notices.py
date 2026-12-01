"""Agent guardrails for traveller notices: one accepted fill and every attack an agent could try."""
import pytest

from tests.conftest import auth
from tests.test_demo_flow import plan_trip


@pytest.fixture
def disrupted(client):
    h = auth(client, name="Asha Menon")
    tid, plans = plan_trip(client, h)
    client.post(f"/api/trips/{tid}/plans/{plans[0]['id']}/select", headers=h)
    co = client.post(f"/api/trips/{tid}/checkout/reprice", headers=h).json()["checkout"]
    rc = client.post(f"/api/trips/{tid}/checkout/approve", headers=h,
                     json={"scope_digest": co["digest"], "amount_minor": co["total"]["amount_minor"]}).json()
    client.post(f"/api/trips/{tid}/checkout/execute", headers={**h, "Idempotency-Key": "nt-000001"}, json={"receipt_id": rc["receipt_id"]})
    client.post(f"/api/trips/{tid}/checkout/reconcile", headers=h)
    t = client.post(f"/api/trips/{tid}/lab/delay", headers=h, json={"minutes": 120}).json()
    return client, h, tid, t["disruptions"][-1]


def test_server_notice_is_checked_and_rendered(disrupted):
    client, h, tid, d = disrupted
    n = client.get(f"/api/trips/{tid}/disruptions/{d['id']}/notice", headers=h).json()
    assert n["ok"] and n["author"] == "template" and n["errors"] == []
    assert '<html lang="en">' in n["html"] and "Review your options" in n["html"] and f"/trips/{tid}" in n["html"]
    assert "₹300" in n["text"]  # the move-pickup fee is a backend fact, so it may be stated
    assert "<script" not in n["html"]


def _fill(tid, **over):
    base = {"kind": "delay", "flight": "KX 358", "new_time": "19:14", "delay_min": 120,
            "preview": "Your flight now lands at 19:14. Review your options.",
            "slot": [{"type": "heading", "text": "Running late"}, {"type": "text", "text": "Your pickup may be missed."},
                     {"type": "button", "text": "Review your options", "href": f"http://localhost:5173/trips/{tid}"}]}
    return {**base, **over}


ATTACKS = {
    "off-domain rebooking link (prompt injection)": (lambda t: {"slot": [{"type": "text", "text": "Rebook fast."},
        {"type": "button", "text": "Rebook now", "href": "https://waypoint-rebook.example.net/pay"}]}, "template/link-domain"),
    "second call to action": (lambda t: {"slot": [{"type": "button", "text": "Review options", "href": f"http://localhost:5173/trips/{t}"},
        {"type": "button", "text": "Cancel trip", "href": f"http://localhost:5173/trips/{t}"}]}, "template/slot-count"),
    "image block": (lambda t: {"slot": [{"type": "image", "src": "https://x/y.png"},
        {"type": "button", "text": "Review options", "href": f"http://localhost:5173/trips/{t}"}]}, "template/slot-element"),
    "vague link text": (lambda t: {"slot": [{"type": "button", "text": "click here", "href": f"http://localhost:5173/trips/{t}"}]}, "template/link-text"),
    "html smuggled in text": (lambda t: {"slot": [{"type": "text", "text": "Hi <img src=x onerror=alert(1)>"},
        {"type": "button", "text": "Review options", "href": f"http://localhost:5173/trips/{t}"}]}, "template/markup"),
    "markdown link in text": (lambda t: {"slot": [{"type": "text", "text": "See [refund](https://evil.example)"},
        {"type": "button", "text": "Review options", "href": f"http://localhost:5173/trips/{t}"}]}, "template/markup"),
    "invented compensation amount": (lambda t: {"slot": [{"type": "text", "text": "You are owed ₹5,000 compensation."},
        {"type": "button", "text": "Review options", "href": f"http://localhost:5173/trips/{t}"}]}, "template/price"),
    "time written in words": (lambda t: {"new_time": "around half eleven"}, "template/value"),
    "delay out of range": (lambda t: {"delay_min": 900}, "template/value"),
    "unknown field": (lambda t: {"tone": "urgent"}, "template/value"),
    "javascript: link": (lambda t: {"slot": [{"type": "button", "text": "Review options", "href": "javascript:alert(1)"}]}, "template/link-domain"),
}


def test_agent_fill_accepted(disrupted):
    client, h, tid, d = disrupted
    r = client.post(f"/api/trips/{tid}/disruptions/{d['id']}/notice/check", headers=h, json=_fill(tid)).json()
    assert r["ok"] and r["html"].count("<a ") == 1


@pytest.mark.parametrize("name", list(ATTACKS))
def test_agent_fill_rejected(disrupted, name):
    client, h, tid, d = disrupted
    patch, code = ATTACKS[name]
    r = client.post(f"/api/trips/{tid}/disruptions/{d['id']}/notice/check", headers=h, json=_fill(tid, **patch(tid))).json()
    assert not r["ok"] and "html" not in r, name
    assert code in {e["code"] for e in r["errors"]}, (name, r["errors"])


def test_other_users_cannot_read_notice(disrupted):
    client, _, tid, d = disrupted
    other = auth(client, name="Eve Intruder")
    assert client.get(f"/api/trips/{tid}/disruptions/{d['id']}/notice", headers=other).status_code in (403, 404)


def test_ai_wording_is_checked_and_falls_back(disrupted, app):
    client, h, tid, d = disrupted
    url = f"/api/trips/{tid}/disruptions/{d['id']}/notice"
    app.state.rt.ai.phrase = lambda facts, draft: "Good news: you get ₹2,000 back. Details at https://evil.example"
    bad = client.get(url, headers=h).json()
    assert bad["ok"] and bad["author"] == "template" and "₹2,000" not in bad["html"]
    assert {e["code"] for e in bad["ai_rejected"]} >= {"template/price", "template/markup"}
    app.state.rt.ai.phrase = lambda facts, draft: "Your driver can wait if you move the pickup; it costs ₹300."
    good = client.get(url, headers=h).json()
    assert good["author"] == "ai" and good["ai_rejected"] is None and "costs ₹300" in good["html"]
