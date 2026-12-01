import "@fontsource/oswald/500.css";
import "@fontsource/oswald/600.css";
import "@fontsource/oswald/700.css";
import "@fontsource/instrument-serif/400-italic.css";
import "@fontsource/instrument-sans/400.css";
import "@fontsource/instrument-sans/600.css";
import "@fontsource/jetbrains-mono/400.css";
import "./styles.css";

import { createContext, useContext, useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Route, Routes, useNavigate, useParams } from "react-router-dom";
import { api, dayLabel, ensureSession, fmt, fmtExact, hm, tzName, useAsync, useTripEvents } from "./api";
import { t } from "./i18n";
import { PrefsBar, PrefsProvider, usePrefs } from "./prefs";
import type { Item, Message, Part, Plan, Trip } from "./api";
import { Checks, MoneyText, QR, Receipt, SplitFlap, StageRail } from "./components";
import { verifyChain, verifyScope } from "./trust";
import { LiveGlobe } from "./globe";
import { RoomView, RoomsHome } from "./rooms";
import { Country, World } from "./world";
import { Account, OAuthCallback } from "./account";
import { LivePanel, PlatformLinks, rideCopy } from "./live";
import type { RideLeg } from "./live";
import type { LedgerEvent, Verdict } from "./trust";

/* ---------- toast ---------- */
const ToastCtx = createContext<(msg: string, err?: boolean) => void>(() => {});
const useToast = () => useContext(ToastCtx);
function ToastHost({ children }: { children: React.ReactNode }) {
  const [t, setT] = useState<{ msg: string; err?: boolean } | null>(null);
  const timer = useRef<number>();
  const show = (msg: string, err?: boolean) => {
    setT({ msg, err }); clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setT(null), 3200);
  };
  return <ToastCtx.Provider value={show}>{children}{t && <div className={`toast${t.err ? " err" : ""}`} role="status">{t.msg}</div>}</ToastCtx.Provider>;
}

/** Press "/" anywhere to jump to the composer. */
function useSlashFocus(ref: React.RefObject<HTMLInputElement | HTMLTextAreaElement>) {
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (e.key === "/" && tag !== "INPUT" && tag !== "TEXTAREA") { e.preventDefault(); ref.current?.focus(); }
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [ref]);
}

/* ---------- landing ---------- */
const IDEAS = ["Goa for 4 nights next month, 2 adults, under ₹60k", "Weekend in Jaipur from Delhi", "Family trip to Kerala in March"];

function Hills() {
  // Rolling green hills with a lone walker: calm, open ground before the trip begins.
  return (
    <svg className="hills" viewBox="0 0 1440 260" preserveAspectRatio="none" aria-hidden>
      <defs>
        <linearGradient id="h1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#5f9e3a" /><stop offset="1" stopColor="#2f6a1f" /></linearGradient>
        <linearGradient id="h2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#7cb94a" /><stop offset="1" stopColor="#3d7d25" /></linearGradient>
      </defs>
      <path d="M0 140 C 240 40 420 60 640 120 S 1100 40 1440 110 V260 H0Z" fill="url(#h1)" opacity=".75" />
      <path d="M0 200 C 300 120 520 150 760 190 S 1180 140 1440 180 V260 H0Z" fill="url(#h2)" />
      <g transform="translate(980 166)"><circle cx="0" cy="-15" r="3" fill="#f3c9a8" /><rect x="-3" y="-12" width="6" height="9" rx="2" fill="#fff" /><rect x="-3" y="-3" width="6" height="9" rx="1" fill="#2b4fa8" /></g>
    </svg>
  );
}

function Landing() {
  const nav = useNavigate();
  const toast = useToast();
  const [text, setText] = useState(() => new URLSearchParams(location.search).get("q") ?? "");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  useSlashFocus(input);
  const dests = useAsync(() => api<any[]>("/catalog/destinations"), []);
  const trips = useAsync(async () => { await ensureSession(); return api<any[]>("/trips"); }, []);
  // A/B: exposure is logged by the same call that decides what renders, so "shown" and "counted" never diverge.
  const exp = useAsync(async () => { await ensureSession(); return api<{ variant: string }>("/experiments/landing_ideas/exposure", { body: {} }); }, []);
  const showIdeas = exp.data?.variant === "ideas_shown";

  const start = async (q = text) => {
    setBusy(true);
    try {
      await ensureSession();
      const t = await api<Trip>("/trips", { body: {} });
      if (q.trim()) await api(`/trips/${t.id}/messages`, { body: { text: q.trim() } });
      nav(`/trips/${t.id}`);
    } catch (e: any) { toast(e.message, true); setBusy(false); }
  };

  return (
    <div className="landing">
      <div className="tricolor"><i /><i /><i /></div>
      <header className="landing-top"><Link to="/" className="brand">WAYPOINT<i>.</i></Link><nav className="toplinks"><Link to="/world">World</Link><Link to="/rooms">{t("rooms")}</Link><Link to="/account">Account</Link><Link to="/lab">{t("experiments")}</Link><PrefsBar /></nav></header>
      <main className="landing-hero">
        <div>
          <h1 className="wordmark">WAYPOINT<span>.</span></h1>
          <p className="tag">{t("tagline")}</p>
          <p className="lede">{t("lede")}</p>
          <form className="composer-hero" onSubmit={(e) => { e.preventDefault(); start(); }}>
            <input ref={input} value={text} onChange={(e) => setText(e.target.value)} placeholder={t("where")} aria-label="Describe your trip" />
            <button className="btn" disabled={busy}>{busy ? t("starting") : t("plan_trip")}</button>
          </form>
          {showIdeas && <div className="ideas">{IDEAS.map((i) => <button key={i} type="button" className="idea" onClick={() => start(i)} disabled={busy}>{i}</button>)}</div>}
          <div className="rail-lite">{t("stages").split("|").map((s) => <div key={s}>{s}</div>)}</div>
          <div className="stats"><span><b>{dests.data?.length ?? "—"}</b>{t("destinations")}</span><span><b>0</b>{t("invented")}</span><span><b>HMAC</b>{t("signed")}</span></div>
        </div>
        <LiveGlobe dests={dests.data ?? []} onPick={(d) => { setText(`${d.city} for 4 nights next month, 2 adults`); input.current?.focus(); }} />
      </main>
      {!!trips.data?.length && (
        <section className="trips-strip">
          <h2>{t("your_trips")}</h2>
          <div className="trip-chips">{trips.data.slice(0, 8).map((t) => (
            <Link key={t.id} to={`/trips/${t.id}`} className="trip-chip">{t.title}<small>{t.stage} · {new Date(t.updated_at).toLocaleDateString("en-IN")}</small></Link>
          ))}</div>
        </section>
      )}
      <Hills />
    </div>
  );
}

