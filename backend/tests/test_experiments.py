"""A/B testing: stable assignment, exposure-gated server-side conversions, and the statistics."""

from app.experiments import core, stats
from tests.conftest import auth


def test_assignment_is_stable_and_balanced():
    ids = [f"usr_{i:06d}" for i in range(20000)]
    first = [core.assign("landing_ideas", u) for u in ids]
    assert first == [core.assign("landing_ideas", u) for u in ids]
    share = first.count("ideas_shown") / len(ids)
    assert abs(share - 0.5) < 0.015
    assert stats.srm_p([first.count("ideas_shown"), first.count("ideas_hidden")], [50, 50]) > 0.001


def test_statistics_against_known_values():
    lo, hi = stats.wilson(10, 100)  # textbook: 0.0552 – 0.1744
    assert abs(lo - 0.0552) < 1e-3 and abs(hi - 0.1744) < 1e-3
    assert stats.wilson(0, 20)[0] == 0 and stats.wilson(0, 20)[1] > 0.1  # never a zero-width interval
    p = stats.two_proportion_p(100, 1000, 130, 1000)  # z ≈ 2.10 → p ≈ 0.036
    assert abs(p - 0.0357) < 2e-3
    assert stats.srm_p([5400, 4600], [50, 50]) < 1e-10  # 54/46 on 10k users is a broken split
    assert abs(stats.chi2_sf(3.841, 1) - 0.05) < 1e-3 and abs(stats.chi2_sf(5.991, 2) - 0.05) < 5e-3
    assert stats.n_per_arm(0.20, 0.05) == 1094  # 20% → 25%, α=0.05 two-sided, 80% power


def test_conversions_need_exposure_and_count_once(client):
    a, b = auth(client, "Ana Rao"), auth(client, "Ben Das")
    va = client.post("/api/experiments/landing_ideas/exposure", headers=a).json()["variant"]
    assert client.post("/api/experiments/landing_ideas/exposure", headers=a).json()["variant"] == va  # idempotent
    assert client.get("/api/experiments", headers=a).json()["landing_ideas"] == va
    for h in (a, b):  # b starts a trip but was never exposed, so must not count
        tid = client.post("/api/trips", headers=h).json()["id"]
        client.post(f"/api/trips/{tid}/messages", headers=h, json={"text": "Goa for 3 nights"})
        client.post(f"/api/trips/{tid}/messages", headers=h, json={"text": "from Delhi"})
    r = client.get("/api/experiments/landing_ideas/results", headers=a).json()
    users = {v["variant"]: v["users"] for v in r["metrics"][0]["variants"]}
    conv = {v["variant"]: v["conversions"] for v in r["metrics"][0]["variants"]}
    assert sum(users.values()) == 1 and users[va] == 1 and conv[va] == 1 and sum(conv.values()) == 1
    assert r["metrics"][0]["metric"] == "trip_started" and r["srm"]["ok"]
    treat = next(v for v in r["metrics"][0]["variants"] if v["variant"] == "ideas_hidden")
    assert treat["verdict"] == "not enough data yet"
    assert client.get("/api/experiments/nope/results", headers=a).status_code == 404


def test_teaching_scenarios_behave_like_the_statistics_say(client):
    r = client.get("/api/experiments/scenarios").json()
    s = {x["key"]: x for x in r["scenarios"]}
    assert r["needed_per_arm"] == 1094
    assert s["aa"]["verdict"] == "no detectable difference"
    assert s["lift"]["verdict"] == "significant win" and s["lift"]["p_value"] < 0.05
    assert s["underpowered"]["verdict"] == "not enough data yet"
    assert s["srm"]["verdict"].startswith("untrustworthy") and s["srm"]["srm_p"] < 1e-6
    pk = r["peeking"]
    assert abs(pk["fixed_horizon_false_positive"] - 0.05) < 0.015  # checking once keeps α honest
    assert pk["cumulative_false_positive"][-1]["rate"] > 0.15  # peeking 20 times inflates it several-fold
    rates = [x["rate"] for x in pk["cumulative_false_positive"]]
    assert rates == sorted(rates)
    ns = [x["users_per_arm"] for x in r["power"]]
    assert ns == sorted(ns, reverse=True)  # smaller lifts need more users
