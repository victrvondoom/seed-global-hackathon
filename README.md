# Waypoint — Autonomous Travel Operations Platform

> **VoyageHack 4.0 · Team Autominds · Seed Global Hackathon**
> Waypoint is not only an itinerary planner. It plans a trip, verifies its prices, books it through a signed approval, and then adapts the trip when flights, baggage or plans change. The AI can suggest, explain and compare. It can never invent a price, a booking status, a refund, or availability, and it can never spend money without an explicit, signed approval.
>
> **WAYPOINT ONE** is the planned n8n orchestration layer that will connect flight disruption intelligence (WAYPOINT-01) and baggage intelligence (BAGCHAIN) into one execution pipeline. Its current status is stated in [§2a](#2a-waypoint-one--unified-n8n-orchestration-layer) and [§12](#12-status-and-roadmap).


> **New:** IATA boarding passes with scannable Aztec codes, AI-written traveller notices behind a locked template,
> A/B testing with real statistics, travel rooms (opt-in profiles, matching, live chat), an MCP server at `/mcp`
> and a one-image Docker deployment. Contracts, invariants and verification: [docs/SPEC.md](docs/SPEC.md).
> Charts with their equations, drawn from real API output: [§4.2](#42-great-circle-distance-and-ground-legs), [§4.3](#43-booking-curve-pricing), [§4.9](#49-inflation-forge), [§4.10](#410-ab-testing-statistics).

---

## Table of contents

1. [The problem](#1-the-problem)
2. [The core idea](#2-the-core-idea)
   - [2a. WAYPOINT ONE — unified n8n orchestration layer](#2a-waypoint-one--unified-n8n-orchestration-layer)
3. [System architecture](#3-system-architecture)
4. [The mathematics](#4-the-mathematics)
   - [4.1 Money and totals](#41-money-and-totals)
   - [4.2 Great-circle distance and ground legs](#42-great-circle-distance-and-ground-legs)
   - [4.3 Booking-curve pricing](#43-booking-curve-pricing)
   - [4.4 Plan scoring (Value / Comfort / Experience)](#44-plan-scoring-value--comfort--experience)
   - [4.5 Budget rule](#45-budget-rule)
   - [4.6 Approval receipts (HMAC)](#46-approval-receipts-hmac)
   - [4.7 Hash-chained audit ledger](#47-hash-chained-audit-ledger)
   - [4.8 Disruption cascade](#48-disruption-cascade)
   - [4.9 Inflation Forge](#49-inflation-forge)
   - [4.10 A/B testing statistics](#410-ab-testing-statistics)
5. [The booking workflow](#5-the-booking-workflow)
6. [Safety guarantees](#6-safety-guarantees)
7. [How we are building it](#7-how-we-are-building-it)
8. [Repository layout](#8-repository-layout)
9. [API reference](#9-api-reference)
10. [Run it](#10-run-it)
11. [Demo script](#11-demo-script)
12. [Status and roadmap](#12-status-and-roadmap)
13. [Key decisions](#13-key-decisions)

---

## 1. The problem

Planning a trip means juggling flights, hotels, transfers and activities across many sites. Prices move while you decide. Plans break when a flight is delayed. Chat assistants make this worse: they cheerfully quote prices that don't exist and "confirm" bookings that never happened.

## 2. The core idea

**Separate what the model is good at from what must be deterministic.**

| Layer | Responsibility | Can it spend money? |
|---|---|---|
| **Copilot (LLM, optional Gemini)** | Understand intent, ask one follow-up at a time, explain trade-offs | No. Read-only |
| **Fact guard** | Reject any model reply containing an amount or time not present in tool facts | No |
| **Planner and rules engine** | Build plans, itineraries, cost breakdowns, deterministic checks | No |
| **Workflow and approval** | Reprice, require a signed approval bound to exact terms | Only with a valid receipt |
| **Supplier adapter** | Book, ack, cancel, and reschedule with suppliers | Yes, and only through the saga |

The copilot works with **no API key**. A deterministic NLU is the default, and Gemini is an optional upgrade behind the fact guard.

## 2a. WAYPOINT ONE — unified n8n orchestration layer

> **Status: PLANNED.** The workflow is designed, and a screenshot of the n8n canvas exists in [`docs/assets/`](docs/assets/waypoint-one-n8n-workflow.png). The workflow export JSON, webhook contracts and live provider adapters are **not in this repository** yet. Nothing below is a verified live endpoint. See [§12](#12-status-and-roadmap).

WAYPOINT ONE is the central n8n orchestration layer. It is meant to connect Waypoint's travel intelligence capabilities into one coordinated execution pipeline.

| Capability | Scope in the design |
|---|---|
| **Flight Intelligence (WAYPOINT-01)** | Flight status monitoring; delay, cancellation, diversion and gate-change detection; connecting-flight risk; missed-connection detection; downstream itinerary impact; disruption recommendations and recovery coordination |
| **Baggage Intelligence (BAGCHAIN)** | Digital baggage identity and flight mapping; checkpoint tracking; missing-checkpoint detection; transfer and misrouting risk; delayed-baggage incidents; baggage recovery coordination; expense and claims evidence |
| **Central orchestration (WAYPOINT ONE)** | Central trip intake; canonical traveller and trip identity; shared travel context; parallel intelligence execution; cross-domain event correlation; unified incident management; central action queue; traveller approval coordination; consolidated notifications; trip state; execution history and audit trail; partial-failure handling with simulation fallback |

![WAYPOINT ONE n8n workflow canvas](docs/assets/waypoint-one-n8n-workflow.png)

*Figure: the WAYPOINT ONE n8n canvas as designed. It is a design reference, not evidence of a running workflow.*

**What the canvas shows** (from the screenshot): two entry points, *Run Demo* (with *Pick Demo Scenario*) and two webhook triggers, *Trip Intake Webhook* and *Trip Event Webhook*. Both feed a single node, *Validate, resolve trip & flights*, then *Assess baggage*, *Correlate and decide*, and two branches: *Dispatch bag recovery* and *Notify once, save state and respond*.

**Cross-domain examples (design intent, not verified behaviour):**

1. A delayed flight creates a connecting-flight risk and may break the baggage transfer, so the flight and baggage branches must share one trip identity.
2. A passenger reaches the destination while their bag is delayed. The passenger process and the baggage-recovery process run separately but reference the same trip.
3. A cancelled flight affects the hotel arrival and downstream commitments, so the itinerary impact is recomputed from the same trip record.
4. Several incidents on one trip are correlated into one consolidated traveller update, instead of one notification per event.

### Responsibility split

| Layer | Responsibility |
|---|---|
| **React + TypeScript** | Traveller-facing interface and visualisation |
| **FastAPI (this repo)** | Application backend, deterministic business logic, trip state and authoritative operations |
| **n8n (WAYPOINT ONE)** | Workflow orchestration, event processing, external data coordination, notifications |
| **AI agents** | Analysis, classification, explanations and recommendations |
| **Existing backend** | Authoritative pricing, HMAC approval receipts, booking execution and financial operations |

n8n and AI agents never authorise a payment or execute a booking on their own. Any money movement must go through the backend's receipt and saga path in [§4.6](#46-approval-receipts-hmac) and [§5](#5-the-booking-workflow).

### Single integration point (planned)

WAYPOINT ONE is meant to be the one primary integration point for the application. The intended surface is:

- A **primary trip-submission webhook** (*Trip Intake Webhook*).
- A **subsequent event-update webhook** (*Trip Event Webhook*) for flight and baggage events.
- A shared **trip identity** and execution correlation key.
- One **unified JSON response** per trip, plus incident and action records.
- A **simulation or live** status flag on each result.

**Integration status: pending.** The webhook URLs, request fields and response schema are not defined in this repository, so no contract is documented here. They will be added once the workflow is exported and the backend route exists. No webhook path is claimed as operational.

### Credentials, simulation and resilience (intended)

- Reuse compatible credentials already stored in n8n, rather than configuring each workflow separately.
- Keep secrets in n8n credential storage, never in the repository or in URLs.
- Provide simulation adapters when provider credentials are missing. Simulated data must be labelled as simulated and never shown as live.
- Isolate provider failures, so one failing provider does not abort the whole trip pipeline. Use retries, idempotency keys and explicit error branches.

None of this is verified as zero-configuration. Only the simulator in [§ Repository layout](#8-repository-layout) exists today.

## 3. System architecture

```mermaid
flowchart LR
    U[Traveller] -->|chat / clicks| FE[React + Vite + TS]
    FE -->|REST + SSE| API[FastAPI]
    API --> COP[Copilot service]
    COP --> NLU[Deterministic NLU]
    COP -. optional .-> GEM[Gemini adapter]
    GEM --> FG[Fact guard]
    API --> PLAN[Planner + Rules]
    API --> WF[Workflow state machine]
    WF --> REC[HMAC approval receipts]
    WF --> SAGA[Execute saga + Idempotency-Key]
    SAGA --> SUP[Supplier adapter]
    SUP --> SIM[(Simulator: sim_* tables)]
    API --> LED[(Hash-chained ledger)]
    API --> DB[(SQLite default / PostgreSQL)]
    API -->|SSE events| FE
```

**Stack:** FastAPI · SQLAlchemy 2 · Pydantic 2 · PyJWT · SQLite (zero-setup) or PostgreSQL · React + Vite + TypeScript · Server-Sent Events.

## 4. The mathematics

Every number the user sees comes from one of the formulas below, not from a language model.

### 4.1 Money and totals

All amounts are **integer minor units** (paise) plus a currency code. This avoids floating-point drift in totals and approvals.

$$
\text{Total} = \sum_{i \in \text{bookable}} a_i \qquad a_i \in \mathbb{Z},\ \ \text{major} = \frac{a_i}{100}
$$

Only *bookable* components count toward the charge. Planned extras (for example estimated cabs and meals) are **estimates** and are never part of the approved amount.

### 4.2 Great-circle distance and ground legs

Distance between two places uses the haversine formula (Earth radius $R = 6371\ \text{km}$):

$$
d = 2R \arcsin\sqrt{\sin^2\!\frac{\Delta\varphi}{2} + \cos\varphi_1 \cos\varphi_2 \sin^2\!\frac{\Delta\lambda}{2}}
$$

Road distance is the straight-line distance scaled by a road factor, $k = d \times 1.32$.

Travel mode is chosen by distance: walk if $k \le 1.2$ km, auto if $k \le 9$ km, otherwise car. Duration includes a peak-hour multiplier $p$ ($1.25$ in the 08–10 and 17–20 windows for motorised modes, otherwise $1$) and a fixed 4-minute overhead for motorised modes:

$$
t = \max\!\Big(3,\ \Big\lfloor \tfrac{k}{v}\cdot 60\cdot p \Big\rceil + 4\Big)
$$

with $v = 4.5,\ 17,\ 30\ (42\text{ if } k \ge 25),\ 12$ km/h for walk, auto, car and boat. Fare estimates are $30 + 16k$ for auto and $150 + 22k$ for car, in INR, rounded to ₹10. ETAs and fares are **estimates**, never supplier quotes.

The Live tab compares every way to make the trip on the same three measures. Flight prices are bookable supplier quotes; bus, train and cab are planning estimates on real road distance from OpenStreetMap (OSRM):

![Cost, time and CO₂ for Chennai → Kochi: flight vs bus vs train vs cab](docs/images/transport.png)

### 4.3 Booking-curve pricing

Simulated fares follow a lead-time curve $f(\tau)$, where $\tau$ is days to departure. It is piecewise-linear through the points

| $\tau$ (days) | 0 | 3 | 7 | 14 | 21 | 30 | 45 | 60 | 90 | 120 | 180 | 365 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| $f(\tau)$ | 1.55 | 1.40 | 1.25 | 1.12 | 1.05 | 1.00 | 0.97 | 0.96 | 0.97 | 0.99 | 1.02 | 1.04 |

$$
f(\tau) = f_0 + (f_1 - f_0)\,\frac{\tau - \tau_0}{\tau_1 - \tau_0}, \qquad \tau \in [\tau_0, \tau_1]
$$

Prices are lowest about 60 days out and climb steeply in the last two weeks. Offers are generated from a **seeded RNG** (SHA-256 of the search parameters), so the same search always returns the same offers. Fare buckets can move on demand, which forces a re-quote.

![Booking curve: fare index by days to departure, with the traveller's position marked](docs/images/booking-curve.png)

### 4.4 Plan scoring (Value / Comfort / Experience)

For each trip, the planner builds three strategies. **Flights** are picked by minimising

$$
S_{\text{flight}} = w_p \cdot 10\cdot\frac{P}{P_{\min}} \;+\; \delta_{\text{time}} \;+\; 3\cdot \text{stops} \;+\; \frac{\text{duration}_{\min}}{120}
$$

where $P_{\min}$ is the cheapest offer, and $\delta_{\text{time}}$ is the distance in hours from the strategy's preferred departure window (zero inside it).

| Strategy | $w_p$ | Outbound window | Return window |
|---|---|---|---|
| Value | 1.00 | 07:00–21:00 | 10:00–21:30 |
| Comfort | 0.35 | 08:30–11:30 | 16:00–20:30 |
| Experience | 0.60 | 06:30–10:30 | 17:00–21:30 |

**Activities** are ranked by

$$
S_{\text{act}} = 3\,m \;-\; 1.5\,[\text{start} < 07{:}00] \;-\; \frac{P}{c_s} \;+\; 0.8\,[\text{full-day, Experience}]
$$

with $m$ = number of matching interest tags, and $c_s = 1500,\ 4000,\ 6000$ for Value, Comfort and Experience respectively. Days are filled greedily by score, with no overlaps and route time between stops.

**Hotels:** Value takes the cheapest saver rate with rating at least 4.0. Comfort takes the highest-rated mid/premium flexible rate. Experience takes the best-rated mid-tier flexible rate.

**Final plan ranking:**

$$
\text{score} = 2\,n_{\text{match}} + n_{\text{act}} + 2r_{\text{hotel}} - \frac{T}{4000} - 10\,n_{\text{blocking}}
$$

Plans within budget sort first, then by score descending. Any blocking rule check costs 10 points, enough to push the plan to the bottom.

### 4.5 Budget rule

With total $T$ and budget $B$ (converted to INR at an indicative rate if needed):

$$
\text{status} =
\begin{cases}
\text{pass} & T \le B \\
\text{warn} & 0 < T - B \le 0.05\,B \\
\text{block} & T - B > 0.05\,B
\end{cases}
$$

Other deterministic checks: pickup must be at least 20 minutes (domestic) or 45 minutes (international) after landing. The airport arrival buffer is at least 90 minutes (domestic) or 180 minutes (international). Activities may not overlap, quotes must be unexpired, and all components must share one charge currency.

### 4.6 Approval receipts (HMAC)

Consent is bound to exact terms. The scope (quote ids, amounts, terms digests) is hashed and signed:

$$
D = \operatorname{SHA256}\big(\operatorname{canon}(\text{scope})\big)
$$

$$
\sigma = \operatorname{HMAC}_{K}\!\big(\,\text{receipt\_id}\,\|\,\text{user}\,\|\,\text{trip}\,\|\,D\,\|\,\text{amount}\,\|\,\text{currency}\,\|\,\text{expires}\,\big)
$$

Execution recomputes $D$ from the live quotes and verifies $\sigma$ with a constant-time compare. **If any price or term changed, $D' \neq D$, the receipt fails, and the user must approve again.**

### 4.7 Hash-chained audit ledger

Each trip has an append-only event log. Event $n$ commits to the one before it:

$$
h_n = \operatorname{SHA256}\!\big(h_{n-1} \,\|\, \operatorname{canon}(\text{seq}_n,\ \text{type}_n,\ \text{actor}_n,\ \text{summary}_n,\ \text{payload}_n,\ \text{ts}_n)\big), \qquad h_0 = 0^{64}
$$

Verification walks the chain and recomputes every $h_n$. Editing or deleting any event breaks verification from that sequence number onward. The UI shows it as verifiable.

### 4.8 Disruption cascade

When a flight slips by $\Delta$ minutes, the delay propagates through the itinerary's time dependencies:

$$
t'_{\text{land}} = t_{\text{land}} + \Delta, \qquad t_{\text{ready}} = t'_{\text{land}} + b_{\text{exit}}
$$

For the airport pickup scheduled at $t_p$ with driver wait window $w$:

$$
\text{status} =
\begin{cases}
\text{missed} & t_{\text{ready}} > t_p + w \\
\text{tight} & t_p < t_{\text{ready}} \le t_p + w \\
\text{ok} & t_{\text{ready}} \le t_p
\end{cases}
$$

The suggested new pickup is $t_{\text{ready}}$ rounded up to the next 5 minutes. A day-one activity at start time $s$ is flagged **at risk** if the earliest hotel arrival $t_h$ satisfies

$$
t_h > s - (\text{travel} + 15\ \text{min})
$$

The user then chooses between **keeping** the pickup (₹0, with a stated risk) or **moving** it (a fee, for example +₹300). The revised total needs its own separate approval receipt.

### 4.9 Inflation Forge

A *book now or wait* signal, shown as a range and never a quote. With flight share $f_s$, hotel share $h_s$, other share $o_s = 1 - f_s - h_s$, and a destination funding index $\phi \in [0,1]$:

$$
g = f_s\,\pi_f + h_s\,(\pi_h + 0.014\,\phi) + o_s\,\pi_o, \qquad \pi_f = \pi_h = 4.5\%,\ \pi_o = 4\%
$$

The $h$-year forecast median and the 90 % band are

$$
P_{50}(h) = B\,(1+g)^h, \qquad P_{10,90}(h) = P_{50}(h)\cdot e^{\mp z\,\sigma\sqrt{h}}, \qquad z = 1.2816,\ \sigma = 0.06
$$

History is rebased from a price index (2019 = 0.795 … 2025 = 1.000, 2026 = 1.041).

**Seasonality** for travel month $m$ is $s_m = D_m / \bar D - 1$, where $D_m$ is that month's demand index. **Wait signal:** let $\Delta_{14} = \big(f(\tau-14)/f(\tau) - 1\big)\,f_s$, the expected change in total cost from waiting 14 days. The signal is **Book now** if $\tau \le 21$ or $\Delta_{14} > 1\%$, otherwise **Wait and watch**. The short-term safety buffer is

$$
\text{buffer} = B\left(e^{\,z\,(0.03 + 0.04\max(0, s_m))} - 1\right)
$$

For a real Chennai → Kochi plan, the Forge tab draws exactly these equations: rebased history, the $P_{50}$ forecast, the 90 % band and the signal.

![Inflation Forge for a Chennai → Kochi trip: history, forecast median and 90% band](docs/images/forge.png)

### 4.10 A/B testing statistics

Assignment is $\text{bucket} = \text{SHA-256}(\text{experiment} : \text{user}) / 2^{32}$, so a user's variant never changes. Only users who were **shown** a variant count; conversions are recorded by the server. For each arm with $k$ conversions out of $n$ users, the 95 % **Wilson interval** is

$$
\frac{\hat p + \frac{z^2}{2n} \pm z\sqrt{\frac{\hat p(1-\hat p)}{n} + \frac{z^2}{4n^2}}}{1 + \frac{z^2}{n}}, \qquad z = 1.96
$$

Treatment is compared with control by a pooled **two-proportion z-test**, with $\bar p = (k_1 + k_2)/(n_1 + n_2)$:

$$
z = \frac{\hat p_2 - \hat p_1}{\sqrt{\bar p(1-\bar p)\left(\frac{1}{n_1} + \frac{1}{n_2}\right)}}, \qquad p = \operatorname{erfc}\!\left(\frac{|z|}{\sqrt 2}\right)
$$

A verdict is withheld until both arms reach the sample needed to detect the minimum lift $\delta$ at $\alpha = 0.05$ with 80 % power:

$$
n = \frac{\left(z_{\alpha/2}\sqrt{2\bar p(1-\bar p)} + z_{\beta}\sqrt{p_1(1-p_1) + p_2(1-p_2)}\right)^2}{\delta^2}
$$

For a 20 % baseline and $\delta = 5$ points this is **1,094 users per arm**. A **sample-ratio-mismatch** check, $\chi^2 = \sum (O - E)^2 / E$, flags broken assignment when $p < 0.001$, and that overrides any verdict.

The charts below are **seeded simulations run through the same code** (`app/experiments/scenarios.py` → `stats.py`), shown on the Lab page (`/lab`) so a reader can see what each verdict means before trusting a live one:

<table>
<tr><td><img src="docs/images/ab-aa.png" alt="A/A check: no real difference, p = 0.45"></td><td><img src="docs/images/ab-lift.png" alt="Real +5-point lift at the planned sample: significant win, p = 0.003"></td></tr>
<tr><td><img src="docs/images/ab-underpowered.png" alt="Same lift with 150 users per arm: verdict withheld"></td><td><img src="docs/images/ab-srm.png" alt="54/46 split on a 50/50 design: untrustworthy"></td></tr>
<tr><td><img src="docs/images/ab-peeking.png" alt="Peeking 20 times inflates false positives from 5.3% to 25.8%"></td><td><img src="docs/images/ab-power.png" alt="Users per arm needed against the lift to detect"></td></tr>
</table>

**Why the guard exists:** across 2,000 simulated A/A tests, checking once at the planned size declared a false winner **5.3 %** of the time, which is what $\alpha$ promises. Checking after every 100 users and stopping at the first "win" did so **25.8 %** of the time.

Every chart image in this README is a screenshot of the app's own chart components rendered from live API output. Regenerate them with `node frontend/e2e/figures.cjs docs/images` while the API (live data on) and `npx vite` are running.

## 5. The booking workflow

Explicit state machine. Any transition not listed is refused with `workflow.invalid_transition`.

```mermaid
stateDiagram-v2
    [*] --> idle
    idle --> search
    search --> search
    search --> reprice
    reprice --> await_approval
    reprice --> search
    await_approval --> execute: signed receipt
    await_approval --> reprice: terms changed
    execute --> reconcile
    execute --> reprice: price moved
    reconcile --> done
    done --> [*]
```

UI stage rail: **Plan** (idle/search) → **Verify** (reprice, approval, execute) → **Book** (reconcile) → **Adapt** (done and disruptions).

## 6. Safety guarantees

| Guarantee | Mechanism |
|---|---|
| Model cannot invent a price, status, refund or availability | Fact guard: every amount or time in a model reply must exist in tool facts, otherwise the template reply is used |
| No charge above what was approved | Receipt bound to a scope digest, with price or term change meaning a fresh approval |
| No half-booked trips | Saga: book sequentially, compensate (cancel) on failure |
| No double charge on retry or double click | `Idempotency-Key` on execute |
| Tamper-evident history | Hash-chained ledger, verifiable in the UI |
| Estimates never mistaken for quotes | Planned extras are labelled and excluded from the approved charge |
| Tenant isolation | Foreign trips return 404 |
| No secrets in URLs | SSE over fetch-stream with an auth header |
| Demo harness off in production | Simulator lab gated by `WAYPOINT_SIMULATOR_LAB_ENABLED` |

## 7. How we are building it

**Phase A — Investigation.** Read the pitch deck, confirmed the toolchain (Python 3.13 + `uv`, Node 22 + `pnpm`).

**Phase B — Synthesis.** Fixed the architecture and API contract. Decisions are logged in [`.agent/decisions.md`](.agent/decisions.md).

**Phase C — Implementation.**
1. **Backend (done):** core, domain (intent/NLU, planner, rules, workflow, receipts, ledger, cascade, forge, routes), supplier simulator, AI lane, services, API, SSE.
2. **Frontend (in progress):** landing, trips workspace (chat, Compare, Itinerary, Verify, My Trip, Forge), simulator lab.

**Phase D — Verification.** `pytest`, `tsc`, production build, a live API smoke run, a Playwright e2e of the six-step demo, screenshots on mobile and desktop, and an independent review.

**Engineering principles**
- Pure functions for rules, planner, cascade and forge, so each is unit-testable.
- Deterministic and seeded everywhere, so demos are repeatable.
- The simulator is stateful (own `sim_*` tables) so fare moves, async acks and delays behave like a real supplier.
- Domain logic is separated from transport: `domain/` has no web code, `services/` orchestrates, `api/` is thin.

## 8. Repository layout

```
.
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI app
│   │   ├── api/                    # routes, deps
│   │   ├── core/                   # config, db, security, canonical JSON, ids, clock, errors
│   │   ├── domain/                 # pure logic: intent, nlu, planner, rules, workflow,
│   │   │                           #   receipts, ledger, cascade, forge, geo, routes, money
│   │   ├── services/               # copilot, trips, ledger, runtime, views
│   │   ├── ai/                     # Gemini provider, fact guard
│   │   └── suppliers/simulator/    # seeded, stateful supplier simulator + catalog
│   ├── tests/                      # test_domain.py, test_demo_flow.py
│   └── pyproject.toml
├── frontend/                       # React + Vite + TypeScript
│   └── src/                        # api.ts, components.tsx, styles.css
├── .agent/                         # decisions.md, task-plan.md
└── HANDOFF.md                      # current status and next steps
```

## 9. API reference

Base path `/api`. All trip routes are owner-scoped.

| Area | Method and path |
|---|---|
| Auth | `POST /auth/guest` · `POST /auth/register` · `POST /auth/login` · `GET /auth/me` |
| Catalog | `GET /meta` · `GET /catalog/destinations` · `GET /catalog/airports` |
| Trips | `GET /trips` · `POST /trips` · `GET /trips/{id}` |
| Chat | `GET /trips/{id}/messages` · `POST /trips/{id}/messages` |
| Search | `POST /trips/{id}/search` |
| Plans | `POST /trips/{id}/plans/{plan_id}/select` · `POST /trips/{id}/plans/release` |
| Checkout | `POST /trips/{id}/checkout/reprice` · `…/approve` · `…/execute` · `…/reconcile` |
| Disruptions | `POST /trips/{id}/disruptions/{did}/options/{oid}/approve` · `…/apply` |
| Audit and forecast | `GET /trips/{id}/ledger` · `GET /trips/{id}/forge` |
| Simulator lab | `POST /trips/{id}/lab/market` · `POST /trips/{id}/lab/delay` |
| Live events | `GET /trips/{id}/events` (SSE) |

## 10. Run it

**Backend**

```bash
cd backend
uv venv && uv pip install -e ".[dev]"
.venv/bin/pytest                                  # 9 tests
.venv/bin/uvicorn app.main:app --reload           # http://localhost:8000
```

**Frontend**

```bash
cd frontend
pnpm install
pnpm dev                                          # Vite proxies /api to :8000
```

**Configuration** (environment variables)

| Variable | Purpose | Default |
|---|---|---|
| `WAYPOINT_DATABASE_URL` | Use PostgreSQL instead of SQLite | SQLite file |
| `GEMINI_API_KEY` | Enable the Gemini copilot (still fact-guarded) | unset (deterministic NLU) |
| `WAYPOINT_SIMULATOR_LAB_ENABLED` | Expose delay and fare-move injection | demo only |

## 11. Demo script

The six-step acceptance flow from the pitch deck:

1. **Compare** two plans, pick one (estimate shown).
2. **Recheck.** The fare moves by one bucket, so a fresh approval is required.
3. **Approve → execute.** The supplier acknowledges and the voucher appears in *My Trip*.
4. **Inject** a 2-hour flight delay.
5. **Choose:** keep the pickup (₹0, risk shown) or move it (+fee).
6. **Revised total** gets its own separate approval.

## 12. Status and roadmap

### Feature status

Labels: **IMPLEMENTED** (verified in code or an n8n export), **PARTIALLY IMPLEMENTED**, **SIMULATED** (fixtures or mock data), **PLANNED** (design only, not verified).

| Feature | Status | Evidence |
|---|---|---|
| Auth, trips, chat, deterministic NLU | IMPLEMENTED | `backend/app/api/routes.py`, `domain/nlu.py` |
| Trip planning and Value / Comfort / Experience plans | IMPLEMENTED | `domain/planner.py`, `domain/rules.py` |
| Flight and hotel pricing | SIMULATED | `suppliers/simulator/` (seeded, stateful) |
| Booking-curve pricing and Inflation Forge | IMPLEMENTED | `domain/forge.py`, `GET /trips/{id}/forge` |
| HMAC approval receipts and execute saga | IMPLEMENTED | `domain/receipts.py`, `…/checkout/*` routes |
| Flight disruption cascade and keep / move options | IMPLEMENTED | `domain/cascade.py`, `…/disruptions/*` routes; delays injected by the simulator |
| Hash-chained audit ledger | IMPLEMENTED | `domain/ledger.py`, `GET /trips/{id}/ledger` |
| SSE live events | IMPLEMENTED | `GET /trips/{id}/events` |
| Simulator lab (delay and fare injection) | IMPLEMENTED, demo-only | `…/lab/*`, gated by `WAYPOINT_SIMULATOR_LAB_ENABLED` |
| WAYPOINT-01 flight intelligence in n8n | PLANNED | Screenshot only; no workflow export in repo |
| BAGCHAIN baggage intelligence | PLANNED | Screenshot shows "Assess baggage" node only; no logic in repo |
| WAYPOINT ONE master orchestration | PARTIALLY IMPLEMENTED | The canvas topology exists as a design. Its nodes are not verified as running |
| Shared trip identity across n8n and backend | PLANNED | Not in repo |
| Cross-workflow event routing | PLANNED | Not in repo |
| Unified action queue and consolidated notifications | PLANNED | Not in repo |
| Single webhook integration | PLANNED | Webhook nodes on the canvas; URLs and schemas undefined |
| End-to-end live execution through n8n | PLANNED | No live provider credentials or adapters verified |
| Live external flight and baggage data | PLANNED | Not verified |
| Frontend: `main.tsx`, landing, workspace | PARTIALLY IMPLEMENTED | `frontend/src/` has the API client, styles and components only |

### Roadmap

- [x] Backend: auth, copilot, planner, simulator, workflow, receipts, saga, cascade, ledger, Forge, SSE (tested)
- [x] Frontend foundation: API client, design system, core components
- [ ] Export the WAYPOINT ONE workflow JSON and define the webhook contracts
- [ ] Replace the flight and baggage nodes with simulator-backed adapters, then live adapters
- [ ] `main.tsx` with routing and fonts
- [ ] Landing page (hero, composer, globe, recent trips)
- [ ] Workspace (chat, Compare, Itinerary, Verify, My Trip, Forge, mobile nav)
- [ ] `pnpm build`, Playwright e2e of the demo flow, screenshots
- [ ] Dockerfile, docker-compose (Postgres), CI

## 13. Key decisions

| # | Decision | Why |
|---|---|---|
| 1 | FastAPI + SQLAlchemy 2, SQLite default, PostgreSQL via env | Matches the deck, zero-setup demo |
| 2 | Gemini adapter plus deterministic fallback | Works offline, and the model is read-only |
| 3 | Fact guard on model replies | The model cannot invent price, status, refund or availability |
| 4 | Integer minor-unit money | No float drift |
| 5 | HMAC receipts bound to a scope digest | Any change in terms invalidates consent |
| 6 | Hash-chained ledger | Tamper-evident trip record |
| 7 | Seeded, stateful simulator | Repeatable offers, async acks, delays |
| 8 | Saga with compensation | Never half-booked, never over-charged |
| 9 | `Idempotency-Key` on execute | Safe retries |
| 10 | SSE over fetch-stream | Live updates with no token in the URL |
| 11 | Estimates excluded from the approved charge | Honest pricing |
| 12 | Simulator lab behind a flag | Demo harness off in production |

---

*Illustrative data. Forecasts are ranges, not quotes. In production, prices at booking always come from the supplier.*
