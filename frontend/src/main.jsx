// Mounts the React screens on the pages that ask for them:
//   <div data-react="cart|orders|products|customers|chat|inbox" data-csrf="...">  server HTML fallback  </div>
//   <script type="application/json" data-react-data>{...}</script>   right after it
// If this script fails to load, the server-rendered page inside the div keeps working.
import { createRoot } from "react-dom/client";
import { setCsrf } from "./api.js";
import { ToastHost } from "./Toast.jsx";
import Cart from "./Cart.jsx";
import Orders from "./admin/Orders.jsx";
import Products from "./admin/Products.jsx";
import Customers from "./admin/Customers.jsx";
import Chat from "./Chat.jsx";
import Inbox from "./admin/Inbox.jsx";

const SCREENS = { cart: Cart, orders: Orders, products: Products, customers: Customers, chat: Chat, inbox: Inbox };

function boot() {
  document.querySelectorAll("[data-react]").forEach((el) => {
    const Screen = SCREENS[el.dataset.react];
    const dataEl = el.nextElementSibling;
    if (!Screen || !dataEl || !dataEl.hasAttribute("data-react-data")) return;
    let initial;
    try { initial = JSON.parse(dataEl.textContent); } catch (e) { return; }
    setCsrf(el.dataset.csrf);
    el.classList.add("rx-root");
    createRoot(el).render(<ToastHost><Screen initial={initial} /></ToastHost>);
  });
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
else boot();
