import { useEffect, useRef, useState } from "react";
import { geoDistance, geoEquirectangular, geoInterpolate, geoOrthographic, geoPath } from "d3-geo";
import { feature } from "topojson-client";
import land110 from "world-atlas/land-110m.json";

export type GlobeDest = { code: string; city: string; lat: number; lng: number; tagline?: string; climate_now?: { high_c: number; rain_mm: number } };
type Pt = [number, number];

const ORANGE = "#ff6a1a";
const HUB = { city: "India", lat: 22.5, lng: 78.9 };

/** Land dots, built once: rasterise land to an equirectangular bitmap, then sample an equal-area grid. */
let dotsCache: Pt[] | null = null;
function landDots(): Pt[] {
  if (dotsCache) return dotsCache;
  const W = 720, H = 360, c = document.createElement("canvas");
  c.width = W; c.height = H;
  const ctx = c.getContext("2d", { willReadFrequently: true })!;
  const land = feature(land110 as any, (land110 as any).objects.land);
  ctx.fillStyle = "#000"; ctx.beginPath();
  geoPath(geoEquirectangular().fitSize([W, H], { type: "Sphere" }), ctx)(land as any); ctx.fill();
  const px = ctx.getImageData(0, 0, W, H).data, out: Pt[] = [], step = 1.35;
  for (let lat = -58; lat <= 82; lat += step) {
    const dLng = step / Math.max(0.2, Math.cos((lat * Math.PI) / 180)); // keep spacing even toward the poles
    for (let lng = -180; lng < 180; lng += dLng) {
      const x = Math.floor(((lng + 180) / 360) * W), y = Math.floor(((90 - lat) / 180) * H);
      if (px[(y * W + x) * 4 + 3] > 128) out.push([lng, lat]);
    }
  }
  return (dotsCache = out);
}

const reduceMotion = () => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;

