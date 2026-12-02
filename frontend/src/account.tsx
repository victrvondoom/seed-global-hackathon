import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ensureSession, store, useAsync } from "./api";

const LOGO: Record<string, string> = { google: "G", github: "", microsoft: "⊞" };

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="page-plain">
      <header className="topbar"><Link to="/" className="brand">W<i>.</i></Link><span className="route"><span className="codes">ACCOUNT</span></span>
        <nav className="toplinks" style={{ marginInlineStart: "auto" }}><Link to="/world">World</Link><Link to="/rooms">Rooms</Link></nav></header>
      <main className="rooms-page">{children}</main>
    </div>
  );
}

export function Account() {
  const prov = useAsync(() => api("/auth/providers"), []);
  const me = useAsync(async () => { await ensureSession(); return api("/auth/me"); }, []);
  const conns = useAsync(async () => { await ensureSession(); return api("/connections"); }, []);
  const [fresh, setFresh] = useState<any>(null);
  const [name, setName] = useState("Claude");
  const [err, setErr] = useState("");
  const go = async (provider: string, link: boolean) => {
    try { const r = await api(`/auth/oauth/${provider}/start`, { body: { link } }); location.href = r.authorize_url; } catch (e: any) { setErr(e.message); }
  };
  const run = async (fn: () => Promise<any>) => { try { setErr(""); await fn(); conns.reload(); } catch (e: any) { setErr(e.message); } };
  const mcp = fresh && JSON.stringify({ mcpServers: { waypoint: { type: "http", url: `${location.origin}/mcp/`, headers: { Authorization: `Bearer ${fresh.token}` } } } }, null, 2);
  return (
    <Shell>
      <div className="rooms-grid">
        <section>
          <div className="card-plain">
            <h3>Sign in</h3>
            <p className="muted">{me.data ? <>Signed in as <b>{me.data.name}</b>{me.data.is_guest && " (guest — link an account to keep your trips)"}</> : "…"}</p>
            {prov.data?.providers.length ? <div className="rowform">{prov.data.providers.map((p: any) => (
              <button key={p.key} className="btn small ghost" onClick={() => go(p.key, !!me.data && !me.data.is_guest)}>
                <span aria-hidden>{LOGO[p.key]}</span> {me.data && !me.data.is_guest ? `Link ${p.label}` : `Continue with ${p.label}`}</button>))}</div>
              : <p className="muted">No external sign-in is configured on this server. An operator enables Google, GitHub or Microsoft by setting
                  their OAuth client id and secret (see docs/SPEC.md §8).</p>}
            <small className="muted">PKCE-protected. Provider tokens are encrypted at rest (AES-256-GCM) and never shown. A matching email never merges accounts.</small>
          </div>
          <div className="card-plain">
            <h3>Connected accounts</h3>
            {conns.data?.accounts.length ? conns.data.accounts.map((a: any) => (
              <div key={a.id} className="inv"><span><b>{a.provider}</b><small>{a.name ?? ""} {a.email ? `· ${a.email}` : ""} · since {a.connected.slice(0, 10)}</small></span>
                <button className="linkish" onClick={() => run(() => api(`/connections/${a.id}`, { method: "DELETE" }))}>Disconnect</button></div>))
              : <p className="muted">None yet.</p>}
          </div>
        </section>
        <section className="card-plain">
          <h3>Apps & plugins</h3>
          <p className="muted">Create an access token for Claude or any MCP client. It can plan, compare and explain — it can never approve a booking or pay.</p>
          <form className="rowform" onSubmit={(e) => { e.preventDefault(); run(async () => setFresh(await api("/tokens", { body: { name, days: 90 } }))); }}>
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} aria-label="Token name" />
            <button className="btn small">Create token</button></form>
          {fresh && <div className="seal ok"><b>✓</b><span>Copy it now — it won't be shown again.<code className="digest">{fresh.token}</code>
            <button className="btn small ghost" onClick={() => navigator.clipboard?.writeText(fresh.token)}>Copy token</button>
            <pre className="np-text">{mcp}</pre></span></div>}
          {conns.data?.tokens.map((t: any) => (
            <div key={t.id} className="inv"><span><b>{t.name}</b><small>{t.prefix}… · expires {t.expires?.slice(0, 10)} · {t.last_used ? `used ${t.last_used.slice(0, 10)}` : "never used"}</small></span>
              <button className="linkish" onClick={() => run(() => api(`/tokens/${t.id}`, { method: "DELETE" }))}>Revoke</button></div>))}
          {err && <small className="bad">{err}</small>}
        </section>
      </div>
    </Shell>
  );
}

/** Provider redirects here with ?code&state; the server verifies state + PKCE and returns a session. */
export function OAuthCallback() {
  const { provider } = useParams();
  const nav = useNavigate();
  const [err, setErr] = useState("");
  const once = useRef(false);
  useEffect(() => {
    if (once.current) return; once.current = true;  // StrictMode double-run would burn the single-use state
    const q = new URLSearchParams(location.search);
    if (q.get("error")) { setErr(q.get("error_description") ?? q.get("error") ?? "Sign-in was cancelled"); return; }
    api(`/auth/oauth/${provider}/callback`, { body: { code: q.get("code"), state: q.get("state") } })
      .then((r) => { store.set(r.token); nav("/account", { replace: true }); }, (e) => setErr(e.message));
  }, [provider, nav]);
  return <Shell>{err ? <div className="empty"><span className="serif">Sign-in didn't complete.</span>{err} <Link to="/account">Try again</Link></div> : <div className="loading">Signing you in…</div>}</Shell>;
}