/* ---------- experiments lab ---------- */
const pct = (x: number | null | undefined, d = 1) => (x == null ? "—" : `${(x * 100).toFixed(d)}%`);
function Lab() {
  const r = useAsync(async () => { await ensureSession(); return api(`/experiments/landing_ideas/results`); }, []);
  return (
    <div className="page-plain">
      <header className="topbar"><Link to="/" className="brand">W<i>.</i></Link><span className="route"><span className="codes">EXPERIMENTS</span></span></header>
      <main className="lab-page">
        {r.error && <div className="empty">{r.error}</div>}
        {r.data && <>
          <h1 className="section-title">{r.data.key}</h1>
          <p className="panel-sub">{r.data.question} Users enter only when the variant is actually shown; conversions are recorded by the server.
            A verdict needs {r.data.metrics[0].needed_per_arm ?? "enough"} users per arm to detect a {pct(r.data.mde_abs, 0)} lift.</p>
          <div className={`seal ${r.data.srm.ok ? "ok" : "bad"}`}><b>{r.data.srm.ok ? "✓" : "×"}</b>{r.data.srm.meaning}{r.data.srm.p_value != null && <small>SRM p = {r.data.srm.p_value.toFixed(4)}</small>}</div>
          {r.data.metrics.map((m: any) => (
            <section key={m.metric}>
              <h3 className="section-title">{m.metric.replace("_", " ")}</h3>
              <table className="abtable"><thead><tr><th>Variant</th><th>Users</th><th>Converted</th><th>Rate</th><th>95% CI</th><th>Lift vs control</th><th>p</th><th>Verdict</th></tr></thead>
                <tbody>{m.variants.map((v: any, i: number) => (
                  <tr key={v.variant}><td><b>{v.variant}</b>{i === 0 && <small> control</small>}</td><td className="num">{v.users}</td><td className="num">{v.conversions}</td>
                    <td className="num">{pct(v.rate)}</td><td className="num">{v.users ? `${pct(v.ci95[0])} – ${pct(v.ci95[1])}` : "—"}</td>
                    <td className="num">{v.lift_abs == null ? "—" : `${v.lift_abs >= 0 ? "+" : ""}${(v.lift_abs * 100).toFixed(1)} pts`}</td>
                    <td className="num">{v.p_value == null ? "—" : v.p_value.toFixed(3)}</td><td>{v.verdict ?? ""}</td></tr>))}</tbody></table>
            </section>))}
        </>}
      </main>
    </div>
  );
}

/* ---------- chat ---------- */
function Bubble({ m, trip, onAction, onPick }: { m: Message; trip: Trip; onAction: (a: any) => void; onPick: (id: string) => void }) {
  const plans = trip.search?.plans ?? [];
  return (
    <div className={`bubble ${m.role}`}>
      {m.parts.map((p: Part, i) => {
        switch (p.type) {
          case "text": return m.role === "assistant" ? <p key={i} className="say">{p.text}</p> : <span key={i}>{p.text}</span>;
          case "understood": return <div key={i}><div className="understood">{p.items.map((u: any, j: number) => <span key={j}><b>{u.label ?? u.slot}</b>{u.value ?? u.text}</span>)}</div><div className="source">from {p.source}</div></div>;
          case "choices": return <div key={i} className="choices">{p.options.map((o: any) => (
            <button key={o.label} className="choice" onClick={() => onAction({ slot: p.slot, value: o.value, label: o.label })}>
              {o.tag && <span className="chiptag">{o.tag} </span>}{o.label} {o.detail && <small>{o.detail}</small>}
            </button>))}</div>;
          case "trace": return <div key={i} className="trace">{p.calls.slice(0, 4).map((c: any, j: number) => <div key={j}><code>{c.op ?? c.name}</code><span>{c.supplier ?? ""} {c.ms != null ? `${c.ms}ms` : ""}</span></div>)}</div>;
          case "notice": return <div key={i} className={`notice ${p.tone}`}>{p.text}</div>;
          case "plans": return <div key={i} className="planpills">{plans.filter((pl) => p.plan_ids.includes(pl.id)).map((pl) => (
            <button key={pl.id} className="planpill" onClick={() => onPick(pl.id)}><span>{pl.name}</span><span className="num">{fmt(pl.costs.total)}</span></button>))}</div>;
          case "action": return <button key={i} className="btn small" style={{ marginTop: 10 }} onClick={() => onAction({ action: p.action })}>{p.label}</button>;
          default: return null;
        }
      })}
    </div>
  );
}

