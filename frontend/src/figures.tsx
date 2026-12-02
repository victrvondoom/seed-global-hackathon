import { useParams } from "react-router-dom";
import { api, ensureSession, useAsync } from "./api";
import { ABScenarioCard, BookingCurve, ForgeChart, PeekingChart, PowerCurve, TransportBars } from "./charts";

/** Every chart for one real trip, at a fixed width — the README images are screenshots of this page. */
export function Figures() {
  const { tripId } = useParams();
  const forge = useAsync(async () => { await ensureSession(); return api(`/trips/${tripId}/forge`); }, [tripId]);
  const ins = useAsync(async () => { await ensureSession(); return api(`/trips/${tripId}/insights`); }, [tripId]);
  const sc = useAsync(() => api("/experiments/scenarios"), []);
  const ready = forge.data && ins.data && sc.data;
  return (
    <div className="figures" data-ready={ready ? "1" : "0"}>
      {forge.data && <div data-fig="forge"><ForgeChart series={forge.data.series} growthPct={forge.data.growth_pct} signal={forge.data.signal} basis={forge.data.basis} /></div>}
      {forge.data && <div data-fig="booking-curve"><BookingCurve curve={forge.data.booking_curve} daysOut={forge.data.days_to_departure} /></div>}
      {ins.data && <div data-fig="transport"><TransportBars options={ins.data.transport.options} /></div>}
      {sc.data && <>
        <div className="figrow">{sc.data.scenarios.slice(0, 2).map((s: any) => <div key={s.key} data-fig={`ab-${s.key}`}><ABScenarioCard s={s} /></div>)}</div>
        <div className="figrow">{sc.data.scenarios.slice(2).map((s: any) => <div key={s.key} data-fig={`ab-${s.key}`}><ABScenarioCard s={s} /></div>)}</div>
        <div className="figrow"><div data-fig="ab-peeking"><PeekingChart pk={sc.data.peeking} /></div><div data-fig="ab-power"><PowerCurve power={sc.data.power} baseline={sc.data.baseline} /></div></div>
      </>}
      {(forge.error || ins.error) && <div className="empty">{forge.error || ins.error}</div>}
    </div>
  );
}
