import { useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import { useToast } from "../Toast.jsx";

const REFRESH_MS = 60000;

function Badge({ status, labels, tones }) {
  return <span className={"badge b-" + (tones[status] || "neutral")}>{labels[status] || status}</span>;
}

function Actions({ o, run, busy }) {
  const [method, setMethod] = useState("upi");
  const [ref, setRef] = useState(o.ref || "");
  const [courier, setCourier] = useState("");
  const [track, setTrack] = useState("");
  const id = o.id;
  return (
    <div className="admin-actions">
      {o.status === "pending_payment" && (
        <form className="rx-paid" onSubmit={(e) => { e.preventDefault(); run(o, "mark_paid", { method, ref }); }}>
          <label className="sr-only" htmlFor={"m" + id}>Method</label>
          <select className="select input-sm" id={"m" + id} value={method} onChange={(e) => setMethod(e.target.value)}>
            <option value="upi">UPI</option><option value="bank">Bank transfer</option>
          </select>
          <label className="sr-only" htmlFor={"r" + id}>Reference</label>
          <input className="input input-sm" id={"r" + id} placeholder="UTR / ref" value={ref} onChange={(e) => setRef(e.target.value)} />
          <button className="btn btn-sm btn-primary" disabled={busy} style={{ gridColumn: "1 / -1" }}>{busy ? "Saving..." : "Mark paid"}</button>
        </form>
      )}
      {o.status === "paid" && (
        <form style={{ display: "grid", gap: 6 }} onSubmit={(e) => { e.preventDefault(); run(o, "mark_shipped", { courier, tracking_url: track }); }}>
          <label className="sr-only" htmlFor={"c" + id}>Courier</label>
          <input className="input input-sm" id={"c" + id} placeholder="Courier" value={courier} onChange={(e) => setCourier(e.target.value)} />
          <label className="sr-only" htmlFor={"t" + id}>Tracking link</label>
          <input className="input input-sm" id={"t" + id} type="url" placeholder="Tracking link (https://...)" value={track} onChange={(e) => setTrack(e.target.value)} />
          <button className="btn btn-sm btn-primary" disabled={busy}>{busy ? "Saving..." : "Mark shipped"}</button>
        </form>
      )}
      {o.status === "shipped" && (
        <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => run(o, "mark_delivered", {})}>
          {busy ? "Saving..." : "Mark delivered"}
        </button>
      )}
      {(o.status === "pending_payment" || o.status === "paid") && (
        <button type="button" className="btn btn-sm btn-ghost" disabled={busy}
          onClick={() => { if (window.confirm("Cancel order " + o.code + "? Stock will be restored.")) run(o, "cancel", {}); }}>
          Cancel order
        </button>
      )}
    </div>
  );
}