function Chat({ trip, onTrip, onPick }: { trip: Trip; onTrip: () => void; onPick: (id: string) => void }) {
  const toast = useToast();
  const [msgs, setMsgs] = useState<Message[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const log = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  useSlashFocus(box);
  useEffect(() => { api<Message[]>(`/trips/${trip.id}/messages`).then(setMsgs, () => {}); }, [trip.id]);
  useEffect(() => { log.current?.scrollTo({ top: log.current.scrollHeight, behavior: "smooth" }); }, [msgs, busy]);

  const send = async (body: { text?: string; action?: any }) => {
    if (body.action?.action === "recheck") { onTrip(); return; }
    setBusy(true);
    try {
      const r = await api<{ messages: Message[] }>(`/trips/${trip.id}/messages`, { body });
      setMsgs((m) => [...m, ...r.messages]); setText(""); onTrip();
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };
  return (
    <section className="col chatcol" aria-label="Copilot">
      <div className="chatlog" ref={log} aria-live="polite">
        {msgs.map((m) => <Bubble key={m.id} m={m} trip={trip} onAction={(a) => send({ action: a })} onPick={onPick} />)}
        {busy && <div className="typing"><i /><i /><i /></div>}
      </div>
      <form className="composer" onSubmit={(e) => { e.preventDefault(); text.trim() && send({ text: text.trim() }); }}>
        <textarea ref={box} rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="Change dates, budget, travellers…  ( / )"
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); text.trim() && send({ text: text.trim() }); } }} />
        <button className="btn" disabled={busy || !text.trim()} aria-label="Send">↑</button>
      </form>
    </section>
  );
}

/* ---------- panels ---------- */
function Compare({ trip, act }: { trip: Trip; act: Act }) {
  const plans = trip.search?.plans ?? [];
  if (!plans.length) return <div className="empty"><span className="serif">No plans yet.</span>Tell the copilot where, when and who's going — plans appear here with verified prices.</div>;
  const booked = ["execute", "reconcile", "done"].includes(trip.workflow);
  const cheapest = Math.min(...plans.map((p) => p.costs.total.amount_minor));
  return (
    <>
      <p className="panel-sub">Three strategies, same trip. Scores weigh value, comfort and experience.</p>
      <div className="plans">{plans.map((p: Plan) => {
        const sel = trip.selected_plan_id === p.id;
        return (
          <article key={p.id} className={`plan${sel ? " selected" : ""}`}>
            <div className="plan-head">
              <div className="name"><h3>{p.name}</h3>{p.within_budget != null && <span className={`fit ${p.within_budget ? "ok" : "over"}`}>{p.within_budget ? "Within budget" : `Over by ${fmt(p.budget_delta && { ...p.budget_delta, amount_minor: Math.abs(p.budget_delta.amount_minor) })}`}</span>}</div>
              <p>{p.headline}</p>
            </div>
            <div className="plan-total num">{fmt(p.costs.total)}<small>{p.costs.total.amount_minor === cheapest ? "lowest" : `+${fmt({ ...p.costs.total, amount_minor: p.costs.total.amount_minor - cheapest })}`}</small></div>
            <div className="scorebar" title={`Score ${p.score}`}><i style={{ width: `${Math.min(100, p.score)}%` }} /></div>
            <ul>{p.highlights.slice(0, 4).map((h) => <li key={h}>{h}</li>)}</ul>
            <div className="plan-lines">{p.costs.lines.map((l) => <div key={l.key} className={l.source === "estimate" ? "est" : ""}><span>{l.label}</span><span className="num">{fmt(l.amount)}</span></div>)}</div>
            <div className="plan-foot">
              {booked ? <span className="muted">{sel ? "Booked — manage it in My Trip" : "Trip already booked"}</span> : sel ? <button className="btn" onClick={() => act("/checkout/reprice", "Prices rechecked")}>Verify prices →</button>
                : <button className="btn ghost" onClick={() => act(`/plans/${p.id}/select`, `${p.name} selected`)}>Choose {p.name}</button>}
            </div>
          </article>
        );
      })}</div>
    </>
  );
}

