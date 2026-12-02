"""Rooms: opt-in discovery, matching, invite-only membership, contact-detail guard, blocking."""
from tests.conftest import auth
from tests.test_demo_flow import say


def trip_to(client, h, text, start="2026-12-11", nights=3):
    tid = client.post("/api/trips", headers=h).json()["id"]
    say(client, h, tid, text)
    say(client, h, tid, action={"slot": "travellers", "value": {"adults": 1, "children": 0}, "label": "Just me"})
    say(client, h, tid, action={"slot": "start_date", "value": {"start_date": start, "nights": nights}})
    return tid


def profile(client, h, name, interests, discoverable=True, style="comfort"):
    r = client.put("/api/profile", headers=h, json={"display_name": name, "home_city": "Chennai", "interests": interests,
                                                    "style": style, "bio": "Here for the food", "discoverable": discoverable})
    assert r.status_code == 200, r.text


def test_matching_is_opt_in_and_reveals_no_identifiers(client):
    me, ana, ben, cy, dee = (auth(client, n) for n in ("Me Self", "Ana Rao", "Ben Das", "Cy Paul", "Dee Roy"))
    my_trip = trip_to(client, me, "4 days in Kochi from Chennai")
    profile(client, me, "Me", ["food", "heritage"])
    trip_to(client, ana, "4 days in Kochi from Chennai", start="2026-12-12")
    profile(client, ana, "Ana", ["food", "heritage"])
    trip_to(client, ben, "4 days in Kochi from Chennai", start="2026-12-13")
    profile(client, ben, "Ben", ["nightlife"], style="luxury")
    trip_to(client, cy, "4 days in Kochi from Chennai")
    profile(client, cy, "Cy", ["food"], discoverable=False)
    trip_to(client, dee, "4 days in Kochi from Chennai", start="2027-01-20")
    profile(client, dee, "Dee", ["food"])
    r = client.get(f"/api/trips/{my_trip}/matches", headers=me).json()
    names = [m["profile"]["display_name"] for m in r["matches"]]
    assert names == ["Ana", "Ben"]  # Cy hid their profile, Dee's dates don't overlap; Ana shares more
    assert "both into food, heritage" in r["matches"][0]["reasons"]
    blob = str(r)
    for leak in ("usr_", "trp_", "Rao", "Das", "@", "2026-12-12"):
        assert leak not in blob, leak
    # blocking removes them from matches both ways
    assert client.post("/api/blocks", headers=me, json={"handle": r["matches"][1]["handle"]}).json()["ok"]
    assert [m["profile"]["display_name"] for m in client.get(f"/api/trips/{my_trip}/matches", headers=me).json()["matches"]] == ["Ana"]


def test_room_invite_chat_and_access(client):
    me, ana, eve = auth(client, "Me Self"), auth(client, "Ana Rao"), auth(client, "Eve Out")
    my_trip = trip_to(client, me, "4 days in Kochi from Chennai")
    profile(client, me, "Me", ["food"])
    trip_to(client, ana, "4 days in Kochi from Chennai")
    profile(client, ana, "Ana", ["food"])
    handle = client.get(f"/api/trips/{my_trip}/matches", headers=me).json()["matches"][0]["handle"]
    room = client.post("/api/rooms", headers=me, json={"title": "Kochi food crawl", "trip_id": my_trip}).json()
    assert room["destination"] == "COK" and room["invite_code"]
    assert client.post(f"/api/rooms/{room['id']}/invite", headers=me, json={"handle": handle}).json()["ok"]
    inv = client.get("/api/rooms", headers=ana).json()["invites"]
    assert inv == [{"room_id": room["id"], "title": "Kochi food crawl", "from": "Me"}]
    assert client.get(f"/api/rooms/{room['id']}", headers=ana).status_code == 404  # invited isn't joined
    joined = client.post(f"/api/rooms/{room['id']}/accept", headers=ana).json()
    assert {m["name"] for m in joined["members"]} == {"Me", "Ana"} and joined["invite_code"] is None  # only owners see the code
    assert client.post(f"/api/rooms/{room['id']}/messages", headers=ana, json={"text": "Appam at 8?"}).status_code == 201
    bad = client.post(f"/api/rooms/{room['id']}/messages", headers=ana, json={"text": "call me on +91 98765 43210"})
    assert bad.status_code >= 400 and bad.json()["error"]["code"] == "rooms.contact_details"
    msgs = client.get(f"/api/rooms/{room['id']}", headers=me).json()["messages"]
    assert [(m["author"], m["text"], m["mine"]) for m in msgs] == [("Ana", "Appam at 8?", False)]
    # outsiders: no read, no post, no invite; a wrong code doesn't reveal anything
    for r in (client.get(f"/api/rooms/{room['id']}", headers=eve),
              client.post(f"/api/rooms/{room['id']}/messages", headers=eve, json={"text": "hi"}),
              client.post("/api/rooms/join", headers=eve, json={"code": "wrongcode1"})):
        assert r.status_code == 404
    # the owner's code lets a friend in directly
    assert client.post("/api/rooms/join", headers=eve, json={"code": room["invite_code"]}).status_code == 200
    # block hides their messages for the blocker only
    ana_handle = next(m["handle"] for m in client.get(f"/api/rooms/{room['id']}", headers=me).json()["members"] if m["name"] == "Ana")
    client.post("/api/blocks", headers=me, json={"handle": ana_handle})
    assert client.get(f"/api/rooms/{room['id']}", headers=me).json()["messages"] == []
    assert len(client.get(f"/api/rooms/{room['id']}", headers=eve).json()["messages"]) == 1


def test_profile_validation(client):
    h = auth(client, "Me Self")
    assert client.put("/api/profile", headers=h, json={"display_name": "Me", "interests": ["crypto"]}).status_code == 422
    assert client.put("/api/profile", headers=h, json={"display_name": "Me", "bio": "mail me a@b.co"}).status_code == 422
    p = client.get("/api/profile", headers=h).json()
    assert p["profile"] is None and "food" in p["interests"]
