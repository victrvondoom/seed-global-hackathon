"""Profiles, companion matching and travel rooms."""
from __future__ import annotations

import asyncio
import json
import time as _time
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.api.deps import current_user, get_ctx, owned_trip
from app.core.errors import DomainError, NotFound
from app.models import Block, Profile, Room, RoomInvite, RoomMember, Trip, User
from app.services.runtime import Ctx
from app.social import service as social

router = APIRouter(prefix="/api")


class ProfileIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=40)
    home_city: str | None = Field(default=None, max_length=40)
    interests: list[str] = Field(default_factory=list, max_length=8)
    style: Literal["budget", "comfort", "luxury"] = "comfort"
    bio: str | None = Field(default=None, max_length=280)
    discoverable: bool = False

    @field_validator("interests")
    @classmethod
    def known(cls, v: list[str]) -> list[str]:
        bad = [x for x in v if x not in social.INTERESTS]
        if bad:
            raise ValueError(f"Unknown interests: {bad}; choose from {list(social.INTERESTS)}")
        return sorted(set(v))

    @field_validator("bio")
    @classmethod
    def no_contacts(cls, v: str | None) -> str | None:
        if v and social.CONTACT.search(v):
            raise ValueError("Keep phone numbers and emails out of your bio")
        return v


@router.get("/profile")
def get_profile(user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    p = ctx.db.get(Profile, user.id)
    return {"profile": {**social.public_profile(p), "discoverable": p.discoverable} if p else None,
            "interests": list(social.INTERESTS), "styles": list(social.STYLES)}


@router.put("/profile")
def put_profile(body: ProfileIn, user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    p = ctx.db.get(Profile, user.id) or Profile(user_id=user.id)
    for k, v in body.model_dump().items():
        setattr(p, k, v.strip() if isinstance(v, str) else v)
    ctx.db.add(p)
    ctx.commit()
    return {"profile": {**social.public_profile(p), "discoverable": p.discoverable}}


@router.get("/trips/{trip_id}/matches")
def trip_matches(trip: Trip = Depends(owned_trip), user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    p = ctx.db.get(Profile, user.id)
    return {"you_are_discoverable": bool(p and p.discoverable), "matches": social.matches(ctx, user, trip)}


class RoomIn(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    trip_id: str | None = None


@router.get("/rooms")
def my_rooms(user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    rooms = ctx.db.scalars(select(Room).join(RoomMember, RoomMember.room_id == Room.id).where(RoomMember.user_id == user.id)
                           .order_by(Room.created_at.desc())).all()
    invites = ctx.db.execute(select(RoomInvite, Room).join(Room, Room.id == RoomInvite.room_id).where(RoomInvite.user_id == user.id)).all()
    return {"rooms": [{"id": r.id, "title": r.title, "destination": r.destination} for r in rooms],
            "invites": [{"room_id": r.id, "title": r.title, "from": social.name_of(ctx, i.invited_by)} for i, r in invites]}


@router.post("/rooms", status_code=201)
def create_room(body: RoomIn, user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    dest = None
    if body.trip_id:
        t = ctx.db.get(Trip, body.trip_id)
        if not t or t.owner_id != user.id:
            raise NotFound("trip.not_found", "Trip not found")
        dest = (t.intent or {}).get("destination")
    r = social.create_room(ctx, user, body.title, dest)
    ctx.commit()
    return social.room_view(ctx, r, user.id)


class JoinIn(BaseModel):
    code: str = Field(min_length=6, max_length=16)


@router.post("/rooms/join")
def join_room(body: JoinIn, user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    r = ctx.db.scalar(select(Room).where(Room.invite_code == body.code.strip()))
    if not r:
        raise NotFound("room.bad_code", "That invite code doesn't match a room")
    social.join(ctx, user, r)
    ctx.commit()
    return social.room_view(ctx, r, user.id)


@router.post("/rooms/{room_id}/accept")
def accept(room_id: str, user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    inv = ctx.db.get(RoomInvite, (room_id, user.id))
    if not inv:
        raise NotFound("room.no_invite", "No invitation to that room")
    ctx.db.delete(inv)
    r = ctx.db.get(Room, room_id)
    social.join(ctx, user, r)
    ctx.commit()
    return social.room_view(ctx, r, user.id)


@router.post("/rooms/{room_id}/decline")
def decline(room_id: str, user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    inv = ctx.db.get(RoomInvite, (room_id, user.id))
    if inv:
        ctx.db.delete(inv)
        ctx.commit()
    return {"ok": True}


@router.get("/rooms/{room_id}")
def get_room(room_id: str, user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    return social.room_view(ctx, social._member(ctx, room_id, user.id), user.id)


class MsgIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


@router.post("/rooms/{room_id}/messages", status_code=201)
def post_message(room_id: str, body: MsgIn, user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    if not ctx.rt.chat_limiter.allow(f"room:{user.id}", _time.monotonic()):
        raise DomainError("rate_limited", "Slow down a little", status_code=429)
    m = social.post(ctx, user, room_id, body.text)
    ctx.commit()
    return social.message_view(ctx, m, user.id)


class HandleIn(BaseModel):
    handle: str = Field(min_length=8, max_length=40)


@router.post("/rooms/{room_id}/invite")
def invite(room_id: str, body: HandleIn, user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    social.invite(ctx, user, room_id, body.handle)
    ctx.commit()
    return {"ok": True}


@router.post("/rooms/{room_id}/leave")
def leave(room_id: str, user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    r = social._member(ctx, room_id, user.id)
    social._system(ctx, r, user, "left the room")
    ctx.db.delete(ctx.db.get(RoomMember, (room_id, user.id)))
    ctx.commit()
    return {"ok": True}


@router.post("/blocks")
def block(body: HandleIn, user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    target = next((p.user_id for p in ctx.db.scalars(select(Profile)) if social.handle(ctx, p.user_id) == body.handle), None)
    if not target or target == user.id:
        raise NotFound("rooms.no_such_traveller", "That traveller is not available")
    if not ctx.db.get(Block, (user.id, target)):
        ctx.db.add(Block(user_id=user.id, blocked_id=target))
        ctx.commit()
    return {"ok": True}


@router.get("/rooms/{room_id}/events")
async def room_events(room_id: str, request: Request, user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> StreamingResponse:
    social._member(ctx, room_id, user.id)
    bus, chan = ctx.rt.bus, f"room:{room_id}"
    mine = social.handle(ctx, user.id)
    blocked = {social.handle(ctx, b) for b in ctx.db.scalars(select(Block.blocked_id).where(Block.user_id == user.id))}
    ctx.db.close()
    q = bus.subscribe(chan)

    async def gen():
        try:
            yield "event: hello\ndata: {}\n\n"
            while not await request.is_disconnected():
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                    if ev.get("type") == "message":  # "mine" and blocking are per viewer
                        if ev["message"]["author_handle"] in blocked:
                            continue
                        ev = {**ev, "message": {**ev["message"], "mine": ev["message"]["author_handle"] == mine}}
                    yield f"event: {ev.get('type', 'room')}\ndata: {json.dumps(ev)}\n\n"
                except TimeoutError:
                    yield ": ping\n\n"
        finally:
            bus.unsubscribe(chan, q)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