const ICON: Record<string, string> = { flight: "✈", hotel: "⌂", activity: "★", transfer: "🚕", meal: "🍽", leg: "·" };
function Itinerary({ items, tripId }: { items: Item[]; tripId: string }) {
  const rides = useAsync(() => api<{ rides: { legs: RideLeg[] } }>(`/trips/${tripId}/insights`).catch(() => null), [tripId, items.length]);
  const rideFor = (id: string) => rides.data?.rides.legs.find((r) => r.item_id === id);
  const days = [...new Set(items.map((i) => i.day))];
  const [day, setDay] = useState<number | null>(null);
  if (!items.length) return <div className="empty"><span className="serif">Nothing scheduled.</span>Pick a plan to see it day by day.</div>;
  return (
    <>
      <div className="dayfilter">
        <button aria-pressed={day === null} onClick={() => setDay(null)}>{t("all_days")}</button>
        {days.map((d) => <button key={d} aria-pressed={day === d} onClick={() => setDay(d)}>{t("day", { n: d })}</button>)}
        <button className="linkish noprint" style={{ marginLeft: "auto" }} onClick={() => window.print()}>{t("print")}</button>
      </div>
      <div className="days">{days.filter((d) => day == null || d === day).map((d) => {
        const its = items.filter((i) => i.day === d);
        return (
          <section key={d} className="day">
            <h3>{t("day", { n: d })} <small>{dayLabel(its[0].date)}</small></h3>
            {its.map((i) => (
              <div key={i.id} className={`stop k-${i.kind} s-${i.status}${i.kind === "leg" || i.kind === "transfer" ? " leg" : ""}`}>
                <div className="t">{hm(i.start)}{i.kind === "flight" && <em className="tz">{tzName(i.start, i.meta?.dep_tz)}</em>}{i.end && <s>{hm(i.end)}{i.kind === "flight" && " " + tzName(i.end, i.meta?.arr_tz)}</s>}</div>
                <div className="pin"><i /></div>
                <div className="card"><b>{ICON[i.kind] ?? ""} {i.title}{i.status !== "planned" && <span className={`badge ${i.status}`}>{i.status.replace("_", " ")}</span>}</b>{i.subtitle && <small>{i.subtitle}</small>}
                  {(() => { const r = rideFor(i.id); return r && !r.booked_by_waypoint ? <PlatformLinks links={r.links} copyText={rideCopy(r)} /> : null; })()}</div>
                <div className="price">{i.cost ? fmt(i.cost) : ""}</div>
              </div>
            ))}
          </section>
        );
      })}</div>
    </>
  );
}

/** Server business time can be frozen or advanced, so count down on the server's clock, not the browser's. */
function useServerNow(serverNow?: string) {
  const skew = useMemo(() => (serverNow ? Date.parse(serverNow) - Date.now() : 0), [serverNow]);
  const [now, setNow] = useState(() => Date.now() + skew);
  useEffect(() => { setNow(Date.now() + skew); const t = setInterval(() => setNow(Date.now() + skew), 1000); return () => clearInterval(t); }, [skew]);
  return now;
}

/** Re-derives the approval digest in the browser: the button only signs what is on screen. */
function useScopeSeal(scope: unknown, digest?: string): Verdict {
  const [v, setV] = useState<Verdict>({ state: "checking" });
  useEffect(() => {
    let live = true; setV({ state: "checking" });
    if (digest) verifyScope(scope, digest).then((r) => live && setV(r), () => live && setV({ state: "unavailable" }));
    return () => { live = false; };
  }, [scope, digest]);
  return v;
}
const sealOk = (v: Verdict) => v.state === "ok" || v.state === "unavailable";

function Seal({ v }: { v: Verdict }) {
  const txt = { checking: "Checking signature scope…", ok: "Scope re-hashed in your browser · matches", unavailable: "Browser hashing unavailable (needs HTTPS) · server still enforces the digest", bad: "Scope does NOT match the digest · approval blocked" }[v.state];
  return <div className={`seal ${v.state}`} role="status"><b>{v.state === "ok" ? "✓" : v.state === "bad" ? "×" : "…"}</b>{txt}{v.state === "bad" && <small>{v.detail}</small>}</div>;
}

