from __future__ import annotations

import asyncio
import json
import re
import time as _time
from datetime import timedelta

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select as sa_select  # routes.py defines its own select() endpoint

from app.api.deps import current_user, get_ctx, human_user, owned_trip
from app.core.errors import DomainError, InvalidInput, NotFound, Unauthorized
from app.core.ids import new_id
from app.core.security import create_access_token, hash_password, verify_password
from app.domain import forge
from app.domain.money import Money
from app.experiments import core as experiments
from app.experiments import scenarios
from app.intl import entry
from app.live import platforms, world
from app.live.sources import DISPLAY_CURRENCIES
from app.models import ChatMessage, Disruption, Trip, User
from app.notices import service as notice_service
from app.services import copilot, ledger, trips, views
from app.services import insights as insights_service
from app.services.runtime import Ctx
from app.suppliers.simulator.catalog import AIRPORTS, DESTINATIONS

router = APIRouter(prefix="/api")
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-z]{2,}$", re.I)


def _auth(user: User, ctx: Ctx) -> dict:
    return {"token": create_access_token(user.id, ctx.settings),
            "user": {"id": user.id, "name": user.name, "email": user.email, "is_guest": user.is_guest}}


class GuestIn(BaseModel):
    name: str = Field(default="Traveller", min_length=1, max_length=60)


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=200)


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


@router.post("/auth/guest")
def guest(body: GuestIn, ctx: Ctx = Depends(get_ctx)) -> dict:
    u = User(id=new_id("usr"), name=body.name.strip(), is_guest=True, created_at=ctx.clock.now())
    ctx.db.add(u)
    ctx.commit()
    return _auth(u, ctx)


@router.post("/auth/register")
def register(body: RegisterIn, ctx: Ctx = Depends(get_ctx)) -> dict:
    email = body.email.strip().lower()
    if not EMAIL.match(email):
        raise InvalidInput("auth.email", "Enter a valid email address")
    if ctx.db.query(User).filter(User.email == email).first():
        raise DomainError("auth.taken", "An account with this email already exists")
    u = User(id=new_id("usr"), name=body.name.strip(), email=email, password_hash=hash_password(body.password),
             is_guest=False, created_at=ctx.clock.now())
    ctx.db.add(u)
    ctx.commit()
    return _auth(u, ctx)


@router.post("/auth/login")
def login(body: LoginIn, ctx: Ctx = Depends(get_ctx)) -> dict:
    u = ctx.db.query(User).filter(User.email == body.email.strip().lower()).first()
    if not u or not verify_password(body.password, u.password_hash):
        raise Unauthorized("auth.failed", "Email or password is incorrect")
    return _auth(u, ctx)


@router.get("/auth/me")
def me(user: User = Depends(current_user)) -> dict:
    return {"id": user.id, "name": user.name, "email": user.email, "is_guest": user.is_guest}


class MeIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


