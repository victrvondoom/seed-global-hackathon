import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ensureSession, useAsync, useEventStream } from "./api";

type Msg = { id: string; author: string; author_handle: string; mine: boolean; text: string; created_at: string };
type RoomT = { id: string; title: string; destination: string | null; invite_code: string | null; members: { name: string; handle: string; role: string; me: boolean }[]; messages: Msg[] };
const fmtTime = (iso: string) => new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });

function Shell({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="page-plain">
      <header className="topbar"><Link to="/" className="brand">W<i>.</i></Link><span className="route"><span className="codes">{title}</span></span>
        <nav className="toplinks" style={{ marginLeft: "auto" }}><Link to="/rooms">Rooms</Link></nav></header>
      <main className="rooms-page">{children}</main>
    </div>
  );
}

function ProfileForm() {
  const p = useAsync(async () => { await ensureSession(); return api("/profile"); }, []);
  const [f, setF] = useState<any>(null);
  const [msg, setMsg] = useState("");
  useEffect(() => { if (p.data) setF(p.data.profile ?? { display_name: "", home_city: "", interests: [], style: "comfort", bio: "", discoverable: false }); }, [p.data]);
  if (!f || !p.data) return <div className="loading">Loading profile…</div>;
  const toggle = (i: string) => setF({ ...f, interests: f.interests.includes(i) ? f.interests.filter((x: string) => x !== i) : [...f.interests, i] });
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    try { await api("/profile", { method: "PUT", body: { ...f, home_city: f.home_city || null, bio: f.bio || null } }); setMsg("Saved"); }
    catch (x: any) { setMsg(x.message); }
  };
  return (
    <form className="card-plain profile" onSubmit={save}>
      <h3>Your traveller profile</h3>
      <label>Display name<input required maxLength={40} value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} /></label>
      <label>Home city<input maxLength={40} value={f.home_city ?? ""} onChange={(e) => setF({ ...f, home_city: e.target.value })} /></label>
      <fieldset><legend>Interests</legend><div className="chips">{p.data.interests.map((i: string) => (
        <button type="button" key={i} aria-pressed={f.interests.includes(i)} onClick={() => toggle(i)}>{i}</button>))}</div></fieldset>
      <label>Travel style<select value={f.style} onChange={(e) => setF({ ...f, style: e.target.value })}>{p.data.styles.map((s: string) => <option key={s}>{s}</option>)}</select></label>
      <label>Bio<textarea maxLength={280} rows={2} value={f.bio ?? ""} onChange={(e) => setF({ ...f, bio: e.target.value })} placeholder="What kind of company are you looking for?" /></label>
      <label className="check"><input type="checkbox" checked={f.discoverable} onChange={(e) => setF({ ...f, discoverable: e.target.checked })} />
        <span><b>Let travellers on overlapping trips find me</b><small>Shows your display name, home city, interests, style and bio — never your full name, email, trip or exact dates. Off by default.</small></span></label>
      <div><button className="btn small">Save profile</button> {msg && <span className="muted">{msg}</span>}</div>
    </form>
  );
}