function Verify({ trip, act, toast }: { trip: Trip; act: Act; toast: (m: string, e?: boolean) => void }) {
  const co = trip.checkout;
  const [busy, setBusy] = useState(false);
  const seal = useScopeSeal(co?.scope, co?.digest);
  const now = useServerNow(trip.server_now);
  const forge = useAsync(() => (co ? api(`/trips/${trip.id}/forge`) : Promise.resolve(null)), [trip.id, co?.digest]);
  if (!co) {
    const sel = trip.search?.plans.find((p) => p.id === trip.selected_plan_id);
    return sel
      ? <div className="empty"><span className="serif">{sel.name} is on hold.</span>Estimates are {fmt(sel.costs.bookable_total)} bookable. Recheck every price with the suppliers before you sign anything.
          <div style={{ marginTop: 14 }}><button className="btn" onClick={() => act("/checkout/reprice", "Prices rechecked")}>{t("recheck_live")}</button></div></div>
      : <div className="empty"><span className="serif">Not verified yet.</span>Choose a plan in Compare, then recheck prices with every supplier.</div>;
  }
  const moved = co.previous_total.amount_minor !== co.total.amount_minor;
  const booked = ["execute", "reconcile", "done"].includes(trip.workflow);
  const left = Math.max(0, Math.floor((Date.parse(co.valid_until) - now) / 1000));
  const ttl = Math.max(1, (Date.parse(co.valid_until) - Date.parse(co.repriced_at)) / 1000);
  const lapsed = left === 0 && !booked;
  const book = async () => {
    setBusy(true);
    try {
      const r = await api(`/trips/${trip.id}/checkout/approve`, { body: { scope_digest: co.digest, amount_minor: co.total.amount_minor, currency: co.total.currency } });
      // Key derives from the single-use receipt, so a retried request after a dropped response cannot book twice.
      await api(`/trips/${trip.id}/checkout/execute`, { body: { receipt_id: r.receipt_id }, headers: { "Idempotency-Key": `exec-${r.receipt_id}` } });
      toast("Approved. Waiting for supplier confirmations…");
      await act(null);
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };
  const buffer = forge.data?.signal?.buffer;
  return (
    <div className="verify">
      <EntryCheck tripId={trip.id} />
      <div className="pricebox">
        <div className="row">{moved && <span className="was num">{fmt(co.previous_total)}</span>}<SplitFlap text={fmt(co.total)} /></div>
        <p>{moved ? `Suppliers moved the price by ${fmt({ ...co.total, amount_minor: co.total.amount_minor - co.previous_total.amount_minor }, true)}.` : "Every price matched the supplier."}</p>
        {!booked && (
          <div className={`quoteclock${lapsed ? " lapsed" : left < 120 ? " low" : ""}`}>
            <div className="bar"><i style={{ width: `${Math.min(100, (left / ttl) * 100)}%` }} /></div>
            <span>{lapsed ? t("quote_lapsed") : t("quote_held", { t: `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` })}</span>
            {buffer && <span className="muted">If it lapses, the trip could move up to {fmt(buffer)} (90% band, {forge.data.signal.headline.toLowerCase()})</span>}
          </div>
        )}
        <div className="actions">
          <button className="btn" disabled={busy || !!co.unavailable?.length || booked || lapsed || !sealOk(seal)} onClick={book}>{busy ? t("booking") : booked ? t("booked") : t("approve_book", { amount: fmtExact(co.total) })}</button>
          {!booked && <button className="btn ghost" onClick={() => act("/checkout/reprice", "Prices rechecked")}>{t("recheck")}</button>}
          {!booked && <button className="btn ghost" onClick={() => act("/plans/release", "Back to plans")}>{t("change_plan")}</button>}
        </div>
      </div>
      {fmt(co.total) !== fmtExact(co.total) && <p className="disclaimer">{t("charged_in", { amount: fmtExact(co.total) })} {fmt(co.total)}</p>}
      {!!co.changes?.length && <div className="changes">{co.changes.map((c: any) => <div key={c.component} className="change"><span>{c.title ?? c.component}<small>was {fmt(c.previous)}{c.reason ? ` · ${c.reason}` : ""}</small></span><MoneyText m={c.delta} signed /></div>)}</div>}
      <div className="changes">
        <h4 className="wysiwys">{t("what_you_sign")}</h4>
        {co.scope?.items?.map((it: any) => <div key={it.quote_id} className="change"><span>{it.title}<small>{it.supplier} · quote {it.quote_id} · terms {String(it.terms_digest).slice(0, 10)}…</small></span><span className="num">{fmtExact({ amount_minor: it.amount_minor, currency: it.currency })}</span></div>)}
        <Seal v={seal} />
        <div className="digest">sha256 · {co.digest}</div>
      </div>
      <Checks checks={co.checks ?? []} />
    </div>
  );
}

function OptionCard({ trip, d, o, toast, act }: { trip: Trip; d: any; o: any; toast: (m: string, e?: boolean) => void; act: Act }) {
  const seal = useScopeSeal(o.scope, o.scope_digest);
  const [busy, setBusy] = useState(false);
  const apply = async () => {
    setBusy(true);
    try {
      let receipt_id: string | undefined;
      if (o.requires_approval) receipt_id = (await api(`/trips/${trip.id}/disruptions/${d.id}/options/${o.id}/approve`, { body: { scope_digest: o.scope_digest, amount_minor: o.delta.amount_minor } })).receipt_id;
      await api(`/trips/${trip.id}/disruptions/${d.id}/options/${o.id}/apply`, { body: { receipt_id } });
      toast("Trip updated"); await act(null);
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };
  return (
    <div className={`option${o.recommended ? " rec" : ""}`}>
      <h4>{o.title}<MoneyText m={o.delta} signed /></h4>
      {o.requires_approval && <span className="needs">NEEDS APPROVAL</span>}
      <p>{o.summary}</p>
      <p>New total {fmt(o.new_total)}</p>
      {o.requires_approval && <Seal v={seal} />}
      <button className={`btn small${o.recommended ? "" : " ghost"}`} disabled={busy || (o.requires_approval && !sealOk(seal))} onClick={apply}>{busy ? "Applying…" : "Choose"}</button>
    </div>
  );
}

/** Aztec boarding pass. bwip-js is loaded lazily: it is large and only needed once a flight is confirmed. */
const FIELD_LABEL: Record<string, string> = { format_code: "Format", legs: "Legs", passenger_name: "Passenger", eticket: "E-ticket", pnr: "Booking ref",
  from: "From", to: "To", carrier: "Carrier", flight_number: "Flight", julian_date: "Day of year", compartment: "Cabin", seat: "Seat",
  sequence: "Check-in seq", passenger_status: "Status", conditional_size: "Extra data size" };
function BoardingPassCard({ o }: { o: any }) {
  const bp = o.boarding_pass, d = o.details ?? {};
  const [svg, setSvg] = useState("");
  const [open, setOpen] = useState(false);
  useEffect(() => {
    let live = true;
    import("bwip-js/generic").then((b) => live && setSvg(b.azteccode({ bcid: "azteccode", text: bp.data, scale: 3 }, b.drawingSVG()) as string), () => setSvg(""));
    return () => { live = false; };
  }, [bp.data]);
  return (
    <div className="bpass">
      <div className="bp-main">
        <div className="kind">{t("boarding_pass")} · {d.airline}</div>
        <div className="bp-route"><b>{d.origin}</b><span>✈</span><b>{d.destination}</b></div>
        <dl>
          <div><dt>{t("passenger")}</dt><dd>{bp.name}</dd></div><div><dt>{t("flight")}</dt><dd>{d.number}</dd></div>
          <div><dt>{t("departs")}</dt><dd>{dayLabel(d.depart.slice(0, 10))} · {hm(d.depart)} {tzName(d.depart, AIRPORT_TZ[d.origin])}</dd></div>
          <div><dt>{t("seat")}</dt><dd>{bp.seat.replace(/^0+/, "")}</dd></div><div><dt>Seq</dt><dd>{bp.sequence}</dd></div><div><dt>{t("pnr")}</dt><dd>{o.confirmation_code}</dd></div>
        </dl>
        <button className="linkish" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? t("hide") : t("whats_in_code")}</button>
        {open && <table className="bp-fields"><tbody>{bp.fields.map(([k, v]: [string, string]) => (
          <tr key={k}><td>{FIELD_LABEL[k] ?? k}</td><td className="mono">{v.replace(/ /g, "·")}</td></tr>))}</tbody></table>}
        <small className="muted">{bp.standard}. Seat assigned by the simulator.</small>
      </div>
      <div className="bp-code" aria-label={`Aztec barcode encoding ${bp.data}`} role="img" dangerouslySetInnerHTML={{ __html: svg }} />
    </div>
  );
}

/** The traveller notice an agent wrote, as the locked template rendered it. Sandboxed: no scripts, no same-origin. */
function NoticePreview({ tripId, did }: { tripId: string; did: string }) {
  const [open, setOpen] = useState(false); const [plain, setPlain] = useState(false);
  const n = useAsync(() => (open ? api(`/trips/${tripId}/disruptions/${did}/notice`) : Promise.resolve(null)), [open, did]);
  return (
    <div className="notice-prev">
      <button className="linkish" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? "Hide" : "Preview"} the traveller notice</button>
      {open && n.data && (
        <>
          <div className="np-meta">
            <span className={`best ${n.data.author === "ai" ? "fastest" : "greenest"}`}>{n.data.author === "ai" ? "worded by AI · passed template" : "template wording"}</span>
            {n.data.ai_rejected && <span className="np-rej">AI wording refused: {n.data.ai_rejected.map((e: any) => e.code.replace("template/", "")).join(", ")}</span>}
            <button className="linkish" onClick={() => setPlain(!plain)}>{plain ? "HTML" : "Plain text"}</button>
          </div>
          {plain ? <pre className="np-text">{n.data.text}</pre>
            : <iframe className="np-frame" title="Traveller notice email" sandbox="" srcDoc={n.data.html} />}
        </>
      )}
      {open && n.error && <small className="bad">{n.error}</small>}
    </div>
  );
}

