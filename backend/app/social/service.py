"""Travel rooms: opt-in profiles, companion matching, invite-only group chat.

Privacy model: profiles are invisible until `discoverable` is on; matches expose a display name,
home city, interests, style and bio — never user ids, emails, trip ids or exact dates. Matches are
addressed by an HMAC handle that only this server can resolve. Blocking is mutual and immediate.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import date, timedelta
from typing import Any

from sqlalchemy import or_, select

from app.core.errors import DomainError, NotFound
from app.core.ids import new_id
from app.models import Block, Profile, Room, RoomInvite, RoomMember, RoomMessage, Trip, User
from app.services.runtime import Ctx
from app.suppliers.simulator.catalog import DESTINATIONS

INTERESTS = ("food", "heritage", "beaches", "nightlife", "trekking", "wildlife", "photography", "shopping",
             "wellness", "music", "art", "slow travel")
STYLES = ("budget", "comfort", "luxury")
CONTACT = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|(?:\+?\d[\s-]?){10,}")


def handle(ctx: Ctx, user_id: str) -> str:
    return hmac.new(ctx.settings.secret_key.encode(), f"match:{user_id}".encode(), hashlib.sha256).hexdigest()[:20]


def public_profile(p: Profile) -> dict[str, Any]:
    return {"display_name": p.display_name, "home_city": p.home_city, "interests": p.interests, "style": p.style, "bio": p.bio}


def _blocked(ctx: Ctx, a: str, b: str) -> bool:
    return bool(ctx.db.scalar(select(Block.user_id).where(or_((Block.user_id == a) & (Block.blocked_id == b),
                                                             (Block.user_id == b) & (Block.blocked_id == a))).limit(1)))


def _window(t: Trip) -> tuple[str, date, date] | None:
    i = t.intent or {}
    if not i.get("destination") or not i.get("start_date"):
        return None
    s = date.fromisoformat(i["start_date"])
    return i["destination"], s, s + timedelta(days=int(i.get("nights") or 3))


def matches(ctx: Ctx, me: User, trip: Trip) -> list[dict[str, Any]]:
    """Discoverable travellers going to the same place with overlapping dates, best first."""
    w = _window(trip)
    if not w:
        raise DomainError("rooms.needs_dates", "Pick a destination and dates first")
    dest, s, e = w
    mine = ctx.db.get(Profile, me.id)
    my_int = set(mine.interests if mine else [])
    out = []
    rows = ctx.db.execute(select(Trip, Profile).join(Profile, Profile.user_id == Trip.owner_id)
                          .where(Profile.discoverable.is_(True), Trip.owner_id != me.id)).all()
    seen: set[str] = set()
    for t, p in rows:
        ow = _window(t)
        if not ow or ow[0] != dest or p.user_id in seen or _blocked(ctx, me.id, p.user_id):
            continue
        overlap = (min(e, ow[2]) - max(s, ow[1])).days
        if overlap < 1:
            continue
        seen.add(p.user_id)
        shared = sorted(my_int & set(p.interests))
        union = my_int | set(p.interests)
        jac = len(shared) / len(union) if union else 0.0
        same_style = mine is not None and mine.style == p.style
        score = 0.5 * min(1.0, overlap / max(1, (e - s).days)) + 0.3 * jac + 0.2 * same_style
        reasons = [f"{overlap} day{'s' if overlap > 1 else ''} together in {DESTINATIONS[dest].city}"]
        if shared:
            reasons.append("both into " + ", ".join(shared))
        if same_style:
            reasons.append(f"same {p.style} travel style")
        out.append({"handle": handle(ctx, p.user_id), "profile": public_profile(p), "score": round(score, 3), "reasons": reasons})
    return sorted(out, key=lambda m: -m["score"])[:20]


def _member(ctx: Ctx, room_id: str, user_id: str) -> Room:
    r = ctx.db.get(Room, room_id)
    if not r or not ctx.db.get(RoomMember, (room_id, user_id)):
        raise NotFound("room.not_found", "Room not found")  # same answer for missing and not-a-member
    return r


def create_room(ctx: Ctx, me: User, title: str, destination: str | None) -> Room:
    r = Room(id=new_id("room"), title=title.strip()[:80] or "Trip room", destination=destination,
             invite_code=secrets.token_urlsafe(9)[:12], created_by=me.id, created_at=ctx.clock.now())
    ctx.db.add(r)
    ctx.db.add(RoomMember(room_id=r.id, user_id=me.id, role="owner", joined_at=ctx.clock.now()))
    return r


def join(ctx: Ctx, me: User, room: Room) -> None:
    if not ctx.db.get(RoomMember, (room.id, me.id)):
        ctx.db.add(RoomMember(room_id=room.id, user_id=me.id, joined_at=ctx.clock.now()))
        _system(ctx, room, me, "joined the room")


def invite(ctx: Ctx, me: User, room_id: str, target_handle: str) -> None:
    room = _member(ctx, room_id, me.id)
    target = next((p.user_id for p in ctx.db.scalars(select(Profile).where(Profile.discoverable.is_(True)))
                   if hmac.compare_digest(handle(ctx, p.user_id), target_handle)), None)
    if not target or target == me.id or _blocked(ctx, me.id, target):
        raise NotFound("rooms.no_such_traveller", "That traveller is not available")
    if not ctx.db.get(RoomInvite, (room.id, target)) and not ctx.db.get(RoomMember, (room.id, target)):
        ctx.db.add(RoomInvite(room_id=room.id, user_id=target, invited_by=me.id, created_at=ctx.clock.now()))


def name_of(ctx: Ctx, user_id: str) -> str:
    p = ctx.db.get(Profile, user_id)
    if p:
        return p.display_name
    u = ctx.db.get(User, user_id)
    return (u.name.split()[0] if u and u.name else "Traveller")[:40]


def _system(ctx: Ctx, room: Room, who: User, what: str) -> None:
    ctx.emit(f"room:{room.id}", {"type": "member", "text": f"{name_of(ctx, who.id)} {what}"})


def post(ctx: Ctx, me: User, room_id: str, text: str) -> RoomMessage:
    room = _member(ctx, room_id, me.id)
    text = " ".join(text.split())
    if not text:
        raise DomainError("rooms.empty", "Write something first")
    if CONTACT.search(text):  # keep first contact inside Waypoint until people choose otherwise
        raise DomainError("rooms.contact_details", "Phone numbers and emails can't be shared in rooms yet — "
                          "keep chatting here until you're ready to meet", status_code=422)
    m = RoomMessage(id=new_id("msg"), room_id=room.id, user_id=me.id, text=text[:1000], created_at=ctx.clock.now())
    ctx.db.add(m)
    ctx.emit(f"room:{room.id}", {"type": "message", "message": message_view(ctx, m, me.id)})
    return m


def message_view(ctx: Ctx, m: RoomMessage, viewer: str) -> dict[str, Any]:
    return {"id": m.id, "author": name_of(ctx, m.user_id), "author_handle": handle(ctx, m.user_id), "mine": m.user_id == viewer, "text": m.text,
            "created_at": m.created_at.isoformat()}


def room_view(ctx: Ctx, room: Room, viewer: str) -> dict[str, Any]:
    members = ctx.db.scalars(select(RoomMember).where(RoomMember.room_id == room.id)).all()
    blocked = {b for b in ctx.db.scalars(select(Block.blocked_id).where(Block.user_id == viewer))}
    msgs = ctx.db.scalars(select(RoomMessage).where(RoomMessage.room_id == room.id).order_by(RoomMessage.created_at)).all()
    return {"id": room.id, "title": room.title, "destination": room.destination,
            "invite_code": room.invite_code if any(m.user_id == viewer and m.role == "owner" for m in members) else None,
            "members": [{"name": name_of(ctx, m.user_id), "handle": handle(ctx, m.user_id), "role": m.role, "me": m.user_id == viewer}
                        for m in members],
            "messages": [message_view(ctx, m, viewer) for m in msgs[-200:] if m.user_id not in blocked]}
