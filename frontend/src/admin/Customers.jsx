import { useMemo, useState } from "react";

const FILTERS = [["all", "All"], ["account", "Accounts"], ["guest", "Guests"], ["wa", "WhatsApp opted in"]];
const COLS = [["name", "Customer"], ["email", "Contact"], [null, "Type"], [null, "WhatsApp"], ["orders", "Orders"], ["spent", "Spent"], ["joined", "Joined"]];

function csvCell(v) {
  const s = String(v ?? "");
  return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}

export default function Customers({ initial }) {
  const users = initial.users;
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState("all");
  const [sort, setSort] = useState({ key: "joined", dir: -1 });

  const pass = (u, f) => f === "account" ? u.account : f === "guest" ? !u.account : f === "wa" ? u.wa : true;

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const rows = users.filter((u) => pass(u, filter) && (!needle || (u.name + " " + u.email + " " + u.phone).toLowerCase().includes(needle)));
    const { key, dir } = sort;
    return [...rows].sort((a, b) => {
      const x = a[key] ?? "", y = b[key] ?? "";
      return (typeof x === "number" ? x - y : String(x).localeCompare(String(y))) * dir;
    });
  }, [users, q, filter, sort]);

  function exportCsv() {
    const head = ["Name", "Email", "Phone", "Type", "WhatsApp", "Orders", "Spent (INR)", "Joined"];
    const rows = shown.map((u) => [u.name, u.email, u.phone, u.account ? "Account" : "Guest", u.wa ? "Yes" : "No", u.orders, u.spent, (u.joined || "").slice(0, 10)]);
    const csv = [head, ...rows].map((r) => r.map(csvCell).join(",")).join("\r\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(["\ufeff" + csv], { type: "text/csv" }));
    a.download = "sadhana-customers.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  const clickSort = (key) => setSort((s) => ({ key, dir: s.key === key ? -s.dir : key === "name" || key === "email" ? 1 : -1 }));

  return (
    <>
      <div className="section-head" style={{ marginBottom: 12, flexWrap: "wrap", gap: 12 }}>
        <h1 style={{ fontSize: "1.9rem", margin: 0 }}>Customers</h1>
        <div className="rx-tools">
          <span className="badge badge-brand">{initial.subscribers} newsletter subscriber{initial.subscribers === 1 ? "" : "s"}</span>
          <label className="rx-search">
            <i className="bi bi-search" aria-hidden="true" />
            <span className="sr-only">Search customers</span>
            <input type="search" className="input input-sm" placeholder="Name, email, phone..." value={q} onChange={(e) => setQ(e.target.value)} />
          </label>
          <button type="button" className="btn btn-sm btn-outline" onClick={exportCsv} disabled={!shown.length}>
            <i className="bi bi-download" aria-hidden="true" /> Export CSV
          </button>
        </div>
      </div>
      <nav className="tabs-pills" aria-label="Filter customers">
        {FILTERS.map(([k, label]) => (
          <a key={k} href="#" aria-current={filter === k ? "page" : undefined} onClick={(e) => { e.preventDefault(); setFilter(k); }}>
            {label} <span className="muted">{users.filter((u) => pass(u, k)).length}</span>
          </a>
        ))}
      </nav>
      <div className="card table-wrap">
        <table className="table">
          <thead><tr>
            {COLS.map(([key, label]) => (
              <th key={label} scope="col" aria-sort={key && sort.key === key ? (sort.dir > 0 ? "ascending" : "descending") : undefined}>
                {key ? (
                  <button type="button" className="rx-sort" onClick={() => clickSort(key)}>
                    {label} <i className={"bi " + (sort.key !== key ? "bi-arrow-down-up" : sort.dir > 0 ? "bi-arrow-up" : "bi-arrow-down")} aria-hidden="true" />
                  </button>
                ) : label}
              </th>
            ))}
          </tr></thead>
          <tbody>
            {shown.map((u) => (
              <tr key={u.id}>
                <td className="strong">{u.name || "-"}</td>
                <td className="small">{u.email && <a href={"mailto:" + u.email}>{u.email}</a>}<br />{u.phone}</td>
                <td>{u.account ? <span className="badge b-blue">Account</span> : <span className="badge b-neutral">Guest</span>}</td>
                <td>{u.wa ? <span className="badge b-green">Opted in</span> : <span className="badge b-neutral">No</span>}</td>
                <td className="num">{u.orders}</td>
                <td className="num">{u.spent_label}</td>
                <td>{u.joined_label}</td>
              </tr>
            ))}
            {!shown.length && <tr><td colSpan={7} className="muted">{users.length ? "No customers match." : "No customers yet."}</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="small muted" style={{ marginTop: 8 }}>Showing {shown.length} of {users.length}.</p>
    </>
  );
}
