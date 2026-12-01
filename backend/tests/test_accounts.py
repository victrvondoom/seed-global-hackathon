"""External sign-in (PKCE, single-use state, no silent merges), encrypted tokens, plugin access tokens."""
import base64
import hashlib
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import Settings
from app.core.crypto import Vault, VaultError
from app.main import create_app
from tests.conftest import auth
from tests.test_demo_flow import plan_trip


class FakeGitHub:
    """Validates PKCE like the real provider: the verifier must hash to the challenge it was given."""
    def __init__(self):
        self.challenges, self.users = {}, {}

    def authorize(self, url, user):
        q = parse_qs(urlparse(url).query)
        assert q["code_challenge_method"] == ["S256"] and q["redirect_uri"] == ["http://localhost:5173/auth/callback/github"]
        code = f"code-{len(self.challenges)}"
        self.challenges[code], self.users[code] = q["code_challenge"][0], user
        return code, q["state"][0]

    def handler(self, req: httpx.Request) -> httpx.Response:
        if req.url.path == "/login/oauth/access_token":
            f = parse_qs(req.content.decode())
            code, ver = f["code"][0], f["code_verifier"][0]
            ch = base64.urlsafe_b64encode(hashlib.sha256(ver.encode()).digest()).decode().rstrip("=")
            if self.challenges.get(code) != ch:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": f"gho_SECRET_{code}", "scope": "read:user"})
        tok = req.headers["authorization"].split("gho_SECRET_")[1]
        u = self.users[tok]
        if req.url.path == "/user":
            return httpx.Response(200, json={"id": u["id"], "login": u["login"], "name": u["name"]})
        return httpx.Response(200, json=[{"email": u["email"], "primary": True, "verified": True}])


@pytest.fixture
def gh(tmp_path):
    app = create_app(Settings(database_url=f"sqlite:///{tmp_path}/t.db", supplier_ack_delay_seconds=0, auto_reconcile=False,
                              fixed_now=datetime(2026, 11, 26, 6, 0, tzinfo=timezone.utc), gemini_api_key=None,
                              google_maps_api_key=None, live_data_enabled=False, oauth_github_client_id="cid",
                              oauth_github_client_secret="csecret"))
    fake = FakeGitHub()
    app.state.rt.oauth_http = httpx.Client(transport=httpx.MockTransport(fake.handler))
    with TestClient(app) as c:
        yield c, fake, app


def sign_in(c, fake, user, headers=None, link=False):
    url = c.post("/api/auth/oauth/github/start", json={"link": link}, headers=headers or {}).json()["authorize_url"]
    code, state = fake.authorize(url, user)
    return c.post("/api/auth/oauth/github/callback", json={"code": code, "state": state}), state, code


ANA = {"id": 101, "login": "ana", "name": "Ana Rao", "email": "ana@example.com"}


def test_only_configured_providers_are_offered(gh, client):
    assert gh[0].get("/api/auth/providers").json()["providers"] == [{"key": "github", "label": "GitHub"}]
    assert client.get("/api/auth/providers").json()["providers"] == []
    assert client.post("/api/auth/oauth/github/start", json={}).status_code == 404


def test_sign_in_with_pkce_and_encrypted_tokens(gh):
    c, fake, app = gh
    r, state, code = sign_in(c, fake, ANA)
    assert r.status_code == 200, r.text
    tok = r.json()["token"]
    conn = c.get("/api/connections", headers={"Authorization": f"Bearer {tok}"}).json()["accounts"]
    assert conn[0]["provider"] == "github" and conn[0]["email"] == "ana@example.com" and "token" not in str(conn)
    with app.state.rt.db.engine.connect() as db:
        raw = db.execute(text("select access_token_enc from connected_accounts")).scalar()
    assert raw.startswith("v1.") and "gho_SECRET" not in raw
    assert app.state.rt.vault.open(raw, "github:101") == f"gho_SECRET_{code}"
    # same GitHub account signs in to the same Waypoint user
    again, _, _ = sign_in(c, fake, ANA)
    me = lambda t: c.get("/api/auth/me", headers={"Authorization": f"Bearer {t}"}).json()["id"]
    assert me(again.json()["token"]) == me(tok)
    # state is single use: replaying the callback fails
    assert c.post("/api/auth/oauth/github/callback", json={"code": code, "state": state}).json()["error"]["code"] == "oauth.bad_state"


