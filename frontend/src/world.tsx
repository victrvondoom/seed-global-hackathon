import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, display, useAsync } from "./api";
import { usePrefs, PrefsBar } from "./prefs";

const REGIONS = ["All", "Africa", "Americas", "Asia", "Europe", "Oceania"];
const WMO: Record<number, string> = { 0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Fog", 51: "Drizzle", 53: "Drizzle", 55: "Drizzle",
  61: "Rain", 63: "Rain", 65: "Heavy rain", 71: "Snow", 73: "Snow", 75: "Heavy snow", 80: "Showers", 81: "Showers", 82: "Violent showers", 95: "Thunderstorm", 96: "Thunderstorm", 99: "Thunderstorm" };
const ago = (iso?: string) => (iso ? new Date(iso).toLocaleString(display.locale, { hour: "2-digit", minute: "2-digit", day: "numeric", month: "short" }) : "");

function Shell({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="page-plain">
      <header className="topbar"><Link to="/" className="brand">W<i>.</i></Link><span className="route"><span className="codes">{title}</span></span>
        <nav className="toplinks" style={{ marginInlineStart: "auto" }}><Link to="/world">World</Link><Link to="/rooms">Rooms</Link><PrefsBar /></nav></header>
      <main className="world-page">{children}</main>
    </div>
  );
}

function Src({ status, source, url, at }: { status: string; source: string; url?: string | null; at?: string }) {
  return <small className={`ev ev-${status}`}><b>{status.toUpperCase()}</b> {url ? <a href={url} target="_blank" rel="noopener noreferrer">{source}</a> : source}{at && ` · ${ago(at)}`}</small>;
}

export function World() {
  const r = useAsync(() => api("/countries"), []);
  const [q, setQ] = useState(""); const [region, setRegion] = useState("All"); const [alertsOnly, setAlertsOnly] = useState(false);
  const list = useMemo(() => (r.data?.countries ?? []).filter((c: any) =>
    (region === "All" || c.region === region) && (!alertsOnly || c.alerts) &&
    (!q || `${c.name} ${c.capital} ${c.airport} ${c.cca2} ${c.cca3}`.toLowerCase().includes(q.toLowerCase()))), [r.data, q, region, alertsOnly]);
  return (
    <Shell title="WORLD">
      <p className="panel-sub">All {r.data?.meta.count ?? 195} countries — {r.data?.meta.members ?? 193} UN members and 2 observer states — with live alerts, news, weather and entry links.</p>
      <div className="wtools">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search country, capital or airport code" aria-label="Search countries" />
        <div className="dayfilter">{REGIONS.map((x) => <button key={x} aria-pressed={region === x} onClick={() => setRegion(x)}>{x}</button>)}
          <button aria-pressed={alertsOnly} onClick={() => setAlertsOnly(!alertsOnly)}>⚠ With alerts</button></div>
      </div>
      {r.data && r.data.alerts_status === "unavailable" && <div className="notice-light">Disaster alerts are unavailable right now; country facts still load.</div>}
      <div className="cgrid">{list.map((c: any) => (
        <Link key={c.cca2} to={`/world/${c.cca2}`} className="ccard">
          <span className="flag" aria-hidden>{c.flag}</span>
          <span><b>{c.name}</b><small>{c.capital ?? "—"} · {c.airport}{c.un_status === "observer" ? " · UN observer" : ""}</small></span>
          {c.alerts > 0 && <span className="alertpill" title={`${c.alerts} GDACS alert(s)`}>⚠ {c.alerts}</span>}
        </Link>))}</div>
      {r.data && !list.length && <div className="empty">No country matches “{q}”.</div>}
      <p className="disclaimer">Country data © mledoze/countries contributors (ODbL) · airports: OurAirports (public domain).</p>
    </Shell>
  );
}

