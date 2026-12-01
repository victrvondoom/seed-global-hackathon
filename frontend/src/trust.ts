/**
 * Client-side re-derivation of the hashes the server asks the traveller to trust.
 * Mirrors backend/app/core/canonical.py: json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False).
 * The backend contract test (tests/test_independent_verification.py) guarantees payloads contain no floats,
 * so JSON.stringify's number formatting matches Python's for every value we hash.
 */
export function canonicalJson(v: unknown): string {
  if (v === null || typeof v !== "object") return JSON.stringify(v);
  if (Array.isArray(v)) return `[${v.map(canonicalJson).join(",")}]`;
  // Python sorts keys by code point; JS default sort compares UTF-16 units — identical for BMP keys.
  const o = v as Record<string, unknown>;
  return `{${Object.keys(o).sort().map((k) => `${JSON.stringify(k)}:${canonicalJson(o[k])}`).join(",")}}`;
}

export const cryptoAvailable = () => typeof crypto !== "undefined" && !!crypto.subtle;

export async function sha256Hex(text: string): Promise<string> {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export type Verdict = { state: "checking" } | { state: "unavailable" } | { state: "ok" } | { state: "bad"; detail: string };

/** Does the scope shown on screen hash to the digest the server will make me sign? */
export async function verifyScope(scope: unknown, expected: string): Promise<Verdict> {
  if (!cryptoAvailable()) return { state: "unavailable" };
  if (!scope) return { state: "bad", detail: "Server sent no scope to check" };
  const got = await sha256Hex(canonicalJson(scope));
  return got === expected ? { state: "ok" } : { state: "bad", detail: `Browser computed ${got.slice(0, 12)}…, server says ${expected.slice(0, 12)}…` };
}

export type LedgerEvent = { seq: number; type: string; actor: string; summary: string; ts: string; payload: unknown; hash: string; prev_hash: string };
const GENESIS = "0".repeat(64);

/** Recompute the whole audit chain. Returns the first broken link, if any. */
export async function verifyChain(events: LedgerEvent[]): Promise<{ ok: boolean; badSeq: number | null; head: string }> {
  let prev = GENESIS;
  for (let i = 0; i < events.length; i++) {
    const e = events[i];
    const body = canonicalJson({ seq: e.seq, type: e.type, actor: e.actor, summary: e.summary, payload: e.payload, ts: e.ts });
    if (e.seq !== i + 1 || e.prev_hash !== prev || e.hash !== (await sha256Hex(prev + body))) return { ok: false, badSeq: e.seq, head: prev };
    prev = e.hash;
  }
  return { ok: true, badSeq: null, head: prev };
}
