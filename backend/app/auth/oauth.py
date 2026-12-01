"""Sign in with Google, GitHub or Microsoft: OAuth 2.0 authorization code + PKCE (RFC 7636, S256).

Providers are enabled only when the operator sets their client id and secret (registered in each
provider's developer console with redirect URI  <public_app_url>/auth/callback/<provider>).
"""
from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx


@dataclass(frozen=True)
class Provider:
    key: str
    label: str
    authorize: str
    token: str
    userinfo: str
    scope: str


PROVIDERS = {p.key: p for p in (
    Provider("google", "Google", "https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token",
             "https://openidconnect.googleapis.com/v1/userinfo", "openid email profile"),
    Provider("github", "GitHub", "https://github.com/login/oauth/authorize", "https://github.com/login/oauth/access_token",
             "https://api.github.com/user", "read:user user:email"),
    Provider("microsoft", "Microsoft", "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
             "https://login.microsoftonline.com/common/oauth2/v2.0/token", "https://graph.microsoft.com/oidc/userinfo",
             "openid email profile"),
)}


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def authorize_url(p: Provider, client_id: str, redirect_uri: str, state: str, challenge: str) -> str:
    q = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri, "scope": p.scope, "state": state,
         "code_challenge": challenge, "code_challenge_method": "S256"}
    if p.key == "google":
        q["prompt"] = "select_account"
    return f"{p.authorize}?{urlencode(q)}"


@dataclass(frozen=True)
class Identity:
    subject: str
    email: str | None
    email_verified: bool
    name: str | None
    access_token: str
    refresh_token: str | None
    scopes: str | None


def exchange(http: httpx.Client, p: Provider, client_id: str, client_secret: str, redirect_uri: str, code: str,
             verifier: str) -> Identity:
    r = http.post(p.token, data={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
                                 "client_id": client_id, "client_secret": client_secret, "code_verifier": verifier},
                  headers={"Accept": "application/json"})
    tok: dict[str, Any] = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code != 200 or "access_token" not in tok:
        raise ValueError(f"token exchange failed: {tok.get('error', r.status_code)}")
    h = {"Authorization": f"Bearer {tok['access_token']}", "Accept": "application/json"}
    u = http.get(p.userinfo, headers=h).raise_for_status().json()
    if p.key == "github":
        emails = http.get("https://api.github.com/user/emails", headers=h)
        primary = next((e for e in (emails.json() if emails.status_code == 200 else []) if e.get("primary")), {})
        return Identity(str(u["id"]), primary.get("email"), bool(primary.get("verified")), u.get("name") or u.get("login"),
                        tok["access_token"], tok.get("refresh_token"), tok.get("scope"))
    return Identity(str(u["sub"]), u.get("email"), bool(u.get("email_verified")), u.get("name"),
                    tok["access_token"], tok.get("refresh_token"), tok.get("scope"))
