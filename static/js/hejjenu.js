/* /hejjenu: add to cart without leaving the page, and the phone buy bar.
   Without this script the buttons still work: they post to /cart/add and come back here. */
(function () {
  "use strict";

  function updateCount(n) {
    var cart = document.querySelector('.nav-actions a[href="/cart"]');
    if (!cart || typeof n !== "number") return;
    var pill = cart.querySelector(".count-pill");
    if (!pill) { pill = document.createElement("span"); pill.className = "count-pill"; cart.appendChild(pill); }
    pill.textContent = n;
    cart.setAttribute("aria-label", "Cart, " + n + " items");
    var menu = document.querySelector('.mobile-menu a[href="/cart"]');
    if (menu) menu.textContent = "Cart (" + n + ")";
  }

  function say(note, text, withLink) {
    if (!note) return;
    note.textContent = text;
    if (!withLink) return;
    var link = document.createElement("a");
    link.href = "/cart"; link.textContent = "View cart";
    note.appendChild(document.createTextNode(" "));
    note.appendChild(link);
  }

  [].forEach.call(document.querySelectorAll("[data-hj-cart]"), function (form) {
    form.addEventListener("submit", function (e) {
      if (!window.fetch) return;
      e.preventDefault();
      var btn = form.querySelector("button[type=submit]"), note = form.querySelector(".hj-note");
      if (btn.disabled) return;
      btn.disabled = true;
      fetch(form.action, { method: "POST", body: new FormData(form), credentials: "same-origin",
                           headers: { "X-Requested-With": "fetch" } })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(function (data) { updateCount(data.count); say(note, "Added.", true); })
        .catch(function () { say(note, "Not added. Please reload the page and try again."); })
        .then(function () { btn.disabled = false; });
    });
  });

  /* The bar shows only while neither of the page's own buy buttons is on screen. */
  var bar = document.querySelector("[data-hj-bar]");
  var watched = [].slice.call(document.querySelectorAll("[data-hj-watch]"));
  if (bar && watched.length && "IntersectionObserver" in window) {
    var seen = new Map();
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) { seen.set(en.target, en.isIntersecting); });
      var last = watched[watched.length - 1].getBoundingClientRect();
      bar.hidden = watched.some(function (f) { return seen.get(f); }) || last.bottom < 0;
    });
    watched.forEach(function (f) { io.observe(f); });
  }
})();
