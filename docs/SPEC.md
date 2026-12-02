# Waypoint feature specification

Covers the trust, platform and social layers added on top of the core plan → verify → book → adapt
workflow. Each section states the contract, the invariants the code enforces, and how it is verified.
Run everything with `cd backend && pytest` and `node frontend/e2e/trust-flow.cjs` (servers running).

The rule every feature follows: **the model proposes, the backend decides.** No AI output, client
request or third-party service can set a price, a booking status or a link a traveller follows.

---

## 1. Boarding passes (IATA BCBP + Aztec)

**What:** each confirmed flight order carries the lead passenger's boarding pass. The pass is an
IATA Bar Coded Boarding Pass (Resolution 792) string, rendered as an Aztec symbol.

**Contract:** `GET /api/trips/{id}` → `orders[].boarding_pass`:

| Field | Meaning |
|---|---|
| `data` | 60-character BCBP mandatory section, single leg (`M1…`), conditional size `00` |
| `fields` | `[name, value]` in standard order (format, legs, name/20, e-ticket, PNR/7, from, to, carrier/3, flight/5, Julian date, cabin, seat/4, sequence/5, status, size) |
| `seat`, `sequence` | Deterministic simulator assignment from the order id |
| `needs_name` | `true` when the account name is a single word; the pass is withheld until `PATCH /api/auth/me {name}` |

**Invariants:**
- No pass before the airline confirms the order (`status == confirmed`).
- `bcbp.build()` validates every field and asserts each width and the 60-character total, so a malformed string can't be produced.
- Names are reduced to ASCII as `SURNAME/GIVEN` and truncated to 20 characters.

**Verified:**
- `tests/test_bcbp.py` covers the exact layout, 6 malformed inputs, issue timing and the name gate.
- The Aztec code rendered in the browser was decoded with zxing-cpp and matched the string exactly.

**Limits:**
- Only the lead passenger gets a pass, because other travellers' names aren't collected yet.
- Seats are assigned by the simulator.

## 2. Traveller notices (locked template, agent guardrails)

**What:** when a disruption opens, Waypoint drafts the traveller email. An AI may reword the advisory
text; the template decides whether that wording is allowed to ship.

**Contract:**
- `GET /api/trips/{id}/disruptions/{did}/notice` returns `{ok, html, text, fill, author: "template"|"ai", ai_rejected, facts}`.
- `POST /api/trips/{id}/disruptions/{did}/notice/check` takes a fill. It returns `{ok, errors[]}`, plus `html` and `text` only when the fill is accepted.

**Fill:**
- `kind`: `delay`, `cancellation` or `schedule_change`.
- `flight`: matches `^[A-Z0-9]{2,3} \d{1,4}$`.
- `new_time`: matches `HH:MM`.
- `delay_min`: 5–720.
- `preview`: 10–140 characters.
- `slot`: at most 8 blocks of type `heading`, `text`, `button` or `link`.

| Error code | Rule |
|---|---|
| `template/value` | Field missing, wrong type, out of range or unknown |
| `template/slot-element` | Block type other than heading, text, button or link |
| `template/slot-count` | More than one heading, or not exactly one button |
| `template/link-domain` | Href scheme or host outside `public_app_url`'s host (`javascript:` included) |
| `template/link-text` | Vague link text ("click here", "here", "link", …) |
| `template/markup` | HTML, markdown links or URLs inside text or preview |
| `template/price` | A ₹, Rs or INR amount that isn't one of the disruption's computed amounts |

**Invariants:**
- The draft must pass its own template; a failure raises an error instead of reaching the traveller.
- AI wording that fails is never shown. The safe draft is used instead, and the reasons are recorded in `ai_rejected`.
- All agent strings are HTML-escaped. The layout is table-based, 600 px wide, and the button uses dark text on orange for contrast.

**Verified:** `tests/test_notices.py` covers:
- 1 accepted fill and 11 attacks, each with its expected error code;
- the AI fallback: an invented ₹2,000 plus a URL is refused, and an honest ₹300 is accepted;
- a non-owner getting 404.

## 3. A/B testing

**Contract:**
- `GET /api/experiments` returns `{key: variant}` and logs no exposure.
- `POST /api/experiments/{key}/exposure` returns `{variant}`. It's idempotent, and the client calls it in the same step that renders the variant.
- `GET /api/experiments/{key}/results` returns, per metric and variant: users, conversions, rate, 95% Wilson interval, absolute lift against control, two-proportion z-test p-value, and a verdict. It also returns the uneven-split check (`srm`) and `needed_per_arm`, the sample required for 80% power at the experiment's minimum detectable lift. It's hidden when `WAYPOINT_EXPERIMENT_RESULTS_PUBLIC=false`.

