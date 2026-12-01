"""Waypoint as a Model Context Protocol server (streamable HTTP, stateless, JSON responses) at /mcp.

An assistant connected here acts *as the signed-in traveller*, through the same services and ownership
checks as the web app. It can plan, compare, explain and check notices. It cannot spend money:
there is deliberately no tool to approve, sign or execute a booking or a paid change — those need
the traveller's signature in the Waypoint app (enforced by tests that list the tools).

Auth: `Authorization: Bearer <Waypoint API token>` (the token /api/auth/* issues). Every tool call
re-validates it. This is bearer auth on a protected resource, not an OAuth 2.1 authorization server.
"""
from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from sqlalchemy import select

from app.auth import tokens
from app.core.errors import DomainError, Unauthorized
from app.core.security import decode_access_token
from app.experiments import core as experiments
from app.models import Disruption, Trip, User
from app.notices import service as notice_service
from app.services import copilot, insights, views
from app.services import trips as trips_svc
from app.services.runtime import Ctx, Runtime

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)


def build_mcp(rt: Runtime) -> FastMCP:
    s = rt.settings
    mcp = FastMCP(
        "waypoint",
        instructions=("Waypoint plans trips, verifies supplier prices and adapts bookings. You act as the signed-in "
                      "traveller. You may plan and explain; you can never book or pay — tell the traveller to approve "
                      "in the Waypoint app. Never state a price that a tool did not return."),
        streamable_http_path="/", stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                                     allowed_hosts=s.mcp_allowed_hosts, allowed_origins=s.mcp_allowed_origins),
    )

    def session(c: Context) -> tuple[Ctx, User]:
        req = c.request_context.request
        auth = req.headers.get("authorization", "") if req is not None else ""
        if not auth.lower().startswith("bearer "):
            raise Unauthorized("auth.required", "Send Authorization: Bearer <Waypoint token>")
        db = rt.db.SessionLocal()
        ctx = Ctx(rt=rt, db=db)
        try:
            uid = _uid(ctx, auth[7:].strip())
        except Exception:
            db.close()
            raise
        user = db.get(User, uid)
        if not user:
            db.close()
            raise Unauthorized("auth.unknown_user", "Unknown user")
        ctx.user_id, ctx.via_token = user.id, auth[7:].strip().startswith("wpt_")
        return ctx, user

    def owned(ctx: Ctx, user: User, trip_id: str) -> Trip:
        t = ctx.db.get(Trip, trip_id)
        if not t or t.owner_id != user.id:
            raise DomainError("trip.not_found", "Trip not found", status_code=404)
        return t

    def run(c: Context, fn) -> Any:
        ctx, user = session(c)
        try:
            out = fn(ctx, user)
            ctx.commit()
            return out
        except DomainError as e:
            ctx.db.rollback()
            return {"error": {"code": e.code, "message": e.message}}
        finally:
            ctx.db.close()

    def summary(ctx: Ctx, t: Trip) -> dict[str, Any]:
        v = views.trip_view(ctx, t)
        plans = (v.get("search") or {}).get("plans") or []
        return {"id": v["id"], "title": v["title"], "stage": v["stage"], "workflow": v["workflow"], "intent": v["intent"],
                "missing": v["missing"], "selected_plan_id": v["selected_plan_id"],
                "plans": [{"id": p["id"], "name": p["name"], "headline": p["headline"], "total": p["costs"]["total"],
                           "within_budget": p["within_budget"], "highlights": p["highlights"]} for p in plans],
                "checkout": None if not v["checkout"] else {k: v["checkout"].get(k) for k in ("total", "previous_total", "changes", "valid_until")},
                "orders": [{"title": o["title"], "status": o["status"], "confirmation_code": o["confirmation_code"]} for o in v["orders"]],
                "open_disruptions": [{"id": d["id"], "summary": d["summary"]} for d in v["disruptions"] if d["status"] == "open"],
                "approve_in_app": f"{s.public_app_url.rstrip('/')}/trips/{t.id}"}

    @mcp.tool(annotations=READ)
    def list_trips(c: Context) -> list[dict[str, Any]]:
        """List the traveller's trips, newest first."""
        return run(c, lambda ctx, u: [{"id": t.id, "title": t.title, "stage": t.stage}
                                      for t in ctx.db.scalars(select(Trip).where(Trip.owner_id == u.id).order_by(Trip.updated_at.desc()))])

    @mcp.tool(annotations=READ)
    def get_trip(trip_id: str, c: Context) -> dict[str, Any]:
        """A trip's stage, intent, plans with verified totals, bookings and open disruptions."""
        return run(c, lambda ctx, u: summary(ctx, owned(ctx, u, trip_id)))

    @mcp.tool(annotations=WRITE)
    def plan_trip(message: str, c: Context, trip_id: str | None = None) -> dict[str, Any]:
        """Describe a trip in plain words (or refine one). Creates a trip if trip_id is omitted.
        Returns the copilot's reply and the trip summary. Does not book anything."""
        def go(ctx: Ctx, u: User) -> dict[str, Any]:
            if trip_id:
                t = owned(ctx, u, trip_id)
            else:
                t = trips_svc.create_trip(ctx, u.id)
                copilot.greet(ctx, t, u.name)
                ctx.db.flush()
            first = not t.search and not trip_id
            msgs = copilot.handle(ctx, t, message[:1000], None)
            if first:
                experiments.track(ctx.db, u.id, "trip_started", ctx.clock.now())
            reply = [p for m in msgs if m.role == "assistant" for p in m.parts]
            return {"reply": [p.get("text") for p in reply if p.get("type") == "text"],
                    "choices": [{"slot": p["slot"], "options": [o["label"] for o in p["options"]]} for p in reply if p.get("type") == "choices"],
                    "trip": summary(ctx, t)}
        return run(c, go)

    @mcp.tool(annotations=READ)
    def explain_price(trip_id: str, c: Context) -> dict[str, Any]:
        """Why the price is what it is (each factor tagged observed / live / model) and other ways to travel."""
        def go(ctx: Ctx, u: User) -> dict[str, Any]:
            r = insights.build(ctx, owned(ctx, u, trip_id))
            return {"price_story": [{k: x.get(k) for k in ("title", "why", "direction", "evidence", "source")} for x in r["price_story"]],
                    "transport": [{k: o.get(k) for k in ("label", "bookable", "evidence", "cost", "door_to_door_h", "co2_kg")}
                                  for o in r["transport"]["options"]]}
        return run(c, go)

    @mcp.tool(annotations=READ)
    def check_notice(trip_id: str, disruption_id: str, fill: dict[str, Any], c: Context) -> dict[str, Any]:
        """Validate a traveller notice you drafted against Waypoint's locked template. Returns error codes,
        or the rendered email if accepted. Only accepted notices may be shown to the traveller."""
        def go(ctx: Ctx, u: User) -> dict[str, Any]:
            t = owned(ctx, u, trip_id)
            d = ctx.db.get(Disruption, disruption_id)
            if not d or d.trip_id != t.id:
                raise DomainError("disruption.not_found", "No such disruption", status_code=404)
            return notice_service.render_checked(fill, notice_service.facts_for(ctx, t, d))
        return run(c, go)

    return mcp