const AIRPORT_TZ: Record<string, string> = { LHR: "Europe/London", JFK: "America/New_York", FRA: "Europe/Berlin", CDG: "Europe/Paris",
  SYD: "Australia/Sydney", NRT: "Asia/Tokyo", YYZ: "America/Toronto", DXB: "Asia/Dubai", SIN: "Asia/Singapore", BKK: "Asia/Bangkok" };

/** Where to check visa / entry rules for this passport. Links official sources; never states the rules. */
function EntryCheck({ tripId }: { tripId: string }) {
  const { passport } = usePrefs();
  const e = useAsync(() => api(`/trips/${tripId}/entry${passport ? `?passport=${passport}` : ""}`), [tripId, passport]);
  if (!e.data || e.data.status === "no_border" && !passport) return null;
  const d = e.data;
  return (
    <div className={`entry ${d.status}`}>
      <b>🛂 {t("entry_title")}</b>
      {d.status === "needs_passport" && <span>{t("entry_choose")}</span>}
      {d.status === "no_border" && <span>{t("entry_none")}</span>}
      {d.status === "unsupported_passport" && <span>{d.message}</span>}
      {d.status === "check_required" && <>
        <span>{d.message}</span>
        <ul>{d.sources.map((x: any) => <li key={x.url}><a href={x.url} target="_blank" rel="noopener noreferrer">{x.name} ↗</a>
          <small> · {x.authority}{x.checked === "unverified" && ` · ${t("unverified")}`}</small></li>)}</ul>
        <small className="muted">{t("entry_disclaimer")}</small>
      </>}
    </div>
  );
}

function NameForPass({ onSaved }: { onSaved: () => void }) {
  const [name, setName] = useState(""); const [err, setErr] = useState("");
  const ok = name.trim().split(/\s+/).length >= 2;
  return (
    <form className="namepass" onSubmit={async (e) => { e.preventDefault(); try { await api("/auth/me", { method: "PATCH", body: { name } }); onSaved(); } catch (x: any) { setErr(x.message); } }}>
      <b>Your flights are confirmed. One step to your boarding pass.</b>
      <span>Enter the lead passenger's first and last name exactly as on their ID.</span>
      <div><input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Asha Menon" aria-label="Passenger name as on ID" autoComplete="name" />
        <button className="btn small" disabled={!ok}>Issue boarding pass</button></div>
      {err && <small className="bad">{err}</small>}
    </form>
  );
}

