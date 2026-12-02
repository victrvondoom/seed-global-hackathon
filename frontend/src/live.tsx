import { useEffect, useState } from "react";
import { api, fmt, useAsync } from "./api";
import { t } from "./i18n";
import type { Trip } from "./api";
import { Companions } from "./rooms";
import { TransportBars } from "./charts";

type Story = { key: string; direction: "up" | "down" | "neutral"; title: string; why: string; evidence: string; source: string; url?: string; fetched_at?: string; series?: { year: number; pct: number }[] };
export type Platform = { name: string; url: string; prefills: string[]; check: "tested" | "documented" | "unverified" | "home"; note?: string | null };
type Opt = { platforms?: Platform[]; mode: string; label: string; bookable: boolean; evidence: string; cost: { amount_minor: number; currency: string }; door_to_door_h: number; co2_kg: number; basis: string; best?: string[] };

const MODE_ICON: Record<string, string> = { flight: "✈", bus: "🚌", train: "🚆", cab: "🚕" };
const ARROW = { up: "↑", down: "↓", neutral: "→" } as const;
const hhmm = (iso?: string) => (iso ? new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : "");

/** Where a claim came from, stated plainly next to the claim. */
function Evidence({ s }: { s: { evidence: string; source: string; url?: string | null; fetched_at?: string } }) {
  const label = { observed: "OBSERVED", live: "LIVE", cached: "LIVE · CACHED", stale: "STALE", model: "MODEL", estimate: "ESTIMATE", unavailable: "UNAVAILABLE" }[s.evidence] ?? s.evidence.toUpperCase();
  return (
    <span className={`ev ev-${s.evidence}`}>
      <b>{label}</b> {s.url ? <a href={s.url} target="_blank" rel="noreferrer noopener">{s.source}</a> : s.source}
      {s.fetched_at && <> · {hhmm(s.fetched_at)}</>}
    </span>
  );
}

function Bars({ series }: { series: { year: number; pct: number }[] }) {
  const pts = [...series].reverse(), max = Math.max(...pts.map((p) => p.pct), 1);
  return (
    <svg className="cpi" viewBox={`0 0 ${pts.length * 34} 46`} role="img" aria-label={`India CPI: ${pts.map((p) => `${p.year} ${p.pct}%`).join(", ")}`}>
      {pts.map((p, i) => (
        <g key={p.year}>
          <rect x={i * 34 + 6} y={34 - (p.pct / max) * 26} width="22" height={(p.pct / max) * 26} rx="3" />
          <text x={i * 34 + 17} y={44} textAnchor="middle">{String(p.year).slice(2)}</text>
          <text x={i * 34 + 17} y={30 - (p.pct / max) * 26} textAnchor="middle" className="v">{p.pct}</text>
        </g>))}
    </svg>
  );
}


const CHECK_TXT = { tested: "link tested", documented: "official link format", unverified: "search prefilled", home: "" } as const;

/** Opens a third-party platform. Where it can't take a prefilled route, copy the addresses first so it's one paste away. */
export function PlatformLinks({ links, copyText }: { links: Platform[]; copyText?: string }) {
  const [copied, setCopied] = useState<string | null>(null);
  if (!links.length) return null;
  const open = async (l: Platform, e: React.MouseEvent) => {
    if (l.check !== "home" || !copyText) return;
    e.preventDefault();
    try { await navigator.clipboard.writeText(copyText); setCopied(l.name); } catch { setCopied(null); }
    window.open(l.url, "_blank", "noopener,noreferrer");
  };
  return (
    <div className="plinks">{links.map((l) => (
      <a key={l.name} className={`plink c-${l.check}`} href={l.url} target="_blank" rel="noopener noreferrer" onClick={(e) => open(l, e)}
        title={l.note ?? (l.prefills.length ? `Opens with ${l.prefills.join(", ")} filled in` : "Opens the platform")}>
        <b>{l.name} ↗</b>
        <small>{copied === l.name ? "addresses copied — paste in app" : l.prefills.length ? `prefills ${l.prefills.join(" · ")}` : l.note ?? "opens app"}{CHECK_TXT[l.check] && l.prefills.length ? ` · ${CHECK_TXT[l.check]}` : ""}</small>
      </a>))}</div>
  );
}

export type RideLeg = { item_id: string; day: number; start: string; title: string; booked_by_waypoint: boolean; from: { name: string }; to: { name: string }; km: number; estimates: Record<string, { amount_minor: number; currency: string }>; links: Platform[] };
export const rideCopy = (r: RideLeg) => `Pickup: ${r.from.name}\nDrop: ${r.to.name}`;

function Rides({ legs, note }: { legs: RideLeg[]; note?: string | null }) {
  if (!legs.length) return null;
  return (
    <>
      <h3 className="section-title">Rides at your destination</h3>
      {note && <div className="notice-light">{note}.</div>}
      <div className="rides">{legs.map((r) => (
        <div key={r.item_id} className="ride">
          <div className="ride-head"><span className="mono">Day {r.day} · {r.start.slice(11, 16)}</span><b>{r.from.name} → {r.to.name}</b><span className="muted">{r.km} km</span>
            {r.booked_by_waypoint && <span className="best greenest">booked in your plan</span>}</div>
          <div className="fares">{(["bike", "auto", "cab"] as const).filter((k) => r.estimates[k]).map((k) => (
            <span key={k}><i aria-hidden>{{ bike: "🏍", auto: "🛺", cab: "🚗" }[k]}</i>{k} ~{fmt(r.estimates[k])}</span>))}<small>planning estimates — the app shows the real fare</small></div>
          <PlatformLinks links={r.links} copyText={rideCopy(r)} />
        </div>))}</div>
    </>
  );
}

