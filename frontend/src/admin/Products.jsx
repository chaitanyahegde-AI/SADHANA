import { useMemo, useState } from "react";
import { api } from "../api.js";
import { useToast } from "../Toast.jsx";

const FIELDS = ["price", "stock", "is_active", "flavour_color"];
const FILTERS = [["all", "All"], ["low", "Low stock"], ["out", "Sold out"], ["hidden", "Hidden"]];

const same = (a, b) => FIELDS.every((f) => String(a[f]) === String(b[f]));

export default function Products({ initial }) {
  const [saved, setSaved] = useState(() => Object.fromEntries(initial.products.map((p) => [p.id, p])));
  const [edit, setEdit] = useState(() => Object.fromEntries(initial.products.map((p) => [p.id, { ...p }])));
  const [order] = useState(() => initial.products.map((p) => p.id));
  const [busy, setBusy] = useState({});
  const [errors, setErrors] = useState({});
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState("all");
  const toast = useToast();

  const dirty = order.filter((id) => !same(edit[id], saved[id]));

  function change(id, field, value) {
    setEdit((e) => ({ ...e, [id]: { ...e[id], [field]: value } }));
    setErrors((x) => { const n = { ...x }; delete n[id]; return n; });
  }

  async function save(id, quiet) {
    const p = edit[id];
    setBusy((b) => ({ ...b, [id]: true }));
    try {
      const data = await api("/api/admin/products/" + id, {
        price: p.price, stock: p.stock, is_active: p.is_active, flavour_color: p.flavour_color,
      });
      if (!data.ok) throw new Error(data.message);
      setSaved((s) => ({ ...s, [id]: data.product }));
      setEdit((e) => ({ ...e, [id]: { ...data.product } }));
      if (!quiet) toast(p.name + " saved.");
      return true;
    } catch (e) {
      setErrors((x) => ({ ...x, [id]: e.message }));
      toast({ text: p.name + ": " + e.message, tone: "error" });
      return false;
    } finally {
      setBusy((b) => { const n = { ...b }; delete n[id]; return n; });
    }
  }

  async function saveAll() {
    const ids = [...dirty];
    let ok = 0;
    for (const id of ids) if (await save(id, true)) ok++;
    if (ok) toast(ok + " product" + (ok > 1 ? "s" : "") + " saved.");
  }

  function undo(id) {
    setEdit((e) => ({ ...e, [id]: { ...saved[id] } }));
    setErrors((x) => { const n = { ...x }; delete n[id]; return n; });
  }

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return order.filter((id) => {
      const p = saved[id];
      if (needle && !(p.name + " " + p.category).toLowerCase().includes(needle)) return false;
      if (filter === "low") return p.stock > 0 && p.stock <= 10;
      if (filter === "out") return p.stock === 0;
      if (filter === "hidden") return !p.is_active;
      return true;
    });
  }, [order, saved, q, filter]);

  const countOf = (f) => order.filter((id) => {
    const p = saved[id];
    return f === "low" ? p.stock > 0 && p.stock <= 10 : f === "out" ? p.stock === 0 : f === "hidden" ? !p.is_active : true;
  }).length;

  return (
    <>
      <div className="section-head" style={{ marginBottom: 12, flexWrap: "wrap", gap: 12 }}>
        <h1 style={{ fontSize: "1.9rem", margin: 0 }}>Products</h1>
        <label className="rx-search">
          <i className="bi bi-search" aria-hidden="true" />
          <span className="sr-only">Search products</span>
          <input type="search" className="input input-sm" placeholder="Search products..." value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
      </div>
      <nav className="tabs-pills" aria-label="Filter products">
        {FILTERS.map(([k, label]) => (
          <a key={k} href="#" aria-current={filter === k ? "page" : undefined} onClick={(e) => { e.preventDefault(); setFilter(k); }}>
            {label} <span className="muted">{countOf(k)}</span>
          </a>
        ))}
      </nav>
      <div className="card table-wrap">
        <table className="table">
          <thead><tr><th scope="col">Product</th><th scope="col">Sold</th><th scope="col">Rating</th><th scope="col">Price (₹)</th><th scope="col">Stock</th><th scope="col">Colour</th><th scope="col">Live</th><th scope="col"><span className="sr-only">Save</span></th></tr></thead>
          <tbody>
            {shown.map((id) => {
              const p = edit[id], s = saved[id], isDirty = !same(p, s);
              const onKey = (e) => { if (e.key === "Enter") { e.preventDefault(); if (isDirty) save(id); } };
              return (
                <tr key={id} className={isDirty ? "rx-dirty" : undefined}>
                  <td>
                    <div style={{ display: "flex", gap: 12, alignItems: "center" }}>
                      <div className="thumb thumb-sm">{s.image ? <img src={s.image} alt="" loading="lazy" /> : <div className="ph" aria-hidden="true"><div><i className="bi bi-image" /></div></div>}</div>
                      <div><a className="strong" href={s.url}>{s.name}</a><br /><span className="small muted">{s.category}</span>
                        {errors[id] && <><br /><span className="small" style={{ color: "var(--red)" }}>{errors[id]}</span></>}</div>
                    </div>
                  </td>
                  <td className="num">{s.sold}</td>
                  <td>{s.rating ?? "-"}</td>
                  <td>
                    <label className="sr-only" htmlFor={"pr" + id}>Price of {s.name}</label>
                    <input className="input input-sm" id={"pr" + id} type="number" step="0.01" min="0" value={p.price} style={{ width: 110 }}
                      onChange={(e) => change(id, "price", e.target.value)} onKeyDown={onKey} />
                  </td>
                  <td>
                    <div className="rx-stock">
                      <button type="button" aria-label={"One less in stock for " + s.name} onClick={() => change(id, "stock", Math.max(0, (parseInt(p.stock, 10) || 0) - 1))}><i className="bi bi-dash" aria-hidden="true" /></button>
                      <label className="sr-only" htmlFor={"st" + id}>Stock of {s.name}</label>
                      <input className="input input-sm" id={"st" + id} type="number" min="0" value={p.stock} style={{ width: 72 }}
                        onChange={(e) => change(id, "stock", e.target.value === "" ? "" : parseInt(e.target.value, 10))} onKeyDown={onKey} />
                      <button type="button" aria-label={"One more in stock for " + s.name} onClick={() => change(id, "stock", (parseInt(p.stock, 10) || 0) + 1)}><i className="bi bi-plus" aria-hidden="true" /></button>
                    </div>
                    {s.stock === 0 ? <span className="badge b-red" style={{ marginTop: 4 }}>Sold out</span> : s.stock <= 10 ? <span className="badge b-amber" style={{ marginTop: 4 }}>Low</span> : null}
                  </td>
                  <td>
                    <label className="sr-only" htmlFor={"fc" + id}>Page colour in the product book for {s.name}</label>
                    <input id={"fc" + id} type="color" value={p.flavour_color} title="Page colour in the product book" className="rx-color"
                      onChange={(e) => change(id, "flavour_color", e.target.value)} />
                  </td>
                  <td>
                    <label className="rx-switch">
                      <input type="checkbox" checked={!!p.is_active} onChange={(e) => change(id, "is_active", e.target.checked)} />
                      <span aria-hidden="true" /><span className="sr-only">{s.name} is live in the shop</span>
                    </label>
                  </td>
                  <td>
                    <div style={{ display: "flex", gap: 6 }}>
                      <button type="button" className={"btn btn-sm " + (isDirty ? "btn-primary" : "btn-outline")} disabled={!isDirty || busy[id]} onClick={() => save(id)}>
                        {busy[id] ? "Saving..." : isDirty ? "Save" : "Saved"}
                      </button>
                      {isDirty && !busy[id] && <button type="button" className="btn btn-sm btn-ghost" onClick={() => undo(id)} aria-label={"Undo changes to " + s.name}><i className="bi bi-arrow-counterclockwise" aria-hidden="true" /></button>}
                    </div>
                  </td>
                </tr>
              );
            })}
            {!shown.length && <tr><td colSpan={8} className="muted">No products here.</td></tr>}
          </tbody>
        </table>
      </div>
      {dirty.length > 1 && (
        <div className="rx-savebar" role="region" aria-label="Unsaved changes">
          <span>{dirty.length} products have unsaved changes</span>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => dirty.forEach(undo)}>Undo all</button>
          <button type="button" className="btn btn-sm btn-primary" onClick={saveAll}>Save all</button>
        </div>
      )}
    </>
  );
}
