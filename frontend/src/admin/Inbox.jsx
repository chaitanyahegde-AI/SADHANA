import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api.js";
import { useToast } from "../Toast.jsx";
import ChatList, { ChatForm } from "../ChatList.jsx";

const POLL_MS = 15000;
const QUICK = [
  "Thank you! We have received your message and will check right away.",
  "Your payment is confirmed. We will pack your order today.",
  "Sorry about that! Please send a photo of the damage and we will replace it.",
  "Your order has shipped. The tracking link is above.",
];

function setNavCount(n) {
  const link = document.querySelector('.side-nav a[href$="/admin/messages"]');
  if (!link) return;
  let pill = link.querySelector(".nav-count");
  if (!n) { if (pill) pill.remove(); return; }
  if (!pill) { pill = document.createElement("span"); pill.className = "nav-count"; link.appendChild(pill); }
  pill.textContent = n;
}

export default function Inbox({ initial }) {
  const [threads, setThreads] = useState(initial.threads);
  const [openId, setOpenId] = useState(initial.open || null);
  const [thread, setThread] = useState(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [q, setQ] = useState("");
  const [onlyUnread, setOnlyUnread] = useState(false);
  const toast = useToast();
  const known = useRef(new Set(initial.threads.filter((t) => t.unread).map((t) => t.order_id + ":" + t.last_at)));
  const { statuses, tones } = initial;

  async function loadThread(id) {
    try {
      const d = await api("/api/admin/messages/" + id);
      setThread(d);
      setNavCount(d.unread);
      setThreads((ts) => ts.map((t) => (t.order_id === id ? { ...t, unread: 0 } : t)));
    } catch (e) {
      toast({ text: e.message, tone: "error" });
    }
  }

  async function markPaid() {
    const o = thread.order;
    setBusy(true);
    try {
      const d = await api("/api/admin/orders/" + o.id + "/mark_paid", { method: "upi", ref: o.ref });
      toast({ text: d.message, tone: d.tone === "success" ? "success" : "info" });
      await loadThread(o.id);
    } catch (e) {
      toast({ text: e.message, tone: "error" });
    } finally {
      setBusy(false);
    }
  }

  async function refresh() {
    try {
      const d = await api("/api/admin/messages");
      const fresh = d.threads.filter((t) => t.unread && !known.current.has(t.order_id + ":" + t.last_at) && t.order_id !== openId);
      fresh.forEach((t) => known.current.add(t.order_id + ":" + t.last_at));
      if (fresh.length) toast({ text: "New message from " + (fresh[0].customer || fresh[0].code) + (fresh.length > 1 ? " and others" : ""), tone: "info" });
      setThreads(d.threads);
      setNavCount(d.unread);
      if (openId) {
        const t = d.threads.find((x) => x.order_id === openId);
        if (t && thread && t.last_at !== (thread.messages[thread.messages.length - 1] || {}).at) loadThread(openId);
      }
    } catch (e) { /* offline: try again next time */ }
  }

  useEffect(() => { if (openId) loadThread(openId); else setThread(null); }, [openId]);
  useEffect(() => {
    const t = setInterval(() => { if (!document.hidden) refresh(); }, POLL_MS);
    return () => clearInterval(t);
  });
  useEffect(() => {
    const url = new URL(window.location.href);
    if (openId) url.searchParams.set("order", openId); else url.searchParams.delete("order");
    window.history.replaceState(null, "", url);
  }, [openId]);

  async function send() {
    setBusy(true);
    try {
      const d = await api("/api/admin/messages/" + openId, { body: text });
      if (!d.ok) throw new Error(d.message);
      setThread(d);
      setText("");
      const last = d.messages[d.messages.length - 1];
      setThreads((ts) => [{ ...ts.find((t) => t.order_id === openId), last_body: last.body, last_sender: "store", last_at: last.at, last_label: last.at_label, unread: 0 },
        ...ts.filter((t) => t.order_id !== openId)]);
    } catch (e) {
      toast({ text: e.message, tone: "error" });
    } finally {
      setBusy(false);
    }
  }

  const shown = useMemo(() => {
    const n = q.trim().toLowerCase();
    return threads.filter((t) => (!onlyUnread || t.unread) && (!n || [t.code, t.customer, t.phone, t.last_body].join(" ").toLowerCase().includes(n)));
  }, [threads, q, onlyUnread]);
  const unreadTotal = threads.reduce((a, t) => a + (t.unread || 0), 0);
  const o = thread && thread.order;

  return (
    <>
      <div className="section-head" style={{ marginBottom: 12, flexWrap: "wrap", gap: 12 }}>
        <h1 style={{ fontSize: "1.9rem", margin: 0 }}>Messages {unreadTotal > 0 && <span className="badge b-amber" style={{ verticalAlign: "middle" }}>{unreadTotal} new</span>}</h1>
        <div className="rx-tools">
          <label className="rx-search"><i className="bi bi-search" aria-hidden="true" /><span className="sr-only">Search messages</span>
            <input type="search" className="input input-sm" placeholder="Order, name, phone, text..." value={q} onChange={(e) => setQ(e.target.value)} /></label>
          <label className="check" style={{ margin: 0 }}><input type="checkbox" checked={onlyUnread} onChange={(e) => setOnlyUnread(e.target.checked)} /> Unread only</label>
        </div>
      </div>
      <div className={"inbox" + (openId ? " has-open" : "")}>
        <div className="card inbox-list" role="list" aria-label="Conversations">
          {shown.map((t) => (
            <button key={t.order_id} type="button" role="listitem" className={"inbox-item" + (t.unread ? " unread" : "")}
              aria-current={t.order_id === openId ? "true" : undefined} onClick={() => setOpenId(t.order_id)}>
              <span className="top"><b style={{ color: "var(--ink)" }}>{t.customer || t.code}</b>
                {t.unread ? <span className="nav-count" style={{ marginLeft: 0 }}>{t.unread}</span> : <span className="small muted">{t.last_label}</span>}</span>
              <span className="small muted">{t.code} · <span className={"badge b-" + (tones[t.status] || "neutral")} style={{ padding: "0 6px" }}>{statuses[t.status] || t.status}</span></span>
              <span className="last">{t.last_sender === "store" ? "You: " : ""}{t.last_body}</span>
            </button>
          ))}
          {!shown.length && <p className="muted" style={{ padding: 12 }}>{threads.length ? "Nothing matches." : "No messages yet. Every new order starts a conversation here."}</p>}
        </div>
        <div className="card inbox-thread">
          {!openId && <div className="empty" style={{ margin: "auto" }}><i className="bi bi-chat-dots" aria-hidden="true" /><p className="muted">Pick a conversation on the left.</p></div>}
          {openId && !thread && <p className="muted">Loading...</p>}
          {o && (
            <>
              <div className="inbox-head">
                <div>
                  <button type="button" className="rx-link small" onClick={() => setOpenId(null)} style={{ marginBottom: 4 }}><i className="bi bi-arrow-left" aria-hidden="true" /> All conversations</button>
                  <div><b style={{ color: "var(--ink)", fontSize: "1.1rem" }}>{o.customer}</b> <span className={"badge b-" + (tones[o.status] || "neutral")}>{statuses[o.status] || o.status}</span></div>
                  <div className="small muted">{o.code} · {o.total} · {o.phone}{o.phone && <> · <a href={"tel:" + o.phone}>Call</a></>}</div>
                  <div className="small muted">{o.items}</div>
                </div>
                <div className="rx-tools" style={{ alignItems: "flex-start" }}>
                  <a className="btn btn-sm btn-ghost" href={"/admin/orders?status=" + o.status}>Open order</a>
                  <a className="btn btn-sm btn-ghost" href={o.track_url} target="_blank" rel="noopener noreferrer">Customer view <i className="bi bi-box-arrow-up-right" aria-hidden="true" /></a>
                </div>
              </div>
              {o.status === "pending_payment" && (
                <div className={"inbox-pay" + (o.ref ? " inbox-pay-claimed" : "")}>
                  <div className="small">
                    {o.ref
                      ? <><b>Customer says they paid.</b> UPI ID <b className="num">{o.upi_id || "not given"}</b> · UTR <b className="num">{o.ref}</b><br /><span className="muted">Check your bank / UPI app for {o.total}, then mark it paid.</span></>
                      : <><b>Not paid yet.</b> <span className="muted">{o.total} is waiting.</span></>}
                  </div>
                  <button type="button" className="btn btn-sm btn-primary" onClick={markPaid} disabled={busy}>Mark paid</button>
                </div>
              )}
              <ChatList messages={thread.messages} viewer="store" customerName={o.customer} />
              <p className="small muted" style={{ margin: "6px 0 0" }}>
                {o.push ? <><i className="bi bi-bell-fill" aria-hidden="true" /> Gets phone notifications. </> : null}
                {o.email ? <><i className="bi bi-envelope" aria-hidden="true" /> Has an email. </> : null}
                {!o.push && !o.email ? "No notifications on: if they don't see your reply, Text or Call them from Payments > Not seen." : null}
              </p>
              <div className="quick-replies" aria-label="Quick replies">
                {QUICK.map((r) => <button key={r} type="button" onClick={() => setText(r)}>{r.split(".")[0].slice(0, 38)}...</button>)}
              </div>
              <ChatForm id="inbox-input" value={text} setValue={setText} onSend={send} busy={busy} placeholder={"Reply to " + o.customer + "... (Enter to send)"} />
            </>
          )}
        </div>
      </div>
    </>
  );
}
