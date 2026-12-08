/* Sadhana product book: photo on the left page, details on the right.
   Scrolling turns the page. Arrow keys, the buttons and the contents list jump to a page.
   The pages are plain HTML in .book-pages; this script moves them into the book's four slots:
     left  = photo of page k        right = details of page k+1
     front = details of page k      back  = photo of page k+1   (front/back = the page being turned)
   On phones the book is a single page: front = page k, right = page k+1. */
(function () {
  "use strict";
  var wrap = document.querySelector("[data-book]");
  if (!wrap) return;
  var $ = function (s, r) { return (r || wrap).querySelector(s); };
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var phone = window.matchMedia("(max-width: 860px)");
  var stage = $("[data-book-stage]"), book = $("[data-book-el]");
  var count = $("[data-book-count]"), bar = $("[data-book-bar]"), hint = $("[data-book-hint]");
  var prevBtn = $("[data-book-prev]"), nextBtn = $("[data-book-next]");
  var slots = {};
  ["left", "right", "front", "back"].forEach(function (k) { slots[k] = $('[data-slot="' + k + '"]', book); });

  var pages = [].slice.call(wrap.querySelectorAll(".spread")).map(function (s) {
    var photo = s.querySelector(".pg-photo"), info = s.querySelector(".pg-info");
    photo._home = s; info._home = s;
    return { photo: photo, info: info, color: s.dataset.color, label: s.dataset.label, spread: s };
  });
  var n = pages.length;
  if (!n) return;
  wrap.classList.add("book-on");

  var step = 0, stick = 0, curK = -1, curPhone = null, shown = -1, raf = 0;

  function eager(i) {
    var p = pages[i];
    if (p) [].forEach.call(p.photo.querySelectorAll("img"), function (im) { im.loading = "eager"; });
  }

  function assign(k) {
    if (k === curK && phone.matches === curPhone) return;
    curK = k; curPhone = phone.matches;
    var a = pages[k], b = pages[k + 1];
    var want = curPhone
      ? { left: [], right: b ? [b.photo, b.info] : [], front: [a.photo, a.info], back: [] }
      : { left: [a.photo], right: b ? [b.info] : [], front: [a.info], back: b ? [b.photo] : [] };
    Object.keys(slots).forEach(function (key) {
      [].slice.call(slots[key].children).forEach(function (c) { if (want[key].indexOf(c) < 0 && c._home) c._home.appendChild(c); });
    });
    Object.keys(slots).forEach(function (key) { want[key].forEach(function (node) { slots[key].appendChild(node); }); });
    book.classList.toggle("is-last", !b);
    eager(k); eager(k + 1); eager(k + 2);
  }

  // Page scroll position at which the book is pinned under the header.
  function top() { return wrap.getBoundingClientRect().top + window.pageYOffset - stick; }

  function measure() {
    step = Math.round(window.innerHeight * 0.85);
    stick = parseFloat(getComputedStyle(stage).top) || 0;
    wrap.style.height = (stage.offsetHeight + (n - 1) * step) + "px";
  }

  function progress() {
    return Math.max(0, Math.min(n - 1, (window.pageYOffset - top()) / step));
  }

  function update() {
    raf = 0;
    var p = progress(), k = Math.min(n - 1, Math.floor(p)), t = k === n - 1 ? 0 : p - k;
    // Rest a little at each page, then turn.
    var u = Math.max(0, Math.min(1, (t - 0.1) / 0.8));
    var e = reduce ? (u < 0.5 ? 0 : 1) : (u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2);
    assign(k);
    book.style.setProperty("--turn", e.toFixed(4));
    var s = e > 0.5 && k + 1 < n ? k + 1 : k;
    if (s !== shown) {
      shown = s;
      stage.style.setProperty("--tint", pages[s].color);
      count.textContent = pages[s].label;
      bar.style.width = (n > 1 ? (s / (n - 1)) * 100 : 100) + "%";
      prevBtn.disabled = s === 0;
      nextBtn.disabled = s === n - 1;
    }
    if (hint) hint.classList.toggle("gone", p > 0.25);
  }
  function queue() { if (!raf) raf = requestAnimationFrame(update); }

  function goTo(i) {
    i = Math.max(0, Math.min(n - 1, i));
    window.scrollTo({ top: top() + i * step + 1, behavior: reduce ? "auto" : "smooth" });
  }

  // When the reader stops half-way through a turn, finish (or undo) it.
  var idle = 0;
  window.addEventListener("scroll", function () {
    queue();
    clearTimeout(idle);
    idle = setTimeout(function () {
      var p = progress(), f = p - Math.floor(p);
      var r = wrap.getBoundingClientRect();
      if (r.top > stick + 1 || r.bottom < window.innerHeight) return;   // only while the book fills the screen
      if (f > 0.04 && f < 0.96) goTo(Math.round(p));
    }, 220);
  }, { passive: true });

  window.addEventListener("resize", function () { measure(); queue(); });
  if (phone.addEventListener) phone.addEventListener("change", function () { curK = -1; measure(); queue(); });

  prevBtn.addEventListener("click", function () { goTo(shown - 1); });
  nextBtn.addEventListener("click", function () { goTo(shown + 1); });
  wrap.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("[data-goto]");
    if (a) { e.preventDefault(); goTo(parseInt(a.dataset.goto, 10)); }
  });
  document.addEventListener("keydown", function (e) {
    if (e.defaultPrevented || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName || "")) return;
    var r = wrap.getBoundingClientRect();
    if (r.top > stick + 2 || r.bottom < window.innerHeight - 2) return;
    if (e.key === "ArrowRight") { e.preventDefault(); goTo(shown + 1); }
    if (e.key === "ArrowLeft") { e.preventDefault(); goTo(shown - 1); }
  });

  /* Add to cart without leaving the book. */
  wrap.addEventListener("submit", function (e) {
    var f = e.target.closest && e.target.closest("[data-quick-add]");
    if (!f || !window.fetch || !window.FormData) return;
    e.preventDefault();
    var btn = f.querySelector(".pg-add"), label = btn.querySelector("span"), was = label.textContent;
    btn.disabled = true;
    fetch(f.action, { method: "POST", body: new FormData(f), credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) {
        var cart = document.querySelector('.site-header a[href$="/cart"]');
        if (cart) {
          var pill = cart.querySelector(".count-pill");
          if (!pill) { pill = document.createElement("span"); pill.className = "count-pill"; cart.appendChild(pill); }
          pill.textContent = d.count;
          cart.setAttribute("aria-label", "Cart, " + d.count + " items");
          cart.classList.remove("bump"); void cart.offsetWidth; cart.classList.add("bump");
        }
        btn.classList.add("done"); label.textContent = "Added";
        setTimeout(function () { btn.classList.remove("done"); label.textContent = was; btn.disabled = false; }, 1800);
      })
      .catch(function () { btn.disabled = false; f.submit(); });
  });

  measure();
  update();
  // Opened with #page-3 (for example from a link): go to that page.
  var m = /^#page-(\d+)$/.exec(location.hash);
  if (m) goTo(parseInt(m[1], 10));
})();