export function Country() {
  const { code } = useParams();
  const { passport } = usePrefs();
  const [origin, setOrigin] = useState(() => { try { return localStorage.getItem("waypoint.origin") ?? ""; } catch { return ""; } });
  const okOrigin = /^[A-Za-z]{3}$/.test(origin);
  const c = useAsync(() => api(`/countries/${code}?${new URLSearchParams({ ...(passport ? { passport } : {}), ...(okOrigin ? { origin } : {}) })}`), [code, passport, okOrigin ? origin : ""]);
  const n = useAsync(() => api(`/countries/${code}/news`), [code]);
  const [kind, setKind] = useState<"all" | "critical" | "positive" | "general">("all");
  // Wikipedia throttles bursts; when some days are missing, try once more after its cool-down.
  useEffect(() => { if (n.data?.status !== "partial" && n.data?.status !== "unavailable") return; const id = setTimeout(n.reload, 65_000); return () => clearTimeout(id); }, [n.data?.status]); // eslint-disable-line
  if (c.error) return <Shell title="COUNTRY"><div className="empty">{c.error}</div></Shell>;
  if (!c.data) return <Shell title="COUNTRY"><div className="loading">Loading live country data…</div></Shell>;
  const d = c.data, w = d.weather, items = (n.data?.items ?? []).filter((i: any) => kind === "all" || i.kind === kind);
  return (
    <Shell title={d.name.toUpperCase()}>
      <div className="chead">
        <span className="flag big" aria-hidden>{d.flag}</span>
        <div><h1>{d.name}</h1><p className="muted">{d.official} · {d.subregion ?? d.region} · capital {d.capital ?? "—"}{d.un_status === "observer" && " · UN observer state"}</p>
          <p className="muted">{d.languages.join(", ")} · {d.currencies.join(", ")}{d.landlocked ? " · landlocked" : ""}</p></div>
      </div>
      <div className="cgrid2">
        <section className="card-plain">
          <h3>About</h3>
          {d.summary.data ? <p>{d.summary.data.extract}</p> : <p className="muted">Summary unavailable.</p>}
          <Src status={d.summary.status} source="Wikipedia (CC BY-SA 4.0)" url={d.summary.data?.page} at={d.summary.fetched_at} />
        </section>
        <section className="card-plain">
          <h3>Right now at {d.airport.iata}</h3>
          {w.data ? <p className="wnow"><b>{Math.round(w.data.temp_c)}°C</b> {WMO[w.data.code] ?? ""} · wind {Math.round(w.data.wind_kmh)} km/h · {w.data.timezone}</p> : <p className="muted">Weather unavailable.</p>}
          <Src status={w.status} source="Open-Meteo" at={w.fetched_at} />
          <p><b>Gateway:</b> {d.airport.name} ({d.airport.iata}){d.airport.note && <><br /><small className="muted">{d.airport.note}</small></>}</p>
          <label className="origin">Fly from (airport code) <input value={origin} maxLength={3} onChange={(e) => { setOrigin(e.target.value.toUpperCase()); try { localStorage.setItem("waypoint.origin", e.target.value.toUpperCase()); } catch { /* ignore */ } }} placeholder="LHR" /></label>
          {!!d.flights.length && <div className="plinks">{d.flights.map((p: any) => <a key={p.name} className="plink" href={p.url} target="_blank" rel="noopener noreferrer"><b>{p.name} ↗</b><small>{origin} → {d.airport.iata}</small></a>)}</div>}
          {d.plannable && <Link className="btn small" to={`/?q=${encodeURIComponent(`4 days in ${d.capital ?? d.name}`)}`}>Plan a trip with Waypoint</Link>}
        </section>
      </div>

      <h3 className="section-title">Disaster alerts</h3>
      {d.alerts.items.length ? <div className="rides">{d.alerts.items.map((a: any) => (
        <div key={a.name + a.from} className={`ride alertcard ${a.alert.toLowerCase()}`}><div className="ride-head"><b>{a.type}: {a.name}</b><span className="best">{a.alert} alert</span></div>
          <small>{a.severity} · since {a.from?.slice(0, 10)}{a.current ? " · ongoing" : ""}</small>
          {a.report && <div><a href={a.report} target="_blank" rel="noopener noreferrer">GDACS report ↗</a></div>}</div>))}</div>
        : <p className="muted">{d.alerts.status === "unavailable" ? "Alert feed unavailable right now." : "No Orange or Red GDACS alerts in the last 30 days."}</p>}
      <Src status={d.alerts.status} source={d.alerts.source} url="https://www.gdacs.org/" />

      <h3 className="section-title">What's happening</h3>
      <div className="dayfilter">{(["all", "critical", "positive", "general"] as const).map((k) => (
        <button key={k} aria-pressed={kind === k} onClick={() => setKind(k)}>{k === "all" ? "All" : k}{n.data && k !== "all" ? ` (${n.data.counts[k]})` : ""}</button>))}</div>
      {!n.data ? <div className="loading">Reading the last 7 days of world news…</div> : items.length ? (
        <ul className="newslist">{items.map((i: any, idx: number) => (
          <li key={idx} className={i.kind}><span className="nk">{i.kind}</span><div>
            {i.topic && <small className="muted">{i.topic} · </small>}<small className="muted">{i.day} · {i.category}</small>
            <p>{i.text}</p>{i.sources.slice(0, 3).map((s: string) => <a key={s} href={s} target="_blank" rel="noopener noreferrer" className="srclink">{new URL(s).hostname.replace("www.", "")} ↗</a>)}</div></li>))}</ul>
      ) : <p className="muted">{n.data.status === "unavailable" ? "News feed unavailable right now." : `No ${kind === "all" ? "" : kind + " "}news about ${d.name} in the last ${n.data.days} days.`}</p>}
      {n.data?.status === "partial" && <div className="notice-light">Loaded {n.data.days_loaded} of {n.data.days} days — Wikipedia asked us to slow down. Retrying in about a minute.</div>}
      {n.data && <p className="disclaimer">From Wikipedia's Current events portal (CC BY-SA 4.0); “critical” and “positive” follow Wikipedia's own section headings. {n.data.pages[0] && <a href={n.data.pages[0]} target="_blank" rel="noopener noreferrer">Today's page ↗</a>}</p>}

      <h3 className="section-title">Money & entry</h3>
      <div className="cgrid2">
        <section className="card-plain"><h3>Exchange</h3>
          {Object.entries(d.fx.per_inr).length ? Object.entries(d.fx.per_inr).map(([cur, r]: any) => <p key={cur}>₹1 = {r.toFixed(4)} {cur} · 1 {cur} = ₹{(1 / r).toFixed(2)}</p>)
            : <p className="muted">{d.currencies.join(", ")} {d.fx.status === "unavailable" ? "— rates unavailable right now" : "isn't in the ECB reference set"}.</p>}
          <Src status={d.fx.status} source={d.fx.source} /></section>
        <section className="card-plain"><h3>Entry</h3>
          {d.entry.status === "needs_passport" ? <p className="muted">Choose your passport in the bar above.</p>
            : d.entry.status === "no_border" ? <p>{d.entry.message}.</p>
            : d.entry.sources ? <><p>{d.entry.message}</p><ul>{d.entry.sources.map((s: any) => <li key={s.url}><a href={s.url} target="_blank" rel="noopener noreferrer">{s.name} ↗</a> <small className="muted">{s.authority}</small></li>)}</ul></>
            : <p className="muted">{d.entry.message}</p>}
          <small className="muted">Waypoint links official sources and never decides visa rules.</small></section>
      </div>
    </Shell>
  );
}