**Invariants:**
- Assignment is `sha256(key:user_id)`, so it's stable, needs no storage and splits as weighted.
- Conversions (`trip_started`, `booked`) are recorded by the server at the real event, once per user, and only for users with a logged exposure.
- The verdict stays "not enough data yet" until both arms reach `needed_per_arm`, which guards against stopping a test too early.
- Uneven-split p < 0.001 marks the results as untrustworthy.

**Verified:** `tests/test_experiments.py` covers:
- 20,000-user balance and stability;
- the statistics against textbook values (Wilson 10/100, z-test, chi-square critical values, n = 1,094 for 20% → 25%);
- conversions being gated on exposure.

**Live experiment:** `landing_ideas` (trip-idea chips shown or hidden). The results page is `/lab`.

**Bug fixed while building it:** concurrent `ensureSession()` calls created several guest accounts per
browser, splitting one person across experiment arms. Callers now share one in-flight request.

## 4. Travel rooms: profiles, matching, live chat

**Contract:**

| Endpoint | Purpose |
|---|---|
| `GET` / `PUT /api/profile` | Display name, home city, interests (fixed list), style, bio, `discoverable` (default **false**) |
| `GET /api/trips/{id}/matches` | Discoverable travellers with the same destination and ≥1 overlapping day, scored |
| `POST /api/rooms`, `/rooms/join {code}` | Create a room (owner gets an invite code); join with a code |
| `POST /api/rooms/{id}/invite {handle}` | Invite a matched traveller; they accept or decline |
| `GET /api/rooms/{id}`, `POST …/messages`, `GET …/events` | Members only: history, post, live stream |
| `POST /api/rooms/{id}/leave`, `POST /api/blocks {handle}` | Leave a room; mutual block |

**Match score:** `0.5 × min(1, overlap days ÷ your trip length) + 0.3 × interest overlap (Jaccard) + 0.2 × same travel style`.
Each match comes with readable reasons, e.g. "3 days together in Kochi · both into food".

**Privacy and safety invariants:**
- **Discovery:** profiles are invisible unless the traveller opts in.
- **What a match reveals:** display name, home city, interests, style and bio only. Never user ids, emails, legal names, trip ids or exact dates.
- **Handles:** matches are addressed by HMAC handles that only the server can resolve.
- **Access:** non-members get 404 on read, post and stream, and a wrong invite code reveals nothing.
- **Invites:** an invited user isn't a member until they accept. Only owners see the invite code.
- **Contact details:** phone numbers and emails are refused in messages and bios (422 `rooms.contact_details`).
- **Rate limit:** the existing per-user chat limiter applies.
- **Blocking:** it's mutual, removes the person from matches, and filters their messages from history and from the live stream, for the blocker only.

**Verified:**
- `tests/test_rooms.py` covers opt-in, overlap, ranking, blocking, no identifiers leaking, the invite and accept flow, outsiders getting 404, the contact guard and validation.
- In a browser with two separate sessions: match, invite, accept, then messages both ways live in about 70–90 ms without reloading.

**Limits:**
- Events go through an in-process bus, so run a single API instance, or swap the bus for Redis or Postgres pub/sub before scaling out.
- There's no moderation queue; reports go nowhere yet.

## 5. MCP server (`/mcp`)

**What:** Waypoint as a Model Context Protocol server, so a hosted assistant (Claude or any MCP client)
can plan trips for the signed-in traveller.

**Transport:**
- Streamable HTTP at `POST /mcp/`, stateless, with JSON responses, so it scales horizontally.
- Protocol negotiated with the official SDK, `mcp` ≥ 1.23 (2025-06-18 confirmed with a raw initialize).

**Auth:**
- Every HTTP request needs `Authorization: Bearer <Waypoint API token>`, including discovery calls.
- A missing or invalid token gets `401` with `WWW-Authenticate: Bearer`, and every tool re-validates the token.
- This is bearer auth on a protected resource, **not** an OAuth 2.1 authorization server.
- DNS-rebinding protection allows only `WAYPOINT_MCP_ALLOWED_HOSTS` and `WAYPOINT_MCP_ALLOWED_ORIGINS`.

| Tool | Read-only | Does |
|---|---|---|
| `list_trips` | yes | The traveller's trips |
| `get_trip` | yes | Stage, intent, plans with verified totals, orders, open disruptions, `approve_in_app` link |
| `plan_trip` | no | Create or refine a trip in plain words (same copilot as the app) |
| `explain_price` | yes | Price story with evidence tags; transport options |
| `check_notice` | yes | Validate a drafted notice against the locked template |

**Invariant:** no tool approves, signs, executes, pays or applies anything. Money moves only when a
person signs in the app. `tests/test_mcp.py` asserts the exact tool list and that no tool name
contains approve, execute, pay, book, sign or apply.