export default function Orders({ initial }) {
  const [orders, setOrders] = useState(initial.orders);
  const [counts, setCounts] = useState(initial.counts);
  const [status, setStatus] = useState(initial.status || "");
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState({});
  const [flash, setFlash] = useState({});        // order id -> true briefly after a change
  const [updated, setUpdated] = useState(new Date());
  const [refreshing, setRefreshing] = useState(false);
  const toast = useToast();
  const { statuses: labels, tones } = initial;

  async function refresh(quiet) {
    setRefreshing(true);
    try {
      const data = await api("/api/admin/orders");
      setOrders((old) => {
        const known = new Set(old.map((o) => o.id));
        const fresh = data.orders.filter((o) => !known.has(o.id));
        if (fresh.length && quiet) toast({ text: fresh.length + " new order" + (fresh.length > 1 ? "s" : "") + " came in.", tone: "info" });
        if (fresh.length) setFlash((f) => ({ ...f, ...Object.fromEntries(fresh.map((o) => [o.id, true])) }));
        return data.orders;
      });
      setCounts(data.counts);
      setUpdated(new Date());
    } catch (e) {
      if (!quiet) toast({ text: e.message, tone: "error" });
    } finally {
      setRefreshing(false);
    }
  }

  useEffect(() => {
    const t = setInterval(() => { if (!document.hidden) refresh(true); }, REFRESH_MS);
    return () => clearInterval(t);
  }, []);

  // Keep the address bar in step so a reload keeps the same tab.
  useEffect(() => {
    const url = new URL(window.location.href);
    if (status) url.searchParams.set("status", status); else url.searchParams.delete("status");
    window.history.replaceState(null, "", url);
  }, [status]);

  async function run(o, action, body) {
    setBusy((b) => ({ ...b, [o.id]: true }));
    try {
      const data = await api("/api/admin/orders/" + o.id + "/" + action, body);
      toast({ text: o.code + ": " + data.message, tone: data.tone || (data.ok ? "success" : "info") });
      if (data.order) setOrders((xs) => xs.map((x) => (x.id === o.id ? data.order : x)));
      if (data.counts) setCounts(data.counts);
      if (data.ok) {
        setFlash((f) => ({ ...f, [o.id]: true }));
        setTimeout(() => setFlash((f) => { const n = { ...f }; delete n[o.id]; return n; }), 1600);
      }
    } catch (e) {
      toast({ text: e.message, tone: "error" });
    } finally {
      setBusy((b) => { const n = { ...b }; delete n[o.id]; return n; });
    }
  }

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return orders.filter((o) => (!status || o.status === status) && (!needle ||
      [o.code, o.customer, o.phone, o.items, o.address, o.ref].join(" ").toLowerCase().includes(needle)));
  }, [orders, status, q]);

  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  return (
    <>
      <div className="section-head" style={{ marginBottom: 12, flexWrap: "wrap", gap: 12 }}>
        <h1 style={{ fontSize: "1.9rem", margin: 0 }}>Orders</h1>
        <div className="rx-tools">
          <label className="rx-search">
            <i className="bi bi-search" aria-hidden="true" />
            <span className="sr-only">Search orders</span>
            <input type="search" className="input input-sm" placeholder="Order, name, phone, product..." value={q} onChange={(e) => setQ(e.target.value)} />
          </label>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => refresh(false)} disabled={refreshing}
            title={"Last updated " + updated.toLocaleTimeString()}>
            <i className={"bi bi-arrow-clockwise" + (refreshing ? " rx-spin" : "")} aria-hidden="true" /> Refresh
          </button>
        </div>
      </div>
      <nav className="tabs-pills" aria-label="Filter by status">
        <a href="?" aria-current={!status ? "page" : undefined} onClick={(e) => { e.preventDefault(); setStatus(""); }}>
          All <span className="muted">{total}</span>
        </a>
        {Object.keys(labels).filter((k) => counts[k]).map((k) => (
          <a key={k} href={"?status=" + k} aria-current={status === k ? "page" : undefined}
            onClick={(e) => { e.preventDefault(); setStatus(k); }}>
            {labels[k]} <span className="muted">{counts[k]}</span>
          </a>
        ))}
      </nav>
      <div className="card table-wrap">
        <table className="table">
          <thead><tr><th scope="col">Order</th><th scope="col">Customer</th><th scope="col">Items</th><th scope="col">Total</th><th scope="col">Status</th><th scope="col">Actions</th></tr></thead>
          <tbody>
            {shown.map((o) => (
              <tr key={o.id} className={flash[o.id] ? "rx-flash" : undefined}>
                <td><span className="strong">{o.code}</span><br /><span className="small muted">{o.created_label}</span>
                  {o.express && <><br /><span className="badge b-blue">Express</span></>}</td>
                <td><span className="strong">{o.customer}</span><br /><span className="small">{o.phone}</span><br /><span className="small muted">{o.address}</span></td>
                <td className="small">{o.items}<br /><a href={"/admin/messages?order=" + o.id}><i className="bi bi-chat-dots" aria-hidden="true" /> Messages{o.unread ? " (" + o.unread + " new)" : ""}</a></td>
                <td className="num strong">{o.total}{o.method && <><br /><span className="small muted">{o.method}</span></>}</td>
                <td><Badge status={o.status} labels={labels} tones={tones} />
                  {o.ref && o.status === "pending_payment" && <><br /><span className="small">UTR {o.ref}</span></>}
                  {o.track_url && o.status === "shipped" && <><br /><a className="small" href={o.track_url} target="_blank" rel="noopener noreferrer">Tracking</a></>}</td>
                <td><Actions key={o.status} o={o} run={run} busy={!!busy[o.id]} /></td>
              </tr>
            ))}
            {!shown.length && <tr><td colSpan={6} className="muted">{q ? "No orders match \u201c" + q + "\u201d." : "No orders here."}</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="small muted" style={{ marginTop: 8 }}>Showing {shown.length} of {orders.length}. New orders appear by themselves every minute.</p>
    </>
  );
}
