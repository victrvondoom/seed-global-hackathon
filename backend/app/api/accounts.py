"""External sign-in (Google, GitHub, Microsoft) and credentials for plugins.

Security decisions:
- PKCE S256 + a single-use, 10-minute `state` (only its SHA-256 is stored; the verifier is AES-GCM sealed).
- A provider account signs in only the Waypoint user it is linked to. A matching email never merges
  accounts on its own (that would let anyone who controls a provider email take over an account);
  linking happens only from a signed-in session.
- Provider tokens are sealed with AES-256-GCM, bound to "provider:subject", and never returned by the API.
- Personal access tokens are shown once, stored as SHA-256, revocable, and cannot approve or pay.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import current_user, get_ctx, human_user
from app.auth import oauth, tokens
from app.core.errors import DomainError, NotFound
from app.core.ids import new_id
from app.core.security import create_access_token, decode_access_token
from app.models import ApiToken, ConnectedAccount, OAuthState, User
from app.services.runtime import Ctx

router = APIRouter(prefix="/api")
STATE_TTL = timedelta(minutes=10)


def _creds(ctx: Ctx, provider: str) -> tuple[str, str] | None:
    s = ctx.settings
    cid, sec = getattr(s, f"oauth_{provider}_client_id", None), getattr(s, f"oauth_{provider}_client_secret", None)
    return (cid, sec) if cid and sec else None


def _redirect(ctx: Ctx, provider: str) -> str:
    return f"{ctx.settings.public_app_url.rstrip('/')}/auth/callback/{provider}"


@router.get("/auth/providers")
def providers(ctx: Ctx = Depends(get_ctx)) -> dict:
    return {"providers": [{"key": p.key, "label": p.label} for p in oauth.PROVIDERS.values() if _creds(ctx, p.key)]}


class StartIn(BaseModel):
    link: bool = False  # attach to the signed-in account instead of signing in


@router.post("/auth/oauth/{provider}/start")
def start(provider: Literal["google", "github", "microsoft"], body: StartIn, ctx: Ctx = Depends(get_ctx),
          authorization: str | None = Header(default=None)) -> dict:
    creds = _creds(ctx, provider)
    if not creds:
        raise NotFound("oauth.disabled", f"Sign-in with {provider} is not configured on this server")
    link_uid = None
    if body.link:
        if not authorization or not authorization.lower().startswith("bearer ") or authorization[7:].startswith("wpt_"):
            raise DomainError("oauth.link_needs_session", "Sign in first to link an account", status_code=401)
        link_uid = decode_access_token(authorization[7:].strip(), ctx.settings)
    state = secrets.token_urlsafe(32)
    verifier, challenge = oauth.pkce_pair()
    sh = hashlib.sha256(state.encode()).hexdigest()
    ctx.db.add(OAuthState(state_hash=sh, provider=provider, verifier_enc=ctx.rt.vault.seal(verifier, f"pkce:{sh}"),
                          link_user_id=link_uid, created_at=datetime.now(timezone.utc)))
    ctx.commit()
    return {"authorize_url": oauth.authorize_url(oauth.PROVIDERS[provider], creds[0], _redirect(ctx, provider), state, challenge)}


class CallbackIn(BaseModel):
    code: str = Field(min_length=4, max_length=2000)
    state: str = Field(min_length=16, max_length=200)


@router.post("/auth/oauth/{provider}/callback")
def callback(provider: Literal["google", "github", "microsoft"], body: CallbackIn, ctx: Ctx = Depends(get_ctx)) -> dict:
    creds = _creds(ctx, provider)
    sh = hashlib.sha256(body.state.encode()).hexdigest()
    st = ctx.db.get(OAuthState, sh)
    if not creds or not st or st.provider != provider:
        raise DomainError("oauth.bad_state", "This sign-in link is invalid or was already used; start again", status_code=400)
    ctx.db.delete(st)  # single use, even if what follows fails
    ctx.commit()
    created = st.created_at if st.created_at.tzinfo else st.created_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - created > STATE_TTL:
        raise DomainError("oauth.expired", "This sign-in took too long; start again", status_code=400)
    verifier = ctx.rt.vault.open(st.verifier_enc, f"pkce:{sh}")
    try:
        ident = oauth.exchange(ctx.rt.oauth_http, oauth.PROVIDERS[provider], creds[0], creds[1], _redirect(ctx, provider), body.code, verifier)
    except Exception as e:
        raise DomainError("oauth.exchange_failed", f"{provider.title()} did not accept the sign-in", status_code=400) from e

    acct = ctx.db.scalar(select(ConnectedAccount).where(ConnectedAccount.provider == provider, ConnectedAccount.subject == ident.subject))
    now = datetime.now(timezone.utc)
    if acct and st.link_user_id and acct.user_id != st.link_user_id:
        raise DomainError("oauth.already_linked", f"That {provider.title()} account is linked to another Waypoint account", status_code=409)
    if acct:
        user = ctx.db.get(User, acct.user_id)
    elif st.link_user_id:
        user = ctx.db.get(User, st.link_user_id)
    else:
        user = User(id=new_id("usr"), name=(ident.name or (ident.email or "Traveller").split("@")[0])[:80],
                    email=None, is_guest=False, created_at=now)  # email kept on the connection, never auto-merged
        ctx.db.add(user)
        ctx.db.flush()
    aad = f"{provider}:{ident.subject}"
    if not acct:
        acct = ConnectedAccount(id=new_id("acc"), user_id=user.id, provider=provider, subject=ident.subject, created_at=now)
        ctx.db.add(acct)
    acct.email = ident.email if ident.email_verified else None
    acct.display_name = ident.name
    acct.access_token_enc = ctx.rt.vault.seal(ident.access_token, aad)
    acct.refresh_token_enc = ctx.rt.vault.seal(ident.refresh_token, aad) if ident.refresh_token else None
    acct.scopes, acct.last_login_at = ident.scopes, now
    if user.is_guest:
        user.is_guest = False
    ctx.commit()
    return {"token": create_access_token(user.id, ctx.settings), "linked": bool(st.link_user_id),
            "user": {"id": user.id, "name": user.name, "is_guest": user.is_guest}}


@router.get("/connections")
def connections(user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    rows = ctx.db.scalars(select(ConnectedAccount).where(ConnectedAccount.user_id == user.id)).all()
    toks = ctx.db.scalars(select(ApiToken).where(ApiToken.user_id == user.id, ApiToken.revoked_at.is_(None))).all()
    return {"accounts": [{"id": a.id, "provider": a.provider, "email": a.email, "name": a.display_name, "scopes": a.scopes,
                          "connected": a.created_at.isoformat(), "last_login": a.last_login_at.isoformat() if a.last_login_at else None}
                         for a in rows],
            "tokens": [{"id": t.id, "name": t.name, "prefix": t.prefix, "created": t.created_at.isoformat(),
                        "expires": t.expires_at.isoformat() if t.expires_at else None,
                        "last_used": t.last_used_at.isoformat() if t.last_used_at else None} for t in toks]}


@router.delete("/connections/{acc_id}")
def disconnect(acc_id: str, user: User = Depends(human_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    a = ctx.db.get(ConnectedAccount, acc_id)
    if not a or a.user_id != user.id:
        raise NotFound("connection.not_found", "No such connection")
    ctx.db.delete(a)  # deletes the sealed tokens with it
    ctx.commit()
    return {"ok": True}


class TokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    days: int = Field(default=90, ge=1, le=365)


@router.post("/tokens", status_code=201)
def create_token(body: TokenIn, user: User = Depends(human_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    t, raw = tokens.create(ctx, user.id, body.name.strip(), min(body.days, ctx.settings.api_token_max_days))
    ctx.commit()
    return {"id": t.id, "name": t.name, "token": raw, "expires": t.expires_at.isoformat(),
            "note": "Copy it now — Waypoint stores only a hash and can't show it again. It can plan and read, never approve or pay."}


@router.delete("/tokens/{tok_id}")
def revoke_token(tok_id: str, user: User = Depends(human_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    t = ctx.db.get(ApiToken, tok_id)
    if not t or t.user_id != user.id:
        raise NotFound("token.not_found", "No such token")
    t.revoked_at = datetime.now(timezone.utc)
    ctx.commit()
    return {"ok": True}