def test_forged_and_expired_state(gh, monkeypatch):
    c, fake, app = gh
    assert c.post("/api/auth/oauth/github/callback", json={"code": "x" * 8, "state": "y" * 32}).status_code == 400
    url = c.post("/api/auth/oauth/github/start", json={}).json()["authorize_url"]
    code, state = fake.authorize(url, ANA)
    with app.state.rt.db.engine.begin() as db:
        db.execute(text("update oauth_states set created_at = :t"), {"t": datetime.now(timezone.utc) - timedelta(minutes=11)})
    assert c.post("/api/auth/oauth/github/callback", json={"code": code, "state": state}).json()["error"]["code"] == "oauth.expired"


def test_email_never_merges_accounts_but_linking_works(gh):
    c, fake, _ = gh
    reg = c.post("/api/auth/register", json={"name": "Ana Rao", "email": "ana@example.com", "password": "correct horse"}).json()
    r, _, _ = sign_in(c, fake, ANA)
    assert r.json()["user"]["id"] != reg["user"]["id"]  # matching email did NOT take over the existing account
    bob = c.post("/api/auth/register", json={"name": "Bob", "email": "bob@example.com", "password": "correct horse"}).json()
    linked, _, _ = sign_in(c, fake, {"id": 202, "login": "bob", "name": "Bob", "email": "bob@example.com"},
                           headers={"Authorization": f"Bearer {bob['token']}"}, link=True)
    assert linked.json()["linked"] and linked.json()["user"]["id"] == bob["user"]["id"]
    # Ana's GitHub can't be linked to Bob
    stolen, _, _ = sign_in(c, fake, ANA, headers={"Authorization": f"Bearer {bob['token']}"}, link=True)
    assert stolen.json()["error"]["code"] == "oauth.already_linked"


def test_personal_access_tokens_cannot_spend_money(client):
    h = auth(client, "Asha Menon")
    tok = client.post("/api/tokens", headers=h, json={"name": "Claude", "days": 30}).json()
    assert tok["token"].startswith("wpt_")
    th = {"Authorization": f"Bearer {tok['token']}"}
    tid, plans = plan_trip(client, th)  # plugins can plan
    client.post(f"/api/trips/{tid}/plans/{plans[0]['id']}/select", headers=th)
    co = client.post(f"/api/trips/{tid}/checkout/reprice", headers=th).json()["checkout"]
    denied = client.post(f"/api/trips/{tid}/checkout/approve", headers=th,
                         json={"scope_digest": co["digest"], "amount_minor": co["total"]["amount_minor"]})
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "auth.human_required"
    assert client.post("/api/tokens", headers=th, json={"name": "x"}).status_code == 403  # tokens can't mint tokens
    ok = client.post(f"/api/trips/{tid}/checkout/approve", headers=h,
                     json={"scope_digest": co["digest"], "amount_minor": co["total"]["amount_minor"]})
    assert ok.status_code == 200  # the human session can
    listed = client.get("/api/connections", headers=h).json()["tokens"]
    assert listed[0]["prefix"] == tok["token"][:10] and "token" not in listed[0]
    assert client.delete(f"/api/tokens/{tok['id']}", headers=h).json()["ok"]
    assert client.get("/api/trips", headers=th).status_code == 401


def test_vault_rejects_tampering_and_wrong_context():
    v = Vault(b"k" * 32)
    s = v.seal("secret", "github:1")
    assert v.open(s, "github:1") == "secret"
    for bad in (lambda: v.open(s, "github:2"), lambda: v.open(s[:-2] + ("A" if s[-2] != "A" else "B") + s[-1], "github:1"),
                lambda: Vault(b"x" * 32).open(s, "github:1")):
        with pytest.raises(VaultError):
            bad()