@router.patch("/auth/me")
def update_me(body: MeIn, user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    user.name = " ".join(body.name.split())
    ctx.commit()
    return {"id": user.id, "name": user.name, "email": user.email, "is_guest": user.is_guest}


@router.get("/meta")
def meta(ctx: Ctx = Depends(get_ctx)) -> dict:
    s = ctx.settings
    return {"ai": {"provider": ctx.rt.ai.name, "model": ctx.rt.ai.model}, "routes": ctx.rt.routes.name,
            "supplier": "simulator", "lab_enabled": s.simulator_lab_enabled, "today": ctx.clock.today().isoformat(),
            "destinations": len(DESTINATIONS), "airports": len(AIRPORTS),
            "experiences": sum(len(d.activities) for d in DESTINATIONS.values()),
            "hotels": sum(len(d.hotels) for d in DESTINATIONS.values())}


@router.get("/catalog/destinations")
def destinations(ctx: Ctx = Depends(get_ctx)) -> list[dict]:
    m = ctx.clock.today().month
    return [{"code": d.code, "city": d.city, "region": d.region, "country": d.country, "tagline": d.tagline,
             "tags": list(d.tags), "lat": AIRPORTS[d.code].lat, "lng": AIRPORTS[d.code].lng,
             "international": d.international, "climate_now": {"high_c": d.climate[m - 1][0], "rain_mm": d.climate[m - 1][1]},
             "best_months": [i + 1 for i, (hi, rain) in enumerate(d.climate) if rain < 80 and 12 <= hi <= 33]}
            for d in DESTINATIONS.values()]


@router.get("/catalog/airports")
def airports() -> list[dict]:
    return [{"code": a.code, "city": a.city, "name": a.name, "lat": a.lat, "lng": a.lng, "country": a.country}
            for a in AIRPORTS.values()]


# ---- trips -----------------------------------------------------------------------------
@router.get("/trips")
def list_trips(ctx: Ctx = Depends(get_ctx), user: User = Depends(current_user)) -> list[dict]:
    ts = ctx.db.query(Trip).filter(Trip.owner_id == user.id).order_by(Trip.updated_at.desc()).all()
    out = []
    for t in ts:
        rev = trips.current_revision(ctx, t)
        out.append({**views.trip_summary(t), "total": rev.costs.get("total") if rev else None})
    return out


@router.post("/trips", status_code=201)
def create_trip(ctx: Ctx = Depends(get_ctx), user: User = Depends(current_user)) -> dict:
    t = trips.create_trip(ctx, user.id)
    copilot.greet(ctx, t, user.name)
    ctx.commit()
    return views.trip_view(ctx, t)


@router.get("/trips/{trip_id}")
def get_trip(trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    return views.trip_view(ctx, trip)


@router.get("/trips/{trip_id}/messages")
def get_messages(trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> list[dict]:
    return views.messages_view(ctx, trip)


class MessageIn(BaseModel):
    text: str = Field(default="", max_length=1000)
    action: dict | None = None


@router.post("/trips/{trip_id}/messages")
def post_message(body: MessageIn, trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    if not ctx.rt.chat_limiter.allow(ctx.user_id or "", _time.monotonic()):
        raise DomainError("rate_limited", "Too many messages; wait a moment", status_code=429)
    first = not ctx.db.scalar(sa_select(ChatMessage.id).where(ChatMessage.trip_id == trip.id, ChatMessage.role == "user").limit(1))
    msgs = copilot.handle(ctx, trip, body.text, body.action)
    if first:
        experiments.track(ctx.db, ctx.user_id, "trip_started", ctx.clock.now())
    ctx.commit()
    return {"messages": [{"id": m.id, "role": m.role, "parts": m.parts, "created_at": m.created_at.isoformat()}
                         for m in msgs], "trip": views.trip_view(ctx, trip)}


@router.post("/trips/{trip_id}/search")
def run_search(trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    if views.trip_view(ctx, trip)["missing"]:
        raise DomainError("intent.incomplete", "Tell the copilot what's missing first")
    trips.search(ctx, trip)
    ctx.commit()
    return views.trip_view(ctx, trip)


@router.post("/trips/{trip_id}/plans/{plan_id}/select")
def select(plan_id: str, trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    trips.select_plan(ctx, trip, plan_id)
    ctx.commit()
    return views.trip_view(ctx, trip)


@router.post("/trips/{trip_id}/plans/release")
def release(trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    if trip.workflow not in ("reprice", "await_approval"):
        raise DomainError("workflow.invalid_transition", "Nothing selected to release")
    trips.release_selection(ctx, trip, "Kept comparing")
    trip.workflow, trip.stage = "search", "plan"
    ctx.commit()
    return views.trip_view(ctx, trip)


@router.post("/trips/{trip_id}/checkout/reprice")
def reprice(trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    trips.reprice(ctx, trip)
    ctx.commit()
    return views.trip_view(ctx, trip)


class ApproveIn(BaseModel):
    scope_digest: str = Field(min_length=64, max_length=64)
    amount_minor: int
    currency: str = Field(default="INR", min_length=3, max_length=3)


@router.post("/trips/{trip_id}/checkout/approve")
def approve(body: ApproveIn, _human: User = Depends(human_user), trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    r = trips.approve(ctx, trip, body.scope_digest, body.amount_minor, body.currency)
    ctx.commit()
    return {"receipt_id": r.id, "scope_digest": r.scope_digest, "expires_at": r.expires_at.isoformat()}


class ExecuteIn(BaseModel):
    receipt_id: str = Field(max_length=40)


@router.post("/trips/{trip_id}/checkout/execute")
def execute(body: ExecuteIn, _human: User = Depends(human_user), trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx),
            idempotency_key: str = Header(alias="Idempotency-Key", min_length=8, max_length=100)) -> dict:
    res = trips.execute(ctx, trip, body.receipt_id, idempotency_key)
    experiments.track(ctx.db, ctx.user_id, "booked", ctx.clock.now())
    ctx.commit()
    trips.schedule_reconcile(ctx.rt, trip.id)
    return {**res, "trip": views.trip_view(ctx, trip)}


@router.post("/trips/{trip_id}/checkout/reconcile")
def reconcile(trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    trips.reconcile(ctx, trip)
    ctx.commit()
    return views.trip_view(ctx, trip)


class OptionApproveIn(BaseModel):
    scope_digest: str = Field(min_length=64, max_length=64)
    amount_minor: int


@router.post("/trips/{trip_id}/disruptions/{did}/options/{oid}/approve")
def approve_option(did: str, oid: str, body: OptionApproveIn, _human: User = Depends(human_user), trip: Trip = Depends(owned_trip),
                   ctx: Ctx = Depends(get_ctx)) -> dict:
    r = trips.approve_option(ctx, trip, did, oid, body.scope_digest, body.amount_minor)
    ctx.commit()
    return {"receipt_id": r.id}


class ResolveIn(BaseModel):
    receipt_id: str | None = Field(default=None, max_length=40)


@router.post("/trips/{trip_id}/disruptions/{did}/options/{oid}/apply")
def apply_option(did: str, oid: str, body: ResolveIn, _human: User = Depends(human_user), trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    trips.resolve(ctx, trip, did, oid, body.receipt_id)
    ctx.commit()
    return views.trip_view(ctx, trip)


@router.get("/trips/{trip_id}/ledger")
def get_ledger(trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    evs = ledger.events(ctx, trip.id)
    return {**ledger.verify(ctx, trip.id), "events": [
        {"seq": e.seq, "type": e.type, "actor": e.actor, "summary": e.summary, "ts": e.ts, "payload": e.payload,
         "hash": e.hash, "prev_hash": e.prev_hash} for e in evs]}


def _disruption(ctx: Ctx, trip: Trip, did: str) -> Disruption:
    d = ctx.db.get(Disruption, did)
    if not d or d.trip_id != trip.id:
        raise NotFound("disruption.not_found", "No such disruption on this trip")
    return d


@router.get("/trips/{trip_id}/disruptions/{did}/notice")
def get_notice(did: str, trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    return notice_service.build(ctx, trip, _disruption(ctx, trip, did))


@router.post("/trips/{trip_id}/disruptions/{did}/notice/check")
def check_notice(body: dict, did: str, trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    """For agents: submit a fill, get the template's verdict (and the rendered notice only if accepted)."""
    return notice_service.render_checked(body, notice_service.facts_for(ctx, trip, _disruption(ctx, trip, did)))


@router.get("/fx")
def fx_rates(ctx: Ctx = Depends(get_ctx)) -> dict:
    """Display-only conversion rates. Every booking and approval stays in the supplier's currency (INR)."""
    env = ctx.rt.live.rates(DISPLAY_CURRENCIES)
    return {**env, "currencies": list(DISPLAY_CURRENCIES)}


@router.get("/trips/{trip_id}/entry")
def trip_entry(passport: str | None = None, trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    """Where to check visa/entry rules for this trip and passport. Never states the rules themselves."""
    intent = trips.intent_of(trip)
    dest = AIRPORTS.get(intent.destination or "")
    if not dest:
        raise DomainError("entry.needs_destination", "Pick a destination first")
    plans = (trip.search or {}).get("plans") or []
    plan = next((p for p in plans if p["id"] == trip.selected_plan_id), plans[0] if plans else None)
    vias = [i["meta"].get("via") for i in (plan["itinerary"] if plan else []) if i.get("kind") == "flight"]
    transit = [AIRPORTS[v].country for v in vias if v and v in AIRPORTS]
    return entry.entry_info((passport or "").upper() or None, dest.country, transit)


# ---- world: 195 countries with live situational data -----------------------------------------------------------

def _country(code: str) -> dict:
    c = world.country(code)
    if not c:
        raise NotFound("country.not_found", "No such country (use an ISO 3166 alpha-2 or alpha-3 code)")
    return c


@router.get("/countries")
def list_countries(ctx: Ctx = Depends(get_ctx)) -> dict:
    alerts = world.gdacs(ctx.rt.live)
    counts: dict[str, int] = {}
    for a in alerts.get("data") or []:
        for cc in a["countries"]:
            counts[cc] = counts.get(cc, 0) + 1
    return {"meta": world.meta(), "alerts_status": alerts["status"],
            "countries": [{k: c[k] for k in ("cca2", "cca3", "name", "flag", "region", "subregion", "capital", "latlng", "un_status")}
                          | {"airport": c["airport"]["iata"], "alerts": counts.get(c["cca2"], 0)} for c in world.countries()]}


_CATALOG_ALIASES = {"UAE": "AE"}


def _plannable() -> set[str]:
    byname = {c["name"]: c["cca2"] for c in world.countries()}
    return {_CATALOG_ALIASES.get(AIRPORTS[d].country) or byname.get(AIRPORTS[d].country, "") for d in DESTINATIONS} - {""}


@router.get("/countries/{code}")
def get_country(code: str, origin: str | None = None, passport: str | None = None, ctx: Ctx = Depends(get_ctx)) -> dict:
    c = _country(code)
    live, ap = ctx.rt.live, c["airport"]
    alerts = world.gdacs(live)
    rates = live.rates(tuple(sorted({"USD", *c["currencies"]})))
    per_inr = (rates.get("data") or {}).get("per_inr", {})
    return {**c,
            "summary": world.summary(live, c), "weather": world.weather_now(live, ap["lat"], ap["lng"]),
            "alerts": {"status": alerts["status"], "source": alerts["source"], "items": world.alerts_for(alerts, c["cca2"])},
            "fx": {"status": rates["status"], "source": rates["source"],
                   "per_inr": {cur: per_inr[cur] for cur in c["currencies"] if cur in per_inr},
                   "missing": [cur for cur in c["currencies"] if cur not in per_inr and cur != "INR"]},
            "plannable": c["cca2"] in _plannable(),
            "entry": entry.entry_info((passport or "").upper() or None, {"United Arab Emirates": "UAE"}.get(c["name"], c["name"]), []),
            "flights": [] if not origin or not re.fullmatch(r"[A-Za-z]{3}", origin) else platforms.intercity(
                o_code=origin.upper(), d_code=ap["iata"], o_city=origin.upper(), d_city=ap["city"] or c["name"],
                day=ctx.clock.today() + timedelta(days=30), adults=1, children=0, international=True, overland=False,
                o_ll=(0, 0), d_ll=(ap["lat"], ap["lng"]))["flight"]}


@router.get("/countries/{code}/news")
def country_news(code: str, ctx: Ctx = Depends(get_ctx)) -> dict:
    return world.news_for(ctx.rt.live, _country(code), ctx.clock.today())


@router.get("/world/alerts")
def world_alerts(ctx: Ctx = Depends(get_ctx)) -> dict:
    return world.gdacs(ctx.rt.live)


@router.get("/trips/{trip_id}/insights")
def get_insights(trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    return insights_service.build(ctx, trip)


@router.get("/trips/{trip_id}/forge")
def get_forge(trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    intent = trips.intent_of(trip)
    dest = DESTINATIONS.get(intent.destination or "")
    if not dest or not intent.origin or not intent.nights or not intent.travellers:
        raise DomainError("forge.needs_intent", "Tell the copilot where, from where, how long and who's going first")
    rev = trips.current_revision(ctx, trip)
    plans = (trip.search or {}).get("plans") or []
    costs = rev.costs if rev else (plans[0]["costs"] if plans else None)
    today = ctx.clock.today()
    start = intent.start_date or (today + timedelta(days=30))
    if costs:
        lines = {ln["key"]: ln["amount"]["amount_minor"] for ln in costs["lines"]}
        total = Money.model_validate(costs["total"])
    else:
        from app.domain.planner import quick_estimate
        total = quick_estimate(intent, ctx.supplier, intent.origin, dest.code, start, intent.nights) or Money.of(0)
        lines = {"flights": int(total.amount_minor * 0.4), "hotel": int(total.amount_minor * 0.4)}
    t = max(1, total.amount_minor)
    shares = {"flights": lines.get("flights", 0) / t, "hotel": lines.get("hotel", 0) / t}
    out = forge.forecast(base_total=total, shares=shares, dest=dest, travel_date=start, today=today,
                         days_to_departure=(start - today).days)
    return {**out, "basis": "selected plan" if rev else ("best plan" if plans else "quick estimate"),
            "booked": trip.workflow == "done", "travel_date": start.isoformat(), "route": trip.title}


# ---- simulator lab ---------------------------------------------------------------------
def _lab(ctx: Ctx) -> None:
    if not ctx.settings.simulator_lab_enabled:
        raise NotFound("lab.disabled", "Simulator lab is disabled")


class MarketIn(BaseModel):
    force_fare_move: bool | None = None
    mode: str | None = Field(default=None, pattern="^(auto|calm)$")


@router.post("/trips/{trip_id}/lab/market")
def lab_market(body: MarketIn, trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    _lab(ctx)
    st = ctx.supplier.set_market(trip.id, force_fare_move=body.force_fare_move, mode=body.mode)
    ledger.append(ctx, trip.id, "simulator.market", "system",
                  "Simulator: next recheck moves the outbound fare" if st.get("force_next") else f"Simulator market: {st['mode']}")
    ctx.commit()
    return st


class DelayIn(BaseModel):
    component: str = Field(default="flight_out", pattern="^flight_(out|ret)$")
    minutes: int = Field(default=120, ge=15, le=720)


@router.post("/trips/{trip_id}/lab/delay")
def lab_delay(body: DelayIn, trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> dict:
    _lab(ctx)
    trips.inject_delay(ctx, trip, body.component, body.minutes)
    ctx.commit()
    return views.trip_view(ctx, trip)


@router.get("/trips/{trip_id}/events")
async def events(request: Request, trip: Trip = Depends(owned_trip), ctx: Ctx = Depends(get_ctx)) -> StreamingResponse:
    bus = ctx.rt.bus
    trip_id = trip.id
    ctx.db.close()
    q = bus.subscribe(trip_id)

    async def gen():
        try:
            yield "event: hello\ndata: {}\n\n"
            while not await request.is_disconnected():
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"event: {ev.get('type', 'trip')}\ndata: {json.dumps(ev)}\n\n"
                except TimeoutError:
                    yield ": ping\n\n"
        finally:
            bus.unsubscribe(trip_id, q)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---- experiments ----------------------------------------------------------------------------------------------

def _experiment(key: str) -> str:
    if key not in experiments.REGISTRY:
        raise NotFound("experiment.not_found", "No such experiment")
    return key


@router.get("/experiments")
def my_experiments(user: User = Depends(current_user)) -> dict:
    """Variants this user would see. Does not log exposure: only rendering the variant does that."""
    return {k: experiments.assign(k, user.id) for k in experiments.REGISTRY}


@router.get("/experiments/scenarios")
def experiment_scenarios() -> dict:
    """Seeded teaching simulations computed with the same statistics as live results (public, no user data)."""
    return scenarios.all_scenarios()


@router.post("/experiments/{key}/exposure")
def expose(key: str, user: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    v = experiments.expose(ctx.db, _experiment(key), user.id, ctx.clock.now())
    ctx.commit()
    return {"experiment": key, "variant": v}


@router.get("/experiments/{key}/results")
def experiment_results(key: str, _: User = Depends(current_user), ctx: Ctx = Depends(get_ctx)) -> dict:
    if not ctx.settings.experiment_results_public:
        raise NotFound("experiment.results_hidden", "Experiment results are not published on this server")
    return experiments.results(ctx.db, _experiment(key))