export function RoomsHome() {
  const nav = useNavigate();
  const r = useAsync(async () => { await ensureSession(); return api("/rooms"); }, []);
  const [code, setCode] = useState(() => new URLSearchParams(location.search).get("code") ?? ""); const [err, setErr] = useState("");
  const act = async (fn: () => Promise<any>) => { try { setErr(""); const x = await fn(); x?.id ? nav(`/rooms/${x.id}`) : r.reload(); } catch (e: any) { setErr(e.message); } };
  return (
    <Shell title="ROOMS">
      <div className="rooms-grid">
        <section>
          {!!r.data?.invites.length && <div className="card-plain"><h3>Invitations</h3>{r.data.invites.map((i: any) => (
            <div key={i.room_id} className="inv"><span><b>{i.title}</b><small>from {i.from}</small></span>
              <button className="btn small" onClick={() => act(() => api(`/rooms/${i.room_id}/accept`, { body: {} }))}>Join</button>
              <button className="btn small ghost" onClick={() => act(() => api(`/rooms/${i.room_id}/decline`, { body: {} }))}>Decline</button></div>))}</div>}
          <div className="card-plain"><h3>Your rooms</h3>
            {r.data?.rooms.length ? r.data.rooms.map((x: any) => <Link key={x.id} className="roomrow" to={`/rooms/${x.id}`}><b>{x.title}</b><small>{x.destination ?? "open room"}</small></Link>)
              : <p className="muted">No rooms yet. Start one from a trip's Live tab, or create one below.</p>}
            <div className="rowform">
              <button className="btn small" onClick={() => act(() => api("/rooms", { body: { title: "Travel friends" } }))}>New room</button>
              <form onSubmit={(e) => { e.preventDefault(); act(() => api("/rooms/join", { body: { code } })); }}>
                <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="Invite code" aria-label="Invite code" />
                <button className="btn small ghost" disabled={code.trim().length < 6}>Join</button></form>
            </div>
            {err && <small className="bad">{err}</small>}
          </div>
        </section>
        <ProfileForm />
      </div>
    </Shell>
  );
}

export function RoomView() {
  const { id } = useParams();
  const r = useAsync(async () => { await ensureSession(); return api<RoomT>(`/rooms/${id}`); }, [id]);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState(""); const [err, setErr] = useState(""); const [note, setNote] = useState("");
  const log = useRef<HTMLDivElement>(null);
  useEffect(() => { if (r.data) setMsgs(r.data.messages); }, [r.data]);
  useEffect(() => { log.current?.scrollTo({ top: log.current.scrollHeight, behavior: "smooth" }); }, [msgs]);
  const merge = (m: Msg) => setMsgs((xs) => (xs.some((x) => x.id === m.id) ? xs : [...xs, m]));
  useEventStream(r.data ? `/api/rooms/${id}/events` : undefined, (type, data) => {
    if (type === "message") merge(data.message);
    if (type === "member") { setNote(data.text); r.reload(); }
  });
  const send = async (e: React.FormEvent) => {
    e.preventDefault(); if (!text.trim()) return;
    try { merge(await api<Msg>(`/rooms/${id}/messages`, { body: { text } })); setText(""); setErr(""); } catch (x: any) { setErr(x.message); }
  };
  const block = async (handle: string, name: string) => {
    if (!confirm(`Block ${name}? You won't see their messages or match with them again.`)) return;
    await api("/blocks", { body: { handle } }); setMsgs((xs) => xs.filter((m) => m.author_handle !== handle));
  };
  if (r.error) return <Shell title="ROOM"><div className="empty">{r.error}</div></Shell>;
  if (!r.data) return <Shell title="ROOM"><div className="loading">Opening room…</div></Shell>;
  const invite = r.data.invite_code ? `${location.origin}/rooms?code=${r.data.invite_code}` : null;
  return (
    <Shell title={r.data.title.toUpperCase()}>
      <div className="roomwrap">
        <section className="roomchat">
          <div className="roomlog" ref={log} aria-live="polite">
            {!msgs.length && <p className="muted">Say hello — plan meetups here. Phone numbers and emails stay private until you choose to meet.</p>}
            {msgs.map((m) => <div key={m.id} className={`rmsg${m.mine ? " mine" : ""}`}>{!m.mine && <b>{m.author}</b>}<span>{m.text}</span><small>{fmtTime(m.created_at)}</small></div>)}
          </div>
          {note && <div className="muted rnote2">{note}</div>}
          <form className="roomcomposer" onSubmit={send}>
            <input value={text} onChange={(e) => setText(e.target.value)} maxLength={1000} placeholder="Message the room" aria-label="Message" />
            <button className="btn" disabled={!text.trim()}>Send</button>
          </form>
          {err && <small className="bad">{err}</small>}
        </section>
        <aside className="card-plain">
          <h3>Members</h3>
          <ul className="members">{r.data.members.map((m) => (
            <li key={m.handle}><span>{m.name}{m.me && " (you)"}{m.role === "owner" && <small> · host</small>}</span>
              {!m.me && <button className="linkish" onClick={() => block(m.handle, m.name)}>Block</button>}</li>))}</ul>
          {invite && <><h3>Invite friends</h3><p className="muted">Anyone with this code can join.</p>
            <code className="digest">{r.data.invite_code}</code>
            <button className="btn small ghost" onClick={() => navigator.clipboard?.writeText(invite)}>Copy invite link</button></>}
          <button className="linkish" onClick={async () => { await api(`/rooms/${id}/leave`, { body: {} }); location.href = "/rooms"; }}>Leave room</button>
        </aside>
      </div>
    </Shell>
  );
}

/** Inside a trip: discoverable travellers on overlapping dates, with one-click invite into a room. */
export function Companions({ tripId, city }: { tripId: string; city: string }) {
  const nav = useNavigate();
  const m = useAsync(() => api(`/trips/${tripId}/matches`), [tripId]);
  const [err, setErr] = useState("");
  const invite = async (handle: string) => {
    try {
      const room = await api<RoomT>("/rooms", { body: { title: `${city} trip`, trip_id: tripId } });
      await api(`/rooms/${room.id}/invite`, { body: { handle } });
      nav(`/rooms/${room.id}`);
    } catch (e: any) { setErr(e.message); }
  };
  if (m.error) return null;
  return (
    <>
      <h3 className="section-title">Travelling around the same time</h3>
      {!m.data ? <div className="loading">Looking for companions…</div> : (
        <>
          {!m.data.you_are_discoverable && <div className="notice-light">You're hidden from others. <Link to="/rooms">Set up your profile</Link> to be matched back.</div>}
          {m.data.matches.length ? <div className="rides">{m.data.matches.map((x: any) => (
            <div key={x.handle} className="ride match">
              <div className="ride-head"><b>{x.profile.display_name}</b>{x.profile.home_city && <span className="muted">from {x.profile.home_city}</span>}
                <span className="best">{Math.round(x.score * 100)}% match</span></div>
              <small>{x.reasons.join(" · ")}</small>{x.profile.bio && <p className="muted">“{x.profile.bio}”</p>}
              <button className="btn small" onClick={() => invite(x.handle)}>Invite to a room</button>
            </div>))}</div> : <p className="muted">No discoverable travellers overlap with this trip yet.</p>}
          {err && <small className="bad">{err}</small>}
        </>
      )}
    </>
  );
}