export function LivePanel({ trip }: { trip: Trip }) {
  const q = useAsync(() => api(`/trips/${trip.id}/insights`), [trip.id, trip.selected_plan_id, trip.checkout?.digest]);
  useEffect(() => { const t = setInterval(q.reload, 60_000); return () => clearInterval(t); }, [q.reload]); // ADS-B cache TTL
  if (q.error) return <div className="empty"><span className="serif">Not enough to look up yet.</span>{q.error}</div>;
  if (!q.data) return <div className="loading">Fetching live evidence…</div>;
  const { transport, price_story, sky, route } = q.data;
  const opts: Opt[] = transport.options;
  const maxOf = (f: (o: Opt) => number) => Math.max(...opts.map(f), 1);
  const [mc, mt, mg] = [maxOf((o) => o.cost.amount_minor), maxOf((o) => o.door_to_door_h), maxOf((o) => o.co2_kg)];
  return (
    <div className="live-panel">
      <p className="panel-sub">{route.from.city} → {route.to.city} · {route.pax} traveller{route.pax > 1 ? "s" : ""} · return · {route.days_out} days out. Every figure carries its source; only the flight is a bookable quote.
        <button className="linkish" style={{ marginLeft: 8 }} onClick={q.reload}>Refresh</button></p>

      <h3 className="section-title">{t("how_to_get_there")}</h3>
      {opts.length > 1 && <TransportBars options={opts} />}
      <div className="modes">{opts.map((o) => (
        <div key={o.mode} className={`mode${o.bookable ? " bookable" : ""}`}>
          <div className="mode-head"><span className="mi" aria-hidden>{MODE_ICON[o.mode]}</span><b>{o.label}</b>
            {o.best?.map((b) => <span key={b} className={`best ${b}`}>{b}</span>)}</div>
          <dl>
            <dt>Cost</dt><dd><span className="num">{fmt(o.cost)}</span><i style={{ width: `${(o.cost.amount_minor / mc) * 100}%` }} /></dd>
            <dt>Door to door</dt><dd><span className="num">{o.door_to_door_h} h</span><i style={{ width: `${(o.door_to_door_h / mt) * 100}%` }} /></dd>
            <dt>CO₂e</dt><dd><span className="num">{o.co2_kg} kg</span><i className="g" style={{ width: `${(o.co2_kg / mg) * 100}%` }} /></dd>
          </dl>
          <small>{o.bookable ? "Bookable · supplier quote" : "Planning estimate · not sold here"} — {o.basis}</small>
          {!!o.platforms?.length && <><div className="also">{o.bookable ? "Compare on" : "Book on"}</div><PlatformLinks links={o.platforms} /></>}
        </div>))}</div>
      {transport.overland_note && <p className="disclaimer">{transport.overland_note}.</p>}
      {transport.road?.data && <p className="disclaimer"><Evidence s={{ evidence: transport.road.status, source: `${transport.road.source}: ${transport.road.data.km} km, ${transport.road.data.drive_hours} h driving`, url: transport.road.url, fetched_at: transport.road.fetched_at }} /> CO₂e factors are approximate, after UK DESNZ conversion factors.</p>}

      <Rides legs={q.data.rides?.legs ?? []} note={q.data.rides?.note} />

      <Companions tripId={trip.id} city={route.to.city} />

      <h3 className="section-title">{t("why_price")}</h3>
      <ul className="story">{price_story.map((s: Story) => (
        <li key={s.key} className={s.direction}>
          <span className="arrow" aria-label={s.direction === "up" ? "pushes price up" : s.direction === "down" ? "pulls price down" : "neutral"}>{ARROW[s.direction]}</span>
          <div><b>{s.title}</b><p>{s.why}</p>{s.series && <Bars series={s.series} />}<Evidence s={s} /></div>
        </li>))}</ul>

      <h3 className="section-title">Live sky over {route.to.code}</h3>
      {sky.data ? (
        <div className="sky">
          <div className="sky-count"><b className="num">{sky.data.airborne}</b>aircraft airborne within {sky.data.radius_nm} nm right now{sky.data.on_ground ? ` · ${sky.data.on_ground} on the ground` : ""}</div>
          <table><thead><tr><th>Callsign</th><th>Type</th><th>Altitude</th><th>Speed</th></tr></thead>
            <tbody>{sky.data.sample.map((a: any, i: number) => <tr key={i}><td className="mono">{a.callsign ?? "—"}</td><td>{a.type ?? "—"}</td><td className="num">{a.altitude_ft.toLocaleString("en-IN")} ft</td><td className="num">{a.speed_kt ?? "—"} kt</td></tr>)}</tbody></table>
          <p className="disclaimer"><Evidence s={{ evidence: sky.status, source: sky.source, url: null, fetched_at: sky.fetched_at }} /> Refreshes every minute. Lowest aircraft first — those are landing or departing.</p>
        </div>
      ) : <div className="empty"><span className="serif">Sky feed unavailable.</span>{sky.error}</div>}
    </div>
  );
}
