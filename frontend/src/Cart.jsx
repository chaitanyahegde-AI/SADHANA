import { useEffect, useRef, useState } from "react";
import { api, setBagCount } from "./api.js";
import { useToast } from "./Toast.jsx";

const MAX = 50;

export default function Cart({ initial }) {
  const [cart, setCart] = useState(initial);
  const [draft, setDraft] = useState({});        // product_id -> qty shown before the server confirms
  const [leaving, setLeaving] = useState({});    // product_id -> true while the row slides out
  const [busy, setBusy] = useState(0);
  const timers = useRef({});
  const chain = useRef(Promise.resolve());
  const toast = useToast();

  useEffect(() => setBagCount(cart.count), [cart.count]);

  // One request at a time, in order, so quick taps never arrive out of order.
  function send(url, body, onDone) {
    setBusy((b) => b + 1);
    chain.current = chain.current
      .then(() => api(url, body))
      .then((data) => { setCart(data); onDone && onDone(data); })
      .catch((e) => {
        toast({ text: e.message, tone: "error" });
        return api("/api/cart").then(setCart).catch(() => {});
      })
      .finally(() => setBusy((b) => b - 1));
  }

  function setQty(line, qty) {
    qty = Math.max(1, Math.min(MAX, qty || 1));
    setDraft((d) => ({ ...d, [line.product_id]: qty }));
    clearTimeout(timers.current[line.product_id]);
    timers.current[line.product_id] = setTimeout(() => {
      send("/api/cart/update", { product_id: line.product_id, qty }, () =>
        setDraft((d) => {
          if (d[line.product_id] !== qty) return d;   // a newer tap is still on its way
          const n = { ...d }; delete n[line.product_id]; return n;
        }));
    }, 320);
  }

  function remove(line) {
    clearTimeout(timers.current[line.product_id]);
    const qty = draft[line.product_id] || line.qty;
    const at = cart.lines.findIndex((l) => l.product_id === line.product_id);
    setLeaving((x) => ({ ...x, [line.product_id]: true }));
    setTimeout(() => {
      send("/api/cart/update", { product_id: line.product_id, qty: 0 }, () => {
        setLeaving((x) => { const n = { ...x }; delete n[line.product_id]; return n; });
        setDraft((d) => { const n = { ...d }; delete n[line.product_id]; return n; });
      });
      toast({
        text: line.name + " removed.", tone: "info",
        action: { label: "Undo", run: () => send("/api/cart/add", { product_id: line.product_id, qty, at }) },
      });
    }, 220);
  }

  if (!cart.lines.length) {
    return (
      <div className="card empty rx-fade">
        <i className="bi bi-bag" aria-hidden="true" />
        <h2 style={{ marginTop: 12 }}>Your cart is empty</h2>
        <p className="muted">Pick a honey to get started.</p>
        <a className="btn btn-primary" href={cart.shop_url}>Shop honey</a>
      </div>
    );
  }

  const updating = busy > 0 || Object.keys(draft).length > 0;
  return (
    <div className="two-col">
      <div className="card">
        {cart.lines.map((ln) => {
          const qty = draft[ln.product_id] ?? ln.qty;
          return (
            <div key={ln.product_id} className={"line-item rx-line" + (leaving[ln.product_id] ? " rx-leaving" : "")}>
              <div className="thumb">
                {ln.image ? <img src={ln.image} alt={ln.name} loading="lazy" decoding="async" />
                  : <div className="ph" role="img" aria-label={ln.name}><div><i className="bi bi-image" aria-hidden="true" />Photo coming soon</div></div>}
              </div>
              <div>
                <a className="strong" style={{ color: "var(--ink)", fontWeight: 650 }} href={ln.url}>{ln.name}</a>
                <div className="small muted">{ln.price} each{!ln.in_stock && <> &middot; <span className="oos">Out of stock</span></>}</div>
              </div>
              <div className="li-end" style={{ display: "grid", gap: 8, justifyItems: "end" }}>
                <div className="qty" style={{ height: 40 }}>
                  <button type="button" aria-label={"Decrease quantity of " + ln.name} disabled={qty <= 1}
                    onClick={() => setQty(ln, qty - 1)}><i className="bi bi-dash" aria-hidden="true" /></button>
                  <label className="sr-only" htmlFor={"rq" + ln.product_id}>Quantity of {ln.name}</label>
                  <input id={"rq" + ln.product_id} type="number" min="1" max={MAX} inputMode="numeric" value={qty}
                    onChange={(e) => {
                      const v = parseInt(e.target.value, 10);
                      if (!isNaN(v)) setQty(ln, v);
                      else setDraft((d) => ({ ...d, [ln.product_id]: "" }));
                    }}
                    onBlur={() => { if (draft[ln.product_id] === "") setQty(ln, ln.qty); }} />
                  <button type="button" aria-label={"Increase quantity of " + ln.name} disabled={qty >= MAX}
                    onClick={() => setQty(ln, qty + 1)}><i className="bi bi-plus" aria-hidden="true" /></button>
                </div>
                <b className={"price" + (draft[ln.product_id] !== undefined ? " rx-stale" : "")} style={{ fontSize: "1rem" }}>{ln.line_total}</b>
                <button type="button" className="rx-link small muted" onClick={() => remove(ln)}>
                  <i className="bi bi-trash3" aria-hidden="true" /> Remove
                </button>
              </div>
            </div>
          );
        })}
      </div>
      <aside className={"card card-pad sticky" + (updating ? " rx-updating" : "")} aria-label="Order summary" aria-busy={updating}>
        <h3>Order summary</h3>
        <div className="sum-row"><span>Subtotal ({cart.count} item{cart.count === 1 ? "" : "s"})</span><span className="num">{cart.subtotal}</span></div>
        <div className="sum-row"><span>Delivery</span><span className="num">{cart.shipping}</span></div>
        <div className="sum-row small muted"><span>GST (5%)</span><span>Added at checkout</span></div>
        {cart.to_free ? (
          <>
            <p className="small" style={{ margin: "12px 0 0" }}>Add <b>{cart.to_free}</b> more for free delivery.</p>
            <div className="progress"><i style={{ width: cart.free_progress + "%", transition: "width .4s ease" }} /></div>
          </>
        ) : (
          <p className="small b-green badge" style={{ marginTop: 12 }}><i className="bi bi-check2" aria-hidden="true" />You get free delivery</p>
        )}
        <div className="sum-row sum-total" aria-live="polite"><span>Total before GST</span><span className="num">{cart.total}</span></div>
        <a className={"btn btn-primary btn-lg btn-block" + (updating ? " rx-wait" : "")} href={cart.checkout_url} style={{ marginTop: 16 }}
          aria-disabled={updating} onClick={(e) => { if (updating) e.preventDefault(); }}>
          {updating ? "Updating..." : <>Checkout <i className="bi bi-arrow-right" aria-hidden="true" /></>}
        </a>
        <a className="btn btn-ghost btn-block" href={cart.shop_url} style={{ marginTop: 8 }}>Continue shopping</a>
      </aside>
    </div>
  );
}
