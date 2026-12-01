import { useEffect } from "react";
import { api, fmt, useAsync } from "./api";
import type { Trip } from "./api";

type Story = { key: string; direction: "up" | "down" | "neutral"; title: string; why: string; evidence: string; source: string; url?: string; fetched_at?: string; series?: { year: number; pct: number }[] };
type Opt = { mode: string; label: string; bookable: boolean; evidence: string; cost: { amount_minor: number; currency: string }; door_to_door_h: number; co2_kg: number; basis: string; best?: string[] };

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

      <h3 className="section-title">How to get there</h3>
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
        </div>))}</div>
      {transport.overland_note && <p className="disclaimer">{transport.overland_note}.</p>}
      {transport.road?.data && <p className="disclaimer"><Evidence s={{ evidence: transport.road.status, source: `${transport.road.source}: ${transport.road.data.km} km, ${transport.road.data.drive_hours} h driving`, url: transport.road.url, fetched_at: transport.road.fetched_at }} /> CO₂e factors are approximate, after UK DESNZ conversion factors.</p>}

      <h3 className="section-title">Why this price — and why it moves</h3>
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
