"""Personal access tokens for plugins and MCP clients: `wpt_` + 32 random bytes, shown once, stored as SHA-256."""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.errors import Unauthorized
from app.core.ids import new_id
from app.models import ApiToken


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _aware(d: datetime | None) -> datetime | None:
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


def create(ctx, user_id: str, name: str, days: int) -> tuple[ApiToken, str]:
    raw = "wpt_" + secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)  # security time is wall-clock, never the simulation clock
    t = ApiToken(id=new_id("tok"), user_id=user_id, name=name, prefix=raw[:10], token_hash=_hash(raw), created_at=now,
                 expires_at=now + timedelta(days=days))
    ctx.db.add(t)
    return t, raw


def resolve(ctx, raw: str) -> str:
    t = ctx.db.scalar(select(ApiToken).where(ApiToken.token_hash == _hash(raw)))
    now = datetime.now(timezone.utc)
    if not t or t.revoked_at or (t.expires_at and _aware(t.expires_at) < now):
        raise Unauthorized("auth.bad_token", "That access token is invalid, expired or revoked")
    if not t.last_used_at or now - _aware(t.last_used_at) > timedelta(minutes=5):
        t.last_used_at = now
        ctx.db.commit()
    return t.user_id
