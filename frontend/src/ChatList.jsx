import { Fragment, useEffect, useRef } from "react";

// Turn plain URLs into links (text stays escaped: React never injects HTML).
function Linkified({ text }) {
  const parts = text.split(/(https?:\/\/[^\s]+)/g);
  return parts.map((p, i) =>
    /^https?:\/\//.test(p) ? <a key={i} href={p} target="_blank" rel="noopener noreferrer nofollow">{p}</a> : <Fragment key={i}>{p}</Fragment>);
}

const dayOf = (iso) => (iso || "").slice(0, 10);
function dayLabel(iso) {
  const d = new Date(iso);
  const today = new Date(); const y = new Date(); y.setDate(today.getDate() - 1);
  if (d.toDateString() === today.toDateString()) return "Today";
  if (d.toDateString() === y.toDateString()) return "Yesterday";
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

// viewer: "customer" or "store". Own messages sit on the right.
export default function ChatList({ messages, viewer, storeName, customerName }) {
  const box = useRef(null);
  const last = messages.length ? messages[messages.length - 1].id : 0;
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight; }, [last]);
  if (!messages.length) return <p className="muted">No messages yet.</p>;
  return (
    <div className="chat-list" ref={box} role="log" aria-live="polite" aria-label="Messages">
      {messages.map((m, i) => {
        const mine = m.sender === viewer;
        const newDay = i === 0 || dayOf(m.at) !== dayOf(messages[i - 1].at);
        const who = m.sender === "store" ? (m.auto ? "Order update" : storeName || "Shop") : (customerName || "Customer");
        return (
          <Fragment key={m.id}>
            {newDay && m.at && <span className="chat-day">{dayLabel(m.at)}</span>}
            <div className={"chat-msg " + (mine ? "chat-customer" : "chat-store") + (m.auto ? " chat-auto" : "")}>
              {!mine && <span className="chat-who">{m.auto && <i className="bi bi-bell" aria-hidden="true" />}{who}</span>}
              <div className="chat-bubble"><Linkified text={m.body} /></div>
              <span className="chat-meta">{m.at_label}{viewer === "store" && m.sender === "store" && (
                <> · {m.seen ? <span className="chat-seen"><i className="bi bi-check2-all" aria-hidden="true" /> Seen</span> : <span>Not seen yet</span>}</>
              )}</span>
            </div>
          </Fragment>
        );
      })}
    </div>
  );
}

// Textarea + Send. Enter sends, Shift+Enter makes a new line.
export function ChatForm({ onSend, busy, placeholder, value, setValue, id }) {
  return (
    <form className="chat-form" onSubmit={(e) => { e.preventDefault(); if (value.trim() && !busy) onSend(); }}>
      <label className="sr-only" htmlFor={id}>Your message</label>
      <textarea id={id} className="input" maxLength={1000} placeholder={placeholder} value={value}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); if (value.trim() && !busy) onSend(); } }} />
      <button className="btn btn-primary" disabled={busy || !value.trim()} aria-label="Send message">
        {busy ? "Sending..." : <><i className="bi bi-send" aria-hidden="true" /> Send</>}
      </button>
    </form>
  );
}