function MyTrip({ trip, act, toast }: { trip: Trip; act: Act; toast: (m: string, e?: boolean) => void }) {
  const [v, setV] = useState<any>(null);
  if (!trip.orders.length) return <div className="empty"><span className="serif">Nothing booked yet.</span>Approve a verified plan and your tickets land here.</div>;
  return (
    <>
      {trip.disruptions.filter((d) => d.status === "open").map((d) => (
        <div key={d.id} style={{ marginBottom: 20 }}>
          <div className="alert">⚠ {d.summary}</div>
          <ul className="impacts">{d.impacts.map((im: any, i: number) => <li key={i} className={im.severity}>{im.title}</li>)}</ul>
          <NoticePreview tripId={trip.id} did={d.id} />
          <div className="options">{d.options.map((o: any) => <OptionCard key={o.id} trip={trip} d={d} o={o} toast={toast} act={act} />)}</div>
        </div>
      ))}
      <EntryCheck tripId={trip.id} />
      {trip.orders.some((o) => o.boarding_pass?.needs_name) && <NameForPass onSaved={() => act(null, "Boarding passes issued")} />}
      {trip.orders.filter((o) => o.boarding_pass?.data).map((o) => <BoardingPassCard key={"bp" + o.id} o={o} />)}
      <div className="grid2">{trip.orders.map((o) => (
        <div key={o.id} className="ticket">
          <div className="main"><div className="kind">{o.kind.toUpperCase()} · {o.supplier}</div><h4>{o.title}</h4>
            <div className="refs">PNR {o.confirmation_code ?? "—"} · {o.supplier_ref}</div>
            <span className={`status ${o.status}`}>{o.status}</span> <MoneyText m={o.amount} />
            {o.status === "pending" && <button className="linkish" style={{ marginLeft: 8 }} onClick={() => act("/checkout/reconcile", "Status refreshed")}>Check status</button>}</div>
          <div className="stub">{o.voucher ? <button className="linkish" onClick={() => setV(o)} aria-label="Show voucher"><QR value={o.voucher.code} /></button> : <span className="muted">…</span>}</div>
        </div>))}</div>
      {v && <div className="voucher-full" onClick={() => setV(null)}><div className="v"><h4>{v.title}</h4><QR value={v.voucher.code} size={220} /><div className="code">{v.voucher.code}</div><small className="muted">Signed {v.voucher.signature}… · tap to close</small></div></div>}
      <div className="lab">
        <h4>SIMULATOR LAB</h4><p>Rehearse a disruption and watch Waypoint adapt the plan.</p>
        <div className="row">
          <button className="btn small" onClick={() => act("/lab/delay", "Delay injected", { component: "flight_out", minutes: 180 })}>Delay outbound 3h</button>
          <button className="btn small ghost" onClick={() => act("/lab/market", "Next fare will move", { force_fare_move: true })}>Force fare move</button>
        </div>
      </div>
    </>
  );
}

function Forge({ trip }: { trip: Trip }) {
  const f = useAsync(() => api(`/trips/${trip.id}/forge`), [trip.id, trip.updated_at]);
  if (f.error) return <div className="empty"><span className="serif">Not enough to forecast.</span>{f.error}</div>;
  if (!f.data) return <div className="loading">Forecasting…</div>;
  const s = f.data.series as any[];
  const max = Math.max(...s.map((x) => x.p90 ?? x.p50)), W = 520, H = 200;
  const x = (i: number) => 30 + (i * (W - 60)) / Math.max(1, s.length - 1), y = (v: number) => H - 20 - (v / max) * (H - 40);
  const line = (k: string) => s.map((p, i) => `${i ? "L" : "M"}${x(i)} ${y(p[k] ?? p.p50)}`).join(" ");
  return (
    <div className="forge">
      <div className="chart">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Trip cost forecast">
          <path d={`${line("p90")} ${s.map((_, i) => `L${x(s.length - 1 - i)} ${y(s[s.length - 1 - i].p10 ?? s[s.length - 1 - i].p50)}`).join(" ")} Z`} fill="rgba(243,107,33,.12)" />
          <path d={line("p50")} fill="none" stroke="#f36b21" strokeWidth="2.5" />
          {s.map((p, i) => <text key={i} x={x(i)} y={H - 4} fontSize="11" textAnchor="middle" fill="#8088a8">{p.year}</text>)}
        </svg>
        <p className="disclaimer">Same trip, priced forward at {f.data.growth_pct}%/yr with a 90% band. Basis: {f.data.basis}.</p>
      </div>
      <div style={{ display: "grid", gap: 12, alignContent: "start" }}>
        <div className={`signal${f.data.signal.code === "wait" ? " wait" : ""}`}>SIGNAL<b>{f.data.signal.headline}</b>{f.data.signal.reason}</div>
        <div className="driver"><span>Price buffer (90%)</span>{fmt(f.data.signal.buffer)}</div>
        <div className="driver"><span>Days to departure</span>{f.data.days_to_departure}</div>
      </div>
    </div>
  );
}

/** Audit chain re-derived in the browser — the server's "verified" flag is a claim, this is the check. */
function TrustPanel({ trip }: { trip: Trip }) {
  const [open, setOpen] = useState(false);
  const [res, setRes] = useState<{ events: LedgerEvent[]; ok: boolean | null; badSeq: number | null } | null>(null);
  useEffect(() => {
    let live = true;
    api<{ events: LedgerEvent[] }>(`/trips/${trip.id}/ledger`).then(async ({ events }) => {
      const v = typeof crypto !== "undefined" && crypto.subtle ? await verifyChain(events) : null;
      live && setRes({ events, ok: v ? v.ok : null, badSeq: v?.badSeq ?? null });
    }, () => live && setRes(null));
    return () => { live = false; };
  }, [trip.id, trip.ledger.head]);
  const disagree = res && res.ok !== null && res.ok !== trip.ledger.verified;
  return (
    <div className="side ledger-mini">
      <h4>AUDIT LEDGER</h4>
      <div><span className={trip.ledger.verified ? "ok" : "bad"}>{trip.ledger.verified ? "✓" : "×"} Server</span> · {trip.ledger.count} events</div>
      <div>{!res ? <span className="muted">Re-checking in browser…</span>
        : res.ok === null ? <span className="muted">Browser hashing needs HTTPS</span>
        : <span className={res.ok ? "ok" : "bad"}>{res.ok ? "✓ Re-verified in your browser" : `× Broken at event #${res.badSeq}`}</span>}</div>
      {disagree && <div className="bad">Server and browser disagree — do not trust this trail.</div>}
      <div className="digest">{trip.ledger.head}</div>
      {res && <button className="linkish" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? "Hide" : "Explore"} chain</button>}
      {open && res && (
        <ol className="chain">{[...res.events].reverse().map((e) => (
          <li key={e.seq} className={res.badSeq != null && e.seq >= res.badSeq ? "broken" : ""}>
            <span className="seq">#{e.seq}</span>
            <span><b>{e.type}</b> {e.summary}<small>{e.actor} · {e.ts.slice(11, 19)} · {e.hash.slice(0, 10)} ← {e.prev_hash.slice(0, 6)}</small></span>
          </li>))}</ol>
      )}
    </div>
  );
}