def _uid(ctx: Ctx, raw: str) -> str:
    """Waypoint session tokens and personal access tokens (wpt_…) both work for MCP clients."""
    return tokens.resolve(ctx, raw) if raw.startswith("wpt_") else decode_access_token(raw, ctx.settings)


class BearerGate:
    """ASGI gate in front of the MCP transport: every request needs a valid Waypoint token, including
    discovery (initialize, tools/list). Answers 401 + WWW-Authenticate like any protected HTTP resource."""

    def __init__(self, app: Any, rt: Runtime) -> None:
        self.app, self.rt = app, rt

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            headers = dict(scope.get("headers") or [])
            auth = headers.get(b"authorization", b"").decode()
            ok = False
            if auth.lower().startswith("bearer "):
                try:
                    with self.rt.db.SessionLocal() as db:
                        ok = db.get(User, _uid(Ctx(rt=self.rt, db=db), auth[7:].strip())) is not None
                except Exception:
                    ok = False
            if not ok:
                body = b'{"error":{"code":"auth.required","message":"Send Authorization: Bearer <Waypoint token>"}}'
                await send({"type": "http.response.start", "status": 401, "headers": [
                    (b"content-type", b"application/json"), (b"www-authenticate", b'Bearer realm="waypoint-mcp"')]})
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)