export function LiveGlobe({ dests, onPick }: { dests: GlobeDest[]; onPick?: (d: GlobeDest) => void }) {
  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [hover, setHover] = useState<GlobeDest | null>(null);
  const state = useRef({ rot: [-HUB.lng, -HUB.lat + 6] as Pt, drag: null as null | { x: number; y: number; rot: Pt }, hover: null as GlobeDest | null, pins: [] as { d: GlobeDest; x: number; y: number }[], idleAt: 0 });
  const destsRef = useRef(dests);
  destsRef.current = dests;

  useEffect(() => {
    const cv = canvas.current!, ctx = cv.getContext("2d")!, s = state.current, dots = landDots();
    const proj = geoOrthographic().clipAngle(90);
    let raf = 0, size = 0, dpr = 1, last = performance.now(), visible = true;

    const resize = () => {
      size = wrap.current!.clientWidth; dpr = Math.min(2, window.devicePixelRatio || 1);
      cv.width = size * dpr; cv.height = size * dpr; cv.style.height = `${size}px`;
    };
    resize();
    const ro = new ResizeObserver(resize); ro.observe(wrap.current!);
    const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; }); io.observe(cv);

    const pill = (text: string, x: number, y: number, hub: boolean, placed: number[][]) => {
      ctx.font = `600 ${hub ? 12.5 : 12}px "Instrument Sans", system-ui, sans-serif`;
      const w = ctx.measureText(text).width + 18, h = 22, bx = x - w / 2, by = y - h - 12;
      if (!hub && placed.some(([a, b, c, d]) => bx < c && bx + w > a && by < d && by + h > b)) return; // avoid label pile-ups
      placed.push([bx, by, bx + w, by + h]);
      ctx.beginPath(); ctx.roundRect(bx, by, w, h, 11);
      ctx.fillStyle = hub ? ORANGE : "rgba(14,10,8,.92)"; ctx.fill();
      ctx.lineWidth = 1; ctx.strokeStyle = hub ? "rgba(255,255,255,.25)" : "rgba(255,106,26,.55)"; ctx.stroke();
      ctx.fillStyle = hub ? "#2a0d00" : "#fff"; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(text, x, by + h / 2 + 0.5);
    };

    const frame = (now: number) => {
      raf = requestAnimationFrame(frame);
      const dt = Math.min(50, now - last); last = now;
      if (!visible || !size) return;
      const idle = !s.drag && !s.hover && now > s.idleAt;
      if (idle && !reduceMotion()) {
        // Sway around the hub instead of spinning away: every route stays in view, yet the globe never sits still.
        const target: Pt = [-HUB.lng + 28 * Math.sin(now / 9000), -HUB.lat + 6 + 5 * Math.sin(now / 13000)];
        const k = 1 - Math.exp(-dt / 900);
        s.rot = [s.rot[0] + (target[0] - s.rot[0]) * k, s.rot[1] + (target[1] - s.rot[1]) * k];
      }
      const r = size * 0.42, cx = size / 2, cy = size / 2;
      proj.scale(r).translate([cx, cy]).rotate([s.rot[0], s.rot[1], 0]);
      const centre: Pt = [-s.rot[0], -s.rot[1]];
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, size, size);

      // atmosphere + sphere
      const glow = ctx.createRadialGradient(cx, cy, r * 0.9, cx, cy, r * 1.18);
      glow.addColorStop(0, "rgba(90,120,255,.22)"); glow.addColorStop(1, "rgba(90,120,255,0)");
      ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(cx, cy, r * 1.18, 0, Math.PI * 2); ctx.fill();
      const body = ctx.createRadialGradient(cx - r * 0.35, cy - r * 0.4, r * 0.1, cx, cy, r);
      body.addColorStop(0, "#141a2e"); body.addColorStop(1, "#030307");
      ctx.fillStyle = body; ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.fill();

      // land dots, dimmer toward the limb for depth
      for (const p of dots) {
        const d = geoDistance(p, centre);
        if (d > Math.PI / 2) continue;
        const xy = proj(p)!, depth = Math.cos(d);
        ctx.fillStyle = `rgba(200,215,255,${0.18 + depth * 0.62})`;
        ctx.fillRect(xy[0] - 0.75, xy[1] - 0.75, 1.5, 1.5);
      }

      // arcs: great circles lifted off the surface, with a travelling spark
      const hub: Pt = [HUB.lng, HUB.lat], hubXY = proj(hub), hubVis = geoDistance(hub, centre) < Math.PI / 2;
      const lift = (p: Pt, h: number): Pt | null => {
        const xy = proj(p); if (!xy) return null;
        return [cx + (xy[0] - cx) * (1 + h), cy + (xy[1] - cy) * (1 + h)];
      };
      s.pins = [];
      const list = destsRef.current;
      list.forEach((dst, i) => {
        const to: Pt = [dst.lng, dst.lat], interp = geoInterpolate(hub, to), span = geoDistance(hub, to);
        const H = Math.min(0.3, 0.06 + span * 0.35), N = 40;
        const pts: (Pt | null)[] = [];
        for (let k = 0; k <= N; k++) {
          const t = k / N, p = interp(t) as Pt;
          pts.push(geoDistance(p, centre) < Math.PI / 2 + 0.08 ? lift(p, H * Math.sin(Math.PI * t)) : null);
        }
        const hot = s.hover?.code === dst.code;
        ctx.lineWidth = hot ? 2.2 : 1.3; ctx.strokeStyle = hot ? ORANGE : "rgba(255,106,26,.75)";
        ctx.beginPath(); let pen = false;
        for (const q of pts) { if (!q) { pen = false; continue; } pen ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1]); pen = true; }
        ctx.stroke();
        const t = ((now / 2600) + i * 0.137) % 1, q = pts[Math.round(t * N)];
        if (q) { ctx.fillStyle = "#ffd2b8"; ctx.beginPath(); ctx.arc(q[0], q[1], hot ? 2.6 : 1.8, 0, Math.PI * 2); ctx.fill(); }
        if (geoDistance(to, centre) < Math.PI / 2) {
          const xy = proj(to)!; s.pins.push({ d: dst, x: xy[0], y: xy[1] });
          ctx.fillStyle = ORANGE; ctx.beginPath(); ctx.arc(xy[0], xy[1], hot ? 6 : 4.5, 0, Math.PI * 2); ctx.fill();
        }
      });
      if (hubVis && hubXY) {
        const pulse = (now / 1400) % 1;
        ctx.strokeStyle = `rgba(255,106,26,${1 - pulse})`; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(hubXY[0], hubXY[1], 9 + pulse * 18, 0, Math.PI * 2); ctx.stroke();
        ctx.fillStyle = ORANGE; ctx.beginPath(); ctx.arc(hubXY[0], hubXY[1], 9, 0, Math.PI * 2); ctx.fill();
      }
      const placed: number[][] = [];
      if (hubVis && hubXY) pill(HUB.city, hubXY[0], hubXY[1] - 4, true, placed);
      const order = [...s.pins].sort((a, b) => (a.d.code === s.hover?.code ? -1 : b.d.code === s.hover?.code ? 1 : 0));
      for (const p of order) {
        const c = p.d.climate_now, label = p.d.code === s.hover?.code && c ? `${p.d.city} · ${c.high_c}°C` : p.d.city;
        pill(label, p.x, p.y, false, placed);
      }
    };
    raf = requestAnimationFrame(frame);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); io.disconnect(); };
  }, []);

  const pick = (e: React.PointerEvent) => {
    const b = canvas.current!.getBoundingClientRect(), x = e.clientX - b.left, y = e.clientY - b.top;
    let best: GlobeDest | null = null, bd = 14 * 14;
    for (const p of state.current.pins) { const d = (p.x - x) ** 2 + (p.y - y) ** 2; if (d < bd) { bd = d; best = p.d; } }
    return best;
  };
  const s = state.current;
  return (
    <div className="globe-wrap live-globe" ref={wrap}>
      <canvas ref={canvas} role="img" aria-label="Rotating globe with routes from India to Waypoint destinations. Drag to spin; select a pin to plan a trip."
        style={{ cursor: hover ? "pointer" : s.drag ? "grabbing" : "grab" }}
        onPointerDown={(e) => { (e.target as HTMLElement).setPointerCapture(e.pointerId); s.drag = { x: e.clientX, y: e.clientY, rot: [...s.rot] as Pt }; }}
        onPointerMove={(e) => {
          if (s.drag) {
            s.rot = [s.drag.rot[0] + (e.clientX - s.drag.x) * 0.35, Math.max(-60, Math.min(60, s.drag.rot[1] - (e.clientY - s.drag.y) * 0.35))];
          } else { const h = pick(e); s.hover = h; setHover(h); }
        }}
        onPointerUp={(e) => {
          const moved = s.drag && Math.hypot(e.clientX - s.drag.x, e.clientY - s.drag.y) > 4;
          s.drag = null; s.idleAt = performance.now() + 2500;
          if (!moved) { const h = pick(e); if (h) onPick?.(h); }
        }}
        onPointerLeave={() => { s.hover = null; setHover(null); }} />
      {hover && <div className="globe-tip">{hover.tagline ?? hover.city}<small>Click to plan {hover.city}</small></div>}
      <ul className="sr">{dests.map((d) => <li key={d.code}><button onClick={() => onPick?.(d)}>Plan a trip to {d.city}</button></li>)}</ul>
    </div>
  );
}
