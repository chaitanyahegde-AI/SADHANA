// Small fetch helper: same-origin session cookie + the page's CSRF token.
let csrf = "";
export function setCsrf(token) { csrf = token || ""; }

export async function api(url, body) {
  const opts = { credentials: "same-origin", headers: { Accept: "application/json" } };
  if (body !== undefined) {
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.headers["X-CSRF-Token"] = csrf;
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(url, opts);
  } catch (e) {
    throw new Error("No connection. Check your internet and try again.");
  }
  let data = null;
  try { data = await res.json(); } catch (e) { /* not JSON */ }
  if (res.status === 401) throw new Error((data && data.error) || "Please sign in again.");
  if (res.status === 400 && !data) throw new Error("Your session expired. Please reload the page.");
  if (!res.ok && !(data && "ok" in data)) throw new Error((data && (data.message || data.error)) || "Something went wrong. Please try again.");
  return data;
}

// Keep the header bag count in step with the cart.
export function setBagCount(n) {
  const bag = document.querySelector('a.icon-btn[href$="/cart"]');
  if (!bag) return;
  let pill = bag.querySelector(".count-pill");
  if (!n) { if (pill) pill.remove(); bag.setAttribute("aria-label", "Cart, 0 items"); return; }
  if (!pill) { pill = document.createElement("span"); pill.className = "count-pill"; bag.appendChild(pill); }
  if (pill.textContent !== String(n)) {
    pill.textContent = n;
    pill.classList.remove("bump"); void pill.offsetWidth; pill.classList.add("bump");
  }
  bag.setAttribute("aria-label", "Cart, " + n + " items");
}
