/**
 * Data charts drawn from real API output (Forge, booking curve, insights, A/B scenarios).
 * Palette validated with the dataviz validator (light surface): series A #2f47b8, series B #f36b21.
 * Rules: one y-axis per chart, thin marks, recessive solid grid, selective direct labels,
 * a hover tooltip on every plot, a data table behind every chart, the equation next to the numbers.
 */
import { useMemo, useRef, useState } from "react";

export const C = { a: "#2f47b8", b: "#f36b21", band: "rgba(243,107,33,.16)", grid: "#ebe8f1", ink: "#0b1650", ink2: "#4a5378", ink3: "#8088a8", good: "#138a4b" };
const fmtK = (v: number) => (Math.abs(v) >= 1000 ? `${(v / 1000).toFixed(v >= 10000 ? 0 : 1)}k` : `${Math.round(v)}`);
const pct = (v: number, d = 1) => `${(v * 100).toFixed(d)}%`;

function niceTicks(lo: number, hi: number, n = 5): number[] {
  const span = hi - lo || 1, step0 = span / n, mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= n) ?? step0;
  const out: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(10));
  return out;
}

/** Card chrome shared by every chart: kicker, headline, equation, plot, source, table toggle. */
export function ChartFrame({ kicker, title, accent, equation, note, table, children }: {
  kicker: string; title: string; accent?: string; equation?: React.ReactNode; note?: React.ReactNode;
  table?: { head: string[]; rows: (string | number)[][] }; children: React.ReactNode;
}) {
  const [show, setShow] = useState(false);
  return (
    <figure className="chartcard">
      <div className="ck">{kicker}</div>
      <figcaption className="ct">{title}{accent && <> <em>{accent}</em></>}</figcaption>
      {equation && <div className="ceq" aria-label="Equation">{equation}</div>}
      <div className="cplot">{children}</div>
      <div className="cfoot">{note && <small>{note}</small>}
        {table && <button className="linkish" onClick={() => setShow(!show)} aria-expanded={show}>{show ? "Hide data" : "Show data"}</button>}</div>
      {show && table && <table className="ctable"><thead><tr>{table.head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
        <tbody>{table.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody></table>}
    </figure>
  );
}

/** Nearest-x hover for line charts: crosshair + tooltip. Hit target is the whole plot. */
function useHover<T>(pts: T[], xOf: (p: T) => number) {
  const [i, setI] = useState<number | null>(null);
  const ref = useRef<SVGSVGElement>(null);
  const onMove = (e: React.MouseEvent) => {
    const svg = ref.current; if (!svg || !pts.length) return;
    const r = svg.getBoundingClientRect(), vb = svg.viewBox.baseVal, x = ((e.clientX - r.left) / r.width) * vb.width;
    let best = 0;
    pts.forEach((p, k) => { if (Math.abs(xOf(p) - x) < Math.abs(xOf(pts[best]) - x)) best = k; });
    setI(best);
  };
  return { i, ref, bind: { onMouseMove: onMove, onMouseLeave: () => setI(null) } };
}

function Tip({ x, y, w, children }: { x: number; y: number; w: number; children: React.ReactNode }) {
  const left = x > w * 0.62;
  return <foreignObject x={left ? x - 190 : x + 12} y={Math.max(4, y - 30)} width={178} height={64} pointerEvents="none">
    <div className="ctip">{children}</div></foreignObject>;
}

/* ---------- 1. Inflation Forge ---------- */
export function ForgeChart({ series, growthPct, signal, basis }: { series: any[]; growthPct: number; signal: any; basis: string }) {
  const W = 760, H = 330, L = 54, R = 24, T = 24, B = 40;
  const all = series.flatMap((p) => [p.p50, p.p10 ?? p.p50, p.p90 ?? p.p50]);
  const ticks = niceTicks(Math.min(...all) * 0.92, Math.max(...all) * 1.04);
  const y0 = ticks[0], y1 = ticks[ticks.length - 1];
  const PAD = 26;  // keep end points (and their labels) clear of the y-axis tick labels
  const x = (i: number) => L + PAD + (i * (W - L - R - 2 * PAD)) / (series.length - 1), y = (v: number) => T + (1 - (v - y0) / (y1 - y0)) * (H - T - B);
  const hist = series.map((p, i) => ({ ...p, i })).filter((p) => p.kind === "history");
  const fc = series.map((p, i) => ({ ...p, i })).filter((p) => p.kind !== "history");
  const today = hist[hist.length - 1];
  const fcLine = [today, ...fc];
  const band = [...fcLine.map((p) => `${x(p.i)},${y(p.p90 ?? p.p50)}`), ...[...fcLine].reverse().map((p) => `${x(p.i)},${y(p.p10 ?? p.p50)}`)].join(" ");
  const minH = hist.reduce((a, b) => (b.p50 < a.p50 ? b : a));
  const labelled = new Set([hist[0].i, minH.i, today.i, fc[fc.length - 1].i]);
  const hv = useHover(series.map((p, i) => ({ ...p, i })), (p) => x(p.i));
  const hp = hv.i !== null ? series[hv.i] : null;
  return (
    <ChartFrame kicker="Inflation Forge · this trip · ₹ per trip" title="Know when" accent="to book."
      equation={<>P̂(h) = B · (1 + g)<sup>h</sup> · e<sup>±1.2816 · σ√h</sup> <span>g = {growthPct.toFixed(2)}%/yr · σ = 6%/yr · 90% band</span></>}
      note={<>History rescales today's quote by a travel price index; forecasts are ranges, not quotes. Basis: {basis}.</>}
      table={{ head: ["Year", "Kind", "P10", "P50", "P90"], rows: series.map((p) => [p.year, p.kind, p.p10 ?? "—", p.p50, p.p90 ?? "—"]) }}>
      <svg ref={hv.ref} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Trip cost ${series[0].year}–${series[series.length - 1].year}; forecast ${fc[fc.length - 1].p50} in ${fc[fc.length - 1].year}`} {...hv.bind}>
        {ticks.map((t) => <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke={C.grid} /><text x={L - 10} y={y(t) + 4} textAnchor="end" className="cax">{fmtK(t)}</text></g>)}
        <polygon points={band} fill={C.band} />
        <line x1={x(today.i)} x2={x(today.i)} y1={T - 8} y2={H - B} stroke={C.ink3} strokeWidth={1} />
        <text x={x(today.i) + 6} y={T} className="cax strong">TODAY</text>
        <polyline points={hist.map((p) => `${x(p.i)},${y(p.p50)}`).join(" ")} fill="none" stroke={C.a} strokeWidth={2.5} strokeLinejoin="round" />
        <polyline points={fcLine.map((p) => `${x(p.i)},${y(p.p50)}`).join(" ")} fill="none" stroke={C.b} strokeWidth={2.5} strokeLinejoin="round" />
        {series.map((p, i) => <g key={p.year}>
          <circle cx={x(i)} cy={y(p.p50)} r={5} fill="#fff" stroke={p.kind === "history" ? C.a : C.b} strokeWidth={2.5} />
          {labelled.has(i) && <text x={x(i)} y={y(p.p50) - 12} textAnchor="middle" className="clab" fill={p.kind === "history" ? C.ink : C.b}>{fmtK(p.p50)}</text>}
          <text x={x(i)} y={H - 14} textAnchor="middle" className="cax" fill={p.kind === "history" ? C.ink3 : C.b}>{p.year}</text>
        </g>)}
        {minH.i !== hist[0].i && <text x={x(minH.i)} y={y(minH.p50) + 22} textAnchor="middle" className="cax">low point</text>}
        {hp && <><line x1={x(hv.i!)} x2={x(hv.i!)} y1={T} y2={H - B} stroke={C.ink} strokeOpacity={0.25} />
          <Tip x={x(hv.i!)} y={y(hp.p50)} w={W}><b>{hp.year} · {hp.kind}</b><br />₹{hp.p50.toLocaleString("en-IN")}{hp.p10 && <> <small>(₹{fmtK(hp.p10)}–{fmtK(hp.p90)})</small></>}</Tip></>}
      </svg>
      <div className="clegend"><span><i style={{ background: C.a }} />history</span><span><i style={{ background: C.b }} />forecast P50</span><span><i style={{ background: C.band }} />90% range</span>
        <span className={`csignal ${signal.code}`}>{signal.headline} · buffer ₹{(signal.buffer.amount_minor / 100).toLocaleString("en-IN")}</span></div>
    </ChartFrame>
  );
}

/* ---------- 2. Booking curve ---------- */
export function BookingCurve({ curve, daysOut }: { curve: { days_before: number; index: number }[]; daysOut: number }) {
  const W = 760, H = 260, L = 54, R = 24, T = 20, B = 40;
  const xs = curve.map((c) => c.days_before), maxD = Math.max(...xs);
  const ticks = niceTicks(Math.min(...curve.map((c) => c.index)) - 4, Math.max(...curve.map((c) => c.index)) + 4, 4);
  const y0 = ticks[0], y1 = ticks[ticks.length - 1];
  const PAD = 18;
  const x = (d: number) => L + PAD + (1 - d / maxD) * (W - L - R - 2 * PAD), y = (v: number) => T + (1 - (v - y0) / (y1 - y0)) * (H - T - B);
  const low = curve.reduce((a, b) => (b.index < a.index ? b : a));
  const hv = useHover(curve, (c) => x(c.days_before));
  const hp = hv.i !== null ? curve[hv.i] : null;
  return (
    <ChartFrame kicker="Booking curve · fare index, today = 100" title="Fares rise" accent="as departure nears."
      equation={<>index(d) = 100 · f(d) / f(d<sub>today</sub>) <span>f = piecewise-linear lead-time factor · cheapest near d = {low.days_before}</span></>}
      note="Lead-time factor from the supplier simulator; only fares follow it, stays do not."
      table={{ head: ["Days before departure", "Index"], rows: curve.map((c) => [c.days_before, c.index]) }}>
      <svg ref={hv.ref} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Fare index from ${maxD} days out to departure; lowest ${low.index} at ${low.days_before} days`} {...hv.bind}>
        {ticks.map((t) => <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke={C.grid} /><text x={L - 10} y={y(t) + 4} textAnchor="end" className="cax">{t}</text></g>)}
        {niceTicks(0, maxD, 6).map((d) => <text key={d} x={x(d)} y={H - 14} textAnchor="middle" className="cax">{d}d</text>)}
        <polyline points={curve.map((c) => `${x(c.days_before)},${y(c.index)}`).join(" ")} fill="none" stroke={C.b} strokeWidth={2.5} strokeLinejoin="round" />
        <line x1={x(daysOut)} x2={x(daysOut)} y1={T} y2={H - B} stroke={C.ink3} />
        <text x={x(daysOut) + 6} y={T + 10} className="cax strong">YOU · {daysOut}d</text>
        <circle cx={x(low.days_before)} cy={y(low.index)} r={5} fill="#fff" stroke={C.a} strokeWidth={2.5} />
        <text x={x(low.days_before) + 10} y={y(low.index) - 12} className="clab" fill={C.a}>cheapest · index {low.index}</text>
        {hp && <><line x1={x(hp.days_before)} x2={x(hp.days_before)} y1={T} y2={H - B} stroke={C.ink} strokeOpacity={0.25} />
          <Tip x={x(hp.days_before)} y={y(hp.index)} w={W}><b>{hp.days_before} days before</b><br />fare index {hp.index}</Tip></>}
      </svg>
    </ChartFrame>
  );
}

/* ---------- 3. Transport: small multiples, one axis each ---------- */
export function TransportBars({ options }: { options: any[] }) {
  const metrics = [
    { k: "cost", label: "Cost (return, all travellers)", v: (o: any) => o.cost.amount_minor / 100, f: (v: number) => `₹${Math.round(v).toLocaleString("en-IN")}` },
    { k: "time", label: "Door to door (hours)", v: (o: any) => o.door_to_door_h, f: (v: number) => `${v} h` },
    { k: "co2", label: "CO₂e (kg)", v: (o: any) => o.co2_kg, f: (v: number) => `${v} kg` },
  ];
  const [hover, setHover] = useState<string | null>(null);
  return (
    <ChartFrame kicker="Ways to get there · same trip" title="Cost, time and carbon," accent="side by side."
      equation={<>cost = rate<sub>₹/km</sub> · road km · travellers · 2 <span>CO₂e = factor<sub>kg/pkm</sub> · km · travellers · 2</span></>}
      note="Flight = bookable supplier quote. Bus, train, cab = planning estimates on real OSRM road distance."
      table={{ head: ["Mode", "Bookable", "Cost ₹", "Hours", "CO₂e kg"], rows: options.map((o) => [o.label, o.bookable ? "yes" : "estimate", Math.round(o.cost.amount_minor / 100), o.door_to_door_h, o.co2_kg]) }}>
      <div className="smallmult">{metrics.map((m) => {
        const max = Math.max(...options.map(m.v)), W = 240, rowH = 34;
        return (
          <div key={m.k}><div className="smh">{m.label}</div>
            <svg viewBox={`0 0 ${W} ${options.length * rowH + 4}`} role="img" aria-label={m.label}>
              {options.map((o, i) => {
                const w = Math.max(3, (m.v(o) / max) * (W - 92));
                const best = o.best?.some((b: string) => ({ cost: "cheapest", time: "fastest", co2: "greenest" } as any)[m.k] === b);
                return <g key={o.mode} onMouseEnter={() => setHover(o.mode)} onMouseLeave={() => setHover(null)} opacity={hover && hover !== o.mode ? 0.45 : 1}>
                  <rect x={0} y={i * rowH} width={W} height={rowH} fill="transparent" />
                  <text x={0} y={i * rowH + 13} className="cax">{o.label}</text>
                  <rect x={0} y={i * rowH + 18} width={w} height={10} rx={4} fill={o.bookable ? C.b : C.a} />
                  <text x={w + 6} y={i * rowH + 27} className="clab" fill={C.ink}>{m.f(m.v(o))}{best ? " ★" : ""}</text>
                </g>;
              })}
            </svg></div>
        );
      })}</div>
      <div className="clegend"><span><i style={{ background: C.b }} />bookable quote</span><span><i style={{ background: C.a }} />planning estimate</span><span>★ best on that measure</span></div>
    </ChartFrame>
  );
}

/* ---------- 4. A/B scenario: rate ± 95% CI per arm ---------- */
export function ABScenarioCard({ s }: { s: any }) {
  const W = 520, H = 150, L = 92, R = 58;  // R leaves room for the value label after the interval
  const lo = Math.min(...s.arms.map((a: any) => a.ci95[0])), hi = Math.max(...s.arms.map((a: any) => a.ci95[1]));
  const ticks = niceTicks(Math.max(0, lo - 0.01), Math.min(1, hi + 0.01), 4);
  const d0 = Math.min(ticks[0], lo), d1 = Math.max(ticks[ticks.length - 1], hi);
  const x = (v: number) => L + ((v - d0) / (d1 - d0)) * (W - L - R);
  const [hv, setHv] = useState<number | null>(null);
  const tone = s.verdict.startsWith("significant win") ? "good" : s.verdict.startsWith("untrust") ? "bad" : s.verdict.startsWith("not enough") ? "warn" : "neutral";
  return (
    <ChartFrame kicker={`A/B scenario · ${s.key}`} title={s.title}
      equation={s.key === "srm"
        ? <>χ² = Σ (O − E)² / E <span>p = {s.srm_p.toExponential(1)} · expected 50/50</span></>
        : <>z = (p̂₂ − p̂₁) / √(<var className="ovl">p</var>(1 − <var className="ovl">p</var>)(1/n₁ + 1/n₂)) <span>p = {s.p_value.toFixed(4)}</span></>}
      note={<>Seeded simulation through the app's own statistics · plan: {s.needed_per_arm.toLocaleString("en-IN")} users/arm for a 5-pt lift</>}
      table={{ head: ["Arm", "Users", "Converted", "Rate", "95% CI", "True rate"], rows: s.arms.map((a: any) => [a.variant, a.users, a.conversions, pct(a.rate), `${pct(a.ci95[0])}–${pct(a.ci95[1])}`, pct(a.true_rate, 0)]) }}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={s.arms.map((a: any) => `${a.variant} ${pct(a.rate)}`).join(", ")}>
        {ticks.map((t) => <g key={t}><line x1={x(t)} x2={x(t)} y1={12} y2={H - 28} stroke={C.grid} /><text x={x(t)} y={H - 10} textAnchor="middle" className="cax">{pct(t, 0)}</text></g>)}
        {s.arms.map((a: any, i: number) => {
          const cy = 34 + i * 48, col = i ? C.b : C.a;
          return <g key={a.variant} onMouseEnter={() => setHv(i)} onMouseLeave={() => setHv(null)}>
            <rect x={0} y={cy - 22} width={W} height={44} fill="transparent" />
            <text x={0} y={cy + 4} className="clab" fill={C.ink}>{a.variant}</text>
            <text x={0} y={cy + 18} className="cax">n = {a.users.toLocaleString("en-IN")}</text>
            <line x1={x(a.ci95[0])} x2={x(a.ci95[1])} y1={cy} y2={cy} stroke={col} strokeWidth={6} strokeLinecap="round" strokeOpacity={0.28} />
            <line x1={x(a.true_rate)} x2={x(a.true_rate)} y1={cy - 11} y2={cy + 11} stroke={C.ink3} strokeWidth={1.5} />
            <circle cx={x(a.rate)} cy={cy} r={6.5} fill={col} stroke="#fff" strokeWidth={2} />
            <text x={x(a.ci95[1]) + 8} y={cy + 4} className="clab" fill={C.ink}>{pct(a.rate)}</text>
            {hv === i && <Tip x={x(a.rate)} y={cy} w={W}><b>{a.variant}</b><br />{a.conversions}/{a.users} · CI {pct(a.ci95[0])}–{pct(a.ci95[1])}</Tip>}
          </g>;
        })}
      </svg>
      <div className="clegend"><span><i style={{ background: C.a }} />control</span><span><i style={{ background: C.b }} />treatment</span><span>│ true rate</span>
        <span className={`cverdict ${tone}`}>{s.verdict}{s.lift_abs != null && s.key !== "srm" ? ` · ${s.lift_abs >= 0 ? "+" : ""}${(s.lift_abs * 100).toFixed(1)} pts` : ""}</span></div>
    </ChartFrame>
  );
}

/* ---------- 5. Peeking: line + bars ---------- */
export function PeekingChart({ pk }: { pk: any }) {
  const W = 520, H = 250, L = 46, R = 20, T = 18, B = 38;
  const pts = pk.cumulative_false_positive as { users_per_arm: number; rate: number }[];
  const maxN = pts[pts.length - 1].users_per_arm, yMax = Math.max(0.3, Math.ceil(pts[pts.length - 1].rate * 10) / 10);
  const ticks = niceTicks(0, yMax, 3);
  const x = (n: number) => L + (n / maxN) * (W - L - R), y = (v: number) => T + (1 - v / ticks[ticks.length - 1]) * (H - T - B);
  const hv = useHover(pts, (p) => x(p.users_per_arm));
  const hp = hv.i !== null ? pts[hv.i] : null;
  return (
    <ChartFrame kicker={`Peeking · ${pk.simulations.toLocaleString("en-IN")} simulated A/A tests`} title="Stopping early" accent="invents winners."
      equation={<>P(any p &lt; α over k looks) ≫ α <span>α = 5% · look every {pk.block} users/arm</span></>}
      note="Every test here has no real difference. Waypoint withholds a verdict until the planned sample is reached."
      table={{ head: ["Users per arm", "Share wrongly 'significant' so far"], rows: pts.map((p) => [p.users_per_arm, pct(p.rate)]) }}>
      <svg ref={hv.ref} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`False positives reach ${pct(pts[pts.length - 1].rate)} with peeking vs ${pct(pk.fixed_horizon_false_positive)} checking once`} {...hv.bind}>
        {ticks.map((t) => <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke={C.grid} /><text x={L - 8} y={y(t) + 4} textAnchor="end" className="cax">{pct(t, 0)}</text></g>)}
        {niceTicks(0, maxN, 4).map((n) => <text key={n} x={x(n)} y={H - 14} textAnchor="middle" className="cax">{fmtK(n)}</text>)}
        <line x1={L} x2={W - R} y1={y(pk.alpha)} y2={y(pk.alpha)} stroke={C.ink3} strokeWidth={1.2} />
        <text x={W - R} y={y(pk.alpha) - 6} textAnchor="end" className="cax strong">α = 5% promised</text>
        <polyline points={pts.map((p) => `${x(p.users_per_arm)},${y(p.rate)}`).join(" ")} fill="none" stroke={C.b} strokeWidth={2.5} strokeLinejoin="round" />
        <circle cx={x(maxN)} cy={y(pts[pts.length - 1].rate)} r={5} fill="#fff" stroke={C.b} strokeWidth={2.5} />
        <text x={x(maxN) - 8} y={y(pts[pts.length - 1].rate) - 10} textAnchor="end" className="clab" fill={C.b}>{pct(pts[pts.length - 1].rate)} with peeking</text>
        {hp && <><line x1={x(hp.users_per_arm)} x2={x(hp.users_per_arm)} y1={T} y2={H - B} stroke={C.ink} strokeOpacity={0.25} />
          <Tip x={x(hp.users_per_arm)} y={y(hp.rate)} w={W}><b>after {hp.users_per_arm} users/arm</b><br />{pct(hp.rate)} already “won”</Tip></>}
      </svg>
      <BarPair items={[{ label: "Check once at the planned size", v: pk.fixed_horizon_false_positive, col: C.a }, { label: `Peek ${pk.looks}× and stop at first “win”`, v: pts[pts.length - 1].rate, col: C.b }]} />
    </ChartFrame>
  );
}

function BarPair({ items }: { items: { label: string; v: number; col: string }[] }) {
  const max = Math.max(...items.map((i) => i.v)), W = 480;
  return (
    <svg viewBox={`0 0 ${W} ${items.length * 40}`} role="img" aria-label="False positive rate by method" className="barpair">
      {items.map((it, i) => <g key={it.label}>
        <text x={0} y={i * 40 + 13} className="cax">{it.label}</text>
        <rect x={0} y={i * 40 + 19} width={Math.max(4, (it.v / max) * (W - 70))} height={12} rx={4} fill={it.col} />
        <text x={(it.v / max) * (W - 70) + 8} y={i * 40 + 30} className="clab" fill={C.ink}>{pct(it.v)}</text>
      </g>)}
    </svg>
  );
}

/* ---------- 6. Power curve ---------- */
export function PowerCurve({ power, baseline }: { power: { mde: number; users_per_arm: number }[]; baseline: number }) {
  const W = 520, H = 250, L = 56, R = 20, T = 18, B = 38;
  const ticks = niceTicks(0, Math.max(...power.map((p) => p.users_per_arm)), 4);
  const mx = power.map((p) => p.mde), x = (m: number) => L + ((m - mx[0]) / (mx[mx.length - 1] - mx[0])) * (W - L - R);
  const y = (n: number) => T + (1 - n / ticks[ticks.length - 1]) * (H - T - B);
  const mark = power.find((p) => Math.abs(p.mde - 0.05) < 1e-9);
  const hv = useHover(power, (p) => x(p.mde));
  const hp = hv.i !== null ? power[hv.i] : null;
  const path = useMemo(() => power.map((p) => `${x(p.mde)},${y(p.users_per_arm)}`).join(" "), [power]); // eslint-disable-line
  return (
    <ChartFrame kicker={`Sample size · baseline ${pct(baseline, 0)} · significance 5% · power 80%`} title="Small lifts" accent="need big samples."
      equation={<>n = (z<sub>α/2</sub>√(2<var className="ovl">p</var>(1−<var className="ovl">p</var>)) + z<sub>β</sub>√(p₁(1−p₁)+p₂(1−p₂)))² / δ² <span><var className="ovl">p</var> = (p₁+p₂)/2 · δ = p₂ − p₁</span></>}
      note="Exactly what the app uses to decide when a verdict is allowed."
      table={{ head: ["Lift to detect", "Users per arm"], rows: power.map((p) => [`+${(p.mde * 100).toFixed(0)} pts`, p.users_per_arm]) }}>
      <svg ref={hv.ref} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Users per arm from ${power[0].users_per_arm} at +${power[0].mde * 100} points to ${power[power.length - 1].users_per_arm}`} {...hv.bind}>
        {ticks.map((t) => <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke={C.grid} /><text x={L - 8} y={y(t) + 4} textAnchor="end" className="cax">{fmtK(t)}</text></g>)}
        {power.map((p) => <text key={p.mde} x={x(p.mde)} y={H - 14} textAnchor="middle" className="cax">+{(p.mde * 100).toFixed(0)}</text>)}
        <polyline points={path} fill="none" stroke={C.a} strokeWidth={2.5} strokeLinejoin="round" />
        {mark && <><circle cx={x(mark.mde)} cy={y(mark.users_per_arm)} r={6} fill={C.b} stroke="#fff" strokeWidth={2} />
          <text x={x(mark.mde) + 10} y={y(mark.users_per_arm) - 10} className="clab" fill={C.ink}>{mark.users_per_arm.toLocaleString("en-IN")} users/arm for +5 pts</text></>}
        {hp && <><line x1={x(hp.mde)} x2={x(hp.mde)} y1={T} y2={H - B} stroke={C.ink} strokeOpacity={0.25} />
          <Tip x={x(hp.mde)} y={y(hp.users_per_arm)} w={W}><b>+{(hp.mde * 100).toFixed(0)} pts lift</b><br />{hp.users_per_arm.toLocaleString("en-IN")} users per arm</Tip></>}
      </svg>
    </ChartFrame>
  );
}