/* ---------- workspace ---------- */
type Act = (path: string | null, ok?: string, body?: unknown) => Promise<void>;
const TABS = ["Compare", "Itinerary", "Verify", "My Trip", "Live", "Forge"] as const;
type Tab = (typeof TABS)[number];
const TAB_FOR: Record<string, Tab> = { plan: "Compare", verify: "Verify", book: "Verify", adapt: "My Trip" };

function Workspace() {
  const { id } = useParams();
  const toast = useToast();
  const [live, setLive] = useState(false);
  const tq = useAsync(async () => { await ensureSession(); return api<Trip>(`/trips/${id}`); }, [id]);
  const trip = tq.data;
  const [tab, setTab] = useState<Tab>("Compare");
  const stage = useRef<string>();
  useEffect(() => { if (trip && stage.current !== trip.stage) { setTab(TAB_FOR[trip.stage]); stage.current = trip.stage; } }, [trip?.stage]); // eslint-disable-line
  useTripEvents(id, () => { setLive(true); tq.reload(); });

  const act: Act = async (path, ok, body = {}) => {
    try { if (path) await api(`/trips/${id}${path}`, { body }); await tq.reload(); ok && toast(ok); }
    catch (e: any) { toast(e.message, true); }
  };
  const share = () => navigator.clipboard?.writeText(location.href).then(() => toast("Link copied"), () => toast("Copy failed", true));

  if (tq.error) return <div className="loading">{tq.error} · <Link to="/">Home</Link></div>;
  if (!trip) return <div className="loading">Loading trip…</div>;
  const sel = trip.search?.plans.find((p) => p.id === trip.selected_plan_id);
  const items = trip.revision?.itinerary ?? sel?.itinerary ?? trip.search?.plans[0]?.itinerary ?? [];
  const costs = trip.revision?.costs ?? sel?.costs;
  const openDisruption = trip.disruptions.some((d) => d.status === "open");
  const i = trip.intent ?? {};

  return (
    <div className="shell">
      <header className="topbar">
        <Link to="/" className="brand">W<i>.</i></Link>
        <div className="route"><span className="codes">{i.origin ?? "···"}<em>→</em>{i.destination ?? "···"}</span>
          <span className="meta">{trip.title}{i.nights ? ` · ${i.nights} nights` : ""}</span></div>
        <StageRail stage={trip.stage} />
        <button className="btn small ghost noprint" onClick={share}>{t("share")}</button>
        <PrefsBar />
        <span className={`live${live ? "" : " off"}`}>{live ? t("live") : t("idle")}</span>
      </header>
      <div className="work">
        <Chat trip={trip} onTrip={() => tq.reload()} onPick={(pid) => act(`/plans/${pid}/select`, "Plan selected").then(() => setTab("Compare"))} />
        <main className="col maincol">
          <div className="tabs" role="tablist">{TABS.map((x) => (
            <button key={x} role="tab" aria-selected={tab === x} onClick={() => setTab(x)}>{t(`tab.${x}` as any)}{x === "My Trip" && openDisruption && <span className="dot" />}</button>))}</div>
          <div className="panel" key={tab}>
            {tab === "Compare" && <Compare trip={trip} act={act} />}
            {tab === "Itinerary" && <Itinerary items={items} tripId={trip.id} />}
            {tab === "Verify" && <Verify trip={trip} act={act} toast={toast} />}
            {tab === "My Trip" && <MyTrip trip={trip} act={act} toast={toast} />}
            {tab === "Live" && <LivePanel trip={trip} />}
            {tab === "Forge" && <Forge trip={trip} />}
          </div>
        </main>
        <aside className="col sidecol">
          {costs ? <Receipt costs={costs} /> : <div className="empty">Costs appear once a plan is chosen.</div>}
          {sel && <div className="side"><h4>CHECKS</h4><Checks checks={sel.checks} /></div>}
          <TrustPanel trip={trip} />
        </aside>
      </div>
      <nav className="mobile-nav">{TABS.map((x) => <button key={x} aria-pressed={tab === x} onClick={() => setTab(x)}>{t(`tab.${x}` as any)}</button>)}</nav>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <PrefsProvider>{() => <BrowserRouter><ToastHost><Routes><Route path="/" element={<Landing />} /><Route path="/trips/:id" element={<Workspace />} /><Route path="/lab" element={<Lab />} /><Route path="/rooms" element={<RoomsHome />} /><Route path="/rooms/:id" element={<RoomView />} /><Route path="/world" element={<World />} /><Route path="/world/:code" element={<Country />} /><Route path="/account" element={<Account />} /><Route path="/auth/callback/:provider" element={<OAuthCallback />} /></Routes></ToastHost></BrowserRouter>}</PrefsProvider>,
);