**Verified:** `tests/test_mcp.py` uses the official MCP client over real HTTP against uvicorn. It covers
discovery, read-only hints, planning, cross-user `trip.not_found`, the 401 without a token, and a foreign `Host` being
rejected even with a valid token.

**Connect a client:**
```json
{ "mcpServers": { "waypoint": { "type": "http", "url": "https://YOUR-HOST/mcp/",
  "headers": { "Authorization": "Bearer <token from POST /api/auth/guest or /api/auth/login>" } } } }
```

## 6. Hosting

The `Dockerfile` builds one image: the web app, served by the API, with MCP at `/mcp`.
- It runs as a non-root user (UID 10001), has a health check on `/api/health`, and stores data in `/data` (SQLite by default).
- `--proxy-headers` is on for platforms that terminate TLS in front of the app.

```bash
docker build -t waypoint .
docker run -p 8000:8000 -v waypoint-data:/data \
  -e WAYPOINT_SECRET_KEY=<64 hex chars> \
  -e WAYPOINT_PUBLIC_APP_URL=https://YOUR-HOST \
  -e 'WAYPOINT_MCP_ALLOWED_HOSTS=["YOUR-HOST"]' \
  -e 'WAYPOINT_MCP_ALLOWED_ORIGINS=["https://YOUR-HOST"]' \
  waypoint
```

**Build options:**
- `--build-arg REGISTRY=public.ecr.aws/docker/library/` pulls the same official base images from a mirror, if Docker Hub rate-limits you.
- `--secret id=ca,src=<bundle>` supplies an extra CA bundle for builds behind a TLS-inspecting proxy. It's mounted only during the build and never stored in a layer.

**Verified in this repo's environment:**
- The image built.
- The container answered the health check, served the web app, refused MCP without a token (401), completed MCP initialize, and listed the 5 tools.
- It ran as UID 10001, and no proxy CA was left in the image.

**Before production:**
- Set `WAYPOINT_ENVIRONMENT=production`. The app then refuses to start unless `WAYPOINT_SECRET_KEY` is 32+ characters and `WAYPOINT_SIMULATOR_LAB_ENABLED=false`.
- Use Postgres (`pip install .[postgres]`, `WAYPOINT_DATABASE_URL=postgresql+psycopg://…`).
- Run a single instance until the event bus is shared (see §4).

## 7. International

**Fly from anywhere:**
- World gateways LHR, JFK, FRA, CDG, SYD, NRT and YYZ (plus DXB, SIN, BKK) connect through Indian and Gulf/Asian hubs.
- Airports carry IANA time zones. `Airport.offset_on(date)` gives DST-correct offsets: London is UTC+0 in December and +1 in June.
- Long-haul connections search the arrival day too, and allow up to 7 h layovers.
- Flight items carry `dep_tz`, `arr_tz` and `via`, and the UI labels times ("14:45 GMT → 09:20 GMT+5:30").
- "International" means the trip crosses a border relative to *this* traveller (`cross_border(origin, dest)`). That drives immigration buffers, timing checks, and the absence of overland options.

**Any currency:**
- `GET /api/fx` returns ECB reference rates per INR for INR, USD, EUR, GBP, AED (via the USD peg), SGD, THB, AUD, JPY and CAD, cached for 1 h.
- `fmt()` shows converted amounts prefixed "≈". `fmtExact()` shows the charged INR amount, and is used on the Approve button, the "What you sign" lines and every signed scope.
- If live rates are unavailable, the picker falls back to INR. The default currency comes from the browser's region.

**Languages:**
- English, Hindi, Spanish, French and Arabic (right-to-left via `<html dir>`).
- Dates and numbers are formatted for the chosen locale. The choice is saved per browser.
- Covered: navigation, tabs, landing page, money actions, boarding pass and entry panel.
- The copilot's chat replies are generated by the server and are still English.
- Translations are machine-assisted; get a native-speaker review before launch.

**Visa and entry:**
- `GET /api/trips/{id}/entry?passport=GB` detects border crossings (destination and connection countries) for that passport.
- It links the destination's official government pages and the traveller's own government's travel advice, each marked as `loaded`, or `unverified` where the site blocks automated checks.
- It **never states a visa rule**. The passport choice stays in the browser and is sent only as a query parameter.
- Shown on Verify (before signing) and on My Trip.

**Verified:**
- `tests/test_international.py` covers DST offsets; London → Kochi, New York → Jaipur and Sydney → Bangkok plans; cross-border rules; entry links; and FX parsing with the AED peg.
- In a browser with an en-GB locale: GBP defaults, "≈£" plans, GMT-labelled flights, the UK-passport entry panel, an Approve button in ₹, Arabic RTL and Hindi.

