"""Real-scenario sweep: drives a running API like messy users and buggy clients; prints every 5xx.
Usage: start the API on :8000 (WAYPOINT_LIVE_DATA_ENABLED=false recommended), then python scripts/scenarios.py"""
import concurrent.futures as cf
import json

import httpx

B = "http://127.0.0.1:8000/api"
c = httpx.Client(timeout=30, trust_env=False)
fails = []
def req(m, path, h=None, **kw):
    r = c.request(m, B + path, headers=h, **kw)
    if r.status_code >= 500:
        fails.append((m, path, r.status_code, r.text[:160], kw.get("json")))
    return r
def guest(name="Asha Menon"):
    return {"Authorization": "Bearer " + req("POST", "/auth/guest", json={"name": name}).json()["token"]}
def trip(h): return req("POST", "/trips", h).json()["id"]
def say(h, t, text=None, action=None): return req("POST", f"/trips/{t}/messages", h, json={"text": text or "", "action": action})

h = guest()
# 1. messy language
for text in ["honeymoon in goa next weekend for 2 under 50k", "kerala trip from bangalore 5 nights family of 4 in march",
             "Plan Leh from Mumbai", "bangkok from london 3 nights", "Trip to Paris from Delhi", "", "🏖️🌴✈️",
             "a" * 1000, "<script>alert(1)</script> goa", "गोवा यात्रा दिल्ली से", "رحلة إلى دبي من لندن",
             "goa on 31 Feb", "goa yesterday", "goa in 2 years", "goa for 0 nights", "goa for 40 nights",
             "9 adults and 8 children to jaipur", "0 adults to goa", "goa under 100 rupees", "goa budget ₹10,00,000",
             "udaipur from sydney 4 nights 2 adults", "port blair from chennai 3 nights 2 adults on 11 dec"]:
    t = trip(h)
    r = say(h, t, text)
    if r.status_code not in (200, 422, 429):
        fails.append(("MSG", text[:40], r.status_code, r.text[:160], None))
# 2. flow abuse on a real booking
t = trip(h)
say(h, t, "4 days in Kochi from Chennai, 2 adults")
r = say(h, t, action={"slot": "start_date", "value": {"start_date": "2026-12-20", "nights": 3}})
plans = r.json()["trip"]["search"]["plans"]
req("POST", f"/trips/{t}/plans/nope/select", h)
req("POST", f"/trips/{t}/checkout/execute", {**h, "Idempotency-Key": "abcdefgh1"}, json={"receipt_id": "rcp_fake"})
req("POST", f"/trips/{t}/plans/{plans[0]['id']}/select", h)
co = req("POST", f"/trips/{t}/checkout/reprice", h).json()["checkout"]
a1 = req("POST", f"/trips/{t}/checkout/approve", h, json={"scope_digest": co["digest"], "amount_minor": co["total"]["amount_minor"]}).json()
a2 = req("POST", f"/trips/{t}/checkout/approve", h, json={"scope_digest": co["digest"], "amount_minor": co["total"]["amount_minor"]})
req("POST", f"/trips/{t}/checkout/approve", h, json={"scope_digest": co["digest"], "amount_minor": 1})
req("POST", f"/trips/{t}/lab/delay", h, json={"minutes": 120})  # before booking
with cf.ThreadPoolExecutor(4) as ex:  # double-submit execute
    rs = list(ex.map(lambda k: c.post(B + f"/trips/{t}/checkout/execute", headers={**h, "Idempotency-Key": k}, json={"receipt_id": a1.get("receipt_id", "x")}),
                     ["dup-key-0001", "dup-key-0001", "other-key-02", "other-key-03"]))
for r in rs:
    if r.status_code >= 500:
        fails.append(("EXEC-PAR", "", r.status_code, r.text[:160], None))
req("POST", f"/trips/{t}/checkout/reconcile", h)
req("POST", f"/trips/{t}/checkout/reprice", h)
req("POST", f"/trips/{t}/plans/release", h)
say(h, t, "make it 5 nights instead")
tv = req("POST", f"/trips/{t}/lab/delay", h, json={"minutes": 120}).json()
if tv.get("disruptions"):
    d = tv["disruptions"][-1]
    for o in d["options"]:
        rr = req("POST", f"/trips/{t}/disruptions/{d['id']}/options/{o['id']}/approve", h, json={"scope_digest": o["scope_digest"], "amount_minor": o["delta"]["amount_minor"]})
        rid = rr.json().get("receipt_id")
        req("POST", f"/trips/{t}/disruptions/{d['id']}/options/{o['id']}/apply", h, json={"receipt_id": rid})
        req("POST", f"/trips/{t}/disruptions/{d['id']}/options/{o['id']}/apply", h, json={"receipt_id": rid})  # apply twice
    req("GET", f"/trips/{t}/disruptions/{d['id']}/notice", h)
for p in ("/insights", "/forge", "/entry?passport=XX", "/entry?passport=gb", "/matches", "/ledger"):
    req("GET", f"/trips/{t}{p}", h)
# 3. concurrency on a fresh trip
t2 = trip(h)
say(h, t2, "goa from delhi 3 nights 2 adults")
with cf.ThreadPoolExecutor(6) as ex:
    rs = list(ex.map(lambda x: c.post(B + f"/trips/{t2}/messages", headers=h, json={"text": x}), ["from mumbai", "4 nights", "3 adults", "under 60k", "from pune", "2 nights"]))
for r in rs:
    if r.status_code >= 500:
        fails.append(("MSG-PAR", "", r.status_code, r.text[:160], None))
# 4. empty trip endpoints & odd inputs
t3 = trip(h)
for p in ("/insights", "/forge", "/entry", "/matches", "/checkout/reprice", "/plans/release"):
    req("POST" if p.startswith(("/checkout", "/plans")) else "GET", f"/trips/{t3}{p}", h)
for code in ("xx", "IND", "va", "%20", "toolongcode", "AQ"):
    req("GET", f"/countries/{code}?origin=12&passport=<b>")
# 5. names for boarding passes
for nm in ("José Ñúñez", "李 小龙", "O'Brien-Smith Jr.", "  ", "A"):
    req("PATCH", "/auth/me", h, json={"name": nm})
    req("GET", f"/trips/{t}", h)
print(json.dumps(fails, indent=1, ensure_ascii=False) if fails else "NO 5xx")
