import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { api, display } from "./api";
import { LANGS, setLang as setI18n } from "./i18n";
import type { Lang } from "./i18n";

export const PASSPORTS: Record<string, string> = {
  IN: "India", GB: "United Kingdom", US: "United States", DE: "Germany", FR: "France", AU: "Australia",
  JP: "Japan", CA: "Canada", AE: "UAE", SG: "Singapore", TH: "Thailand",
};
const REGION_CURRENCY: Record<string, string> = { GB: "GBP", US: "USD", DE: "EUR", FR: "EUR", ES: "EUR", IT: "EUR", NL: "EUR",
  AE: "AED", SG: "SGD", TH: "THB", AU: "AUD", JP: "JPY", CA: "CAD", IN: "INR" };

type Prefs = { lang: Lang; currency: string; passport: string | null; currencies: string[]; ratesDate: string | null; ratesOk: boolean };
type Ctx = Prefs & { set: (p: Partial<Prefs>) => void };
const PrefsCtx = createContext<Ctx | null>(null);
export const usePrefs = () => useContext(PrefsCtx)!;

const KEY = "waypoint.prefs";
const read = (): Partial<Prefs> => { try { return JSON.parse(localStorage.getItem(KEY) || "{}"); } catch { return {}; } };
const write = (p: Partial<Prefs>) => { try { localStorage.setItem(KEY, JSON.stringify(p)); } catch { /* private mode */ } };

function defaults(): Pick<Prefs, "lang" | "currency"> {
  const nav = typeof navigator !== "undefined" ? navigator.language : "en-IN";
  const [l, region] = nav.split("-");
  return { lang: (l in LANGS ? l : "en") as Lang, currency: REGION_CURRENCY[region?.toUpperCase() ?? ""] ?? "INR" };
}

export function PrefsProvider({ children }: { children: (p: Prefs) => React.ReactNode }) {
  const [p, setP] = useState<Prefs>(() => {
    const saved = read();
    return { ...defaults(), passport: null, ...saved, currencies: ["INR"], ratesDate: null, ratesOk: false } as Prefs;
  });
  useEffect(() => {
    api<any>("/fx").then((r) => {
      if (r.data?.per_inr) display.perInr = r.data.per_inr;
      setP((x) => ({ ...x, currencies: r.currencies, ratesDate: r.data?.date ?? null, ratesOk: !!r.data }));
    }, () => setP((x) => ({ ...x, ratesOk: false })));
  }, []);
  // module-level display state is read by fmt()/t(); set it before children render
  setI18n(p.lang);
  display.locale = LANGS[p.lang].locale;
  display.currency = p.ratesOk ? p.currency : "INR";
  useEffect(() => {
    document.documentElement.lang = p.lang;
    document.documentElement.dir = LANGS[p.lang].dir;
  }, [p.lang]);
  const ctx = useMemo<Ctx>(() => ({
    ...p,
    set: (x) => setP((cur) => { const n = { ...cur, ...x }; write({ lang: n.lang, currency: n.currency, passport: n.passport }); return n; }),
  }), [p]);
  return <PrefsCtx.Provider value={ctx}>{children(p)}</PrefsCtx.Provider>;
}

/** Language, display currency and passport. Lives in the top bars. */
export function PrefsBar({ dark = true }: { dark?: boolean }) {
  const p = usePrefs();
  return (
    <div className={`prefsbar${dark ? " dark" : ""}`}>
      <label><span className="sr">Language</span>
        <select value={p.lang} onChange={(e) => p.set({ lang: e.target.value as Lang })} aria-label="Language">
          {Object.entries(LANGS).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}</select></label>
      <label><span className="sr">Currency</span>
        <select value={p.currency} onChange={(e) => p.set({ currency: e.target.value })} aria-label="Display currency"
          title={p.ratesOk ? `ECB reference rates, ${p.ratesDate}` : "Live rates unavailable — showing INR"}>
          {(p.ratesOk ? p.currencies : ["INR"]).map((c) => <option key={c}>{c}</option>)}</select></label>
      <label><span className="sr">Passport</span>
        <select value={p.passport ?? ""} onChange={(e) => p.set({ passport: e.target.value || null })} aria-label="Passport country">
          <option value="">Passport…</option>
          {Object.entries(PASSPORTS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
    </div>
  );
}