## 8. External sign-in, encrypted credentials, plugin tokens

**Providers:**
- Google, GitHub and Microsoft, using OAuth 2.0 authorization code + PKCE (S256).
- A provider is enabled when its `WAYPOINT_OAUTH_<PROVIDER>_CLIENT_ID` and `_CLIENT_SECRET` are set.
- Register the redirect URI `<WAYPOINT_PUBLIC_APP_URL>/auth/callback/<provider>` in each provider's console.
- `GET /api/auth/providers` lists only the configured providers.

**Flow:**
1. `POST /api/auth/oauth/{p}/start {link}` returns the authorize URL. The server stores SHA-256(state) and the AES-GCM-sealed PKCE verifier.
2. The provider redirects to `/auth/callback/{p}`.
3. `POST /api/auth/oauth/{p}/callback {code, state}` consumes the state (single use, 10 min), exchanges the code with the verifier, and returns a Waypoint session.

**Account rules:**
- A provider account signs in only the user it is linked to.
- **A matching email never merges accounts.** That's an account-takeover vector, so linking requires a signed-in session (`link: true`).
- The same provider account can't be linked to two users (409 `oauth.already_linked`).

**At rest:**
- Provider access and refresh tokens are sealed with AES-256-GCM, bound to `provider:subject`, and never returned by any endpoint.
- Key: `WAYPOINT_ENCRYPTION_KEY` (32 bytes, base64url). Generate one with `python -c "import os,base64;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"`.
- Production refuses to start without it. Development derives a key from the secret with HKDF.

**Plugin tokens:**
- `POST /api/tokens` returns `wpt_…` once. Only SHA-256 is stored; tokens can be listed (prefix only), revoked and given an expiry (≤ 365 days).
- They authenticate the REST API and MCP. They are **refused** (403 `auth.human_required`) for checkout approve and execute, disruption approve and apply, creating tokens, and disconnecting accounts.

**Verified:**
- `tests/test_accounts.py` uses a fake GitHub that enforces PKCE. It covers sign-in, encrypted storage (no plaintext in the DB), same-account re-login, state replay, forged and expired state, no email merge, explicit linking, cross-user linking refused, plugin tokens unable to approve or mint tokens, revocation, and vault tampering and wrong-context failures.
- `tests/test_mcp.py` checks that an MCP client works with a plugin token.

**Not verifiable here:** a round trip with the real provider endpoints needs your registered OAuth apps.

## 9. World coverage

`/world` lists all 195 countries (193 UN members and 2 observers) from vendored GitHub open data. Provenance, licences and editorial choices are in `backend/app/data/LICENSES.md`; rebuild with `scripts/build_countries.py`.

Each country page shows:
- the Wikipedia summary;
- weather at the gateway airport (Open-Meteo);
- GDACS Orange/Red disaster alerts from the last 30 days;
- the last 7 days of Wikipedia Current events news, split into critical, positive and general by Wikipedia's own section headings;
- ECB exchange rates where the currency is covered;
- official entry links for the chosen passport;
- prefilled flight-search links from your airport;
- "Plan a trip" where the simulator has inventory.

**Rate limits:** sources are spaced per host and honour `Retry-After`; partial results are labelled. Set `WAYPOINT_HTTP_CONTACT` so public APIs can reach the operator. Wikimedia asks for this, and it throttles anonymous clients on shared IPs.

## 10. Real-scenario sweep

`backend/scripts/scenarios.py` drives a running API the way real users and buggy clients do. It covers:
- **Messy input:** informal Indian English, Hindi and Arabic, emoji, 1,000-character and injection text, impossible dates, absurd budgets and groups.
- **Flow abuse:** double approvals, wrong amounts, fake receipts, parallel executes, applying twice, chatting on a booked trip.
- **Concurrency:** parallel chat on one trip.
- **Odd inputs:** unusual country codes, non-Latin names.

It reports every 5xx.

**Bugs it found, now fixed and covered by `tests/test_scenarios.py`:**
1. **"goa for 0 nights" / "40 nights" crashed with a 500.** Trip validation rejected the parsed value. Now it's refused with a notice ("Trips can be 1–21 nights…").
2. **"Trip to Paris" was accepted as a destination after the world-origins change.** CDG was taken as the destination and the user hit a misleading "try different dates" three steps later. Departure-only gateways are now treated as unknown places, and the reply links the live World page for that country.
3. **Unhandled errors dropped the connection.** Now any unexpected error returns a JSON 500 with a reference ID; details are logged, not leaked.

**Invariants confirmed:**
- Four parallel executes with one receipt produced exactly one set of orders.
- Applying a paid disruption option twice charged once.
- A wrong approval amount is refused.
- Chat never alters a booked trip.
