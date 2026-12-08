/* Sadhana flavour spin: carousel of 3D bottles + the product page 3D view.
   The heavy 3D file (bottle3d.js) is only loaded when a 3D view comes near the screen. */
(function () {
  "use strict";
  var me = document.currentScript;
  var BOTTLE_SRC = me && me.dataset.bottleSrc;
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  var loading = null;
  function loadBottle() {
    if (window.SadhanaBottle) return Promise.resolve(window.SadhanaBottle);
    if (!loading) {
      loading = new Promise(function (resolve, reject) {
        var s = document.createElement("script");
        s.src = BOTTLE_SRC; s.async = true;
        s.onload = function () { window.SadhanaBottle ? resolve(window.SadhanaBottle) : reject(); };
        s.onerror = reject;
        document.head.appendChild(s);
      });
    }
    return loading;
  }

  /* When it comes near the screen: start the 3D viewer, or show the photo if 3D is not possible. */
  function whenNear(el, fn) {
    if (!("IntersectionObserver" in window)) return fn();
    var io = new IntersectionObserver(function (es) {
      if (es.some(function (e) { return e.isIntersecting; })) { io.disconnect(); fn(); }
    }, { rootMargin: "300px 0px" });
    io.observe(el);
  }

  function startViewer(root, opts, first) {
    var canvasBox = $("[data-spin-canvas]", root), fallback = $("[data-spin-fallback]", root);
    var api = { viewer: null, show: function (item) { showFallback(item); } };
    function showFallback(item) {
      if (!fallback) return;
      if (item.cutout) { fallback.src = item.cutout; fallback.hidden = false; } else { fallback.hidden = true; }
      fallback.classList.remove("swap"); void fallback.offsetWidth; fallback.classList.add("swap");
    }
    showFallback(first);
    loadBottle().then(function (B) {
      if (!B.supported()) return;
      api.viewer = B.create(canvasBox, opts);
      api.viewer.show(first, 0);
      if (fallback) fallback.hidden = true;
      root.classList.add("is-3d");
      api.show = function (item, dir) { api.viewer.show(item, dir); };
    }).catch(function () { /* keep the photo */ });
    return api;
  }

  /* ---------------- carousel ---------------- */
  $$("[data-spin]").forEach(function (root) {
    var items = JSON.parse(($("[data-spin-items]", root) || {}).textContent || "[]");
    if (!items.length) return;
    var index = Math.min(parseInt(root.dataset.start || "0", 10) || 0, items.length - 1);
    var tabs = $$(".spin-strip [role=tab]", root);
    var f = function (k) { return $('[data-f="' + k + '"]', root); };
    var stage = null, busyUntil = 0;
    var pad = function (n) { return (n < 10 ? "0" : "") + n; };

    function render(item) {
      root.style.setProperty("--flavour", item.color);
      f("count").textContent = pad(index + 1) + " / " + pad(items.length);
      f("category").textContent = item.category;
      f("name").textContent = item.name;
      f("notes").textContent = item.notes;
      f("short").textContent = item.short || "";
      f("price").textContent = item.price;
      var mrp = f("mrp"); mrp.textContent = item.mrp || ""; mrp.hidden = !item.mrp;
      f("id").value = item.id;
      f("url").href = item.url;
      var buy = f("buy"); buy.disabled = !item.in_stock;
      buy.querySelector("span").textContent = item.in_stock ? "Add to cart" : "Sold out";
      tabs.forEach(function (t, i) {
        var on = i === index;
        t.setAttribute("aria-selected", on ? "true" : "false"); t.tabIndex = on ? 0 : -1;
        if (on && t.scrollIntoView) {
          var strip = t.parentNode, left = t.offsetLeft - strip.clientWidth / 2 + t.clientWidth / 2;
          strip.scrollTo({ left: left, behavior: reduce ? "auto" : "smooth" });
        }
      });
      var info = $(".spin-info", root);
      info.classList.remove("swap"); void info.offsetWidth; info.classList.add("swap");
      if (root.hasAttribute("data-sync-url") && history.replaceState) {
        var u = new URL(location.href); u.searchParams.set("p", item.slug); history.replaceState(null, "", u);
      }
    }

    function go(i, dir) {
      var now = Date.now();
      if (now < busyUntil) return;
      busyUntil = now + (reduce ? 120 : 650);
      index = (i + items.length) % items.length;
      render(items[index]);
      if (stage) stage.show(items[index], dir || 0);
    }
    var next = function () { go(index + 1, 1); };
    var prev = function () { go(index - 1, -1); };

    $("[data-spin-next]", root).addEventListener("click", next);
    $("[data-spin-prev]", root).addEventListener("click", prev);
    tabs.forEach(function (t, i) {
      t.addEventListener("click", function () { if (i !== index) go(i, i > index ? 1 : -1); });
      t.addEventListener("keydown", function (e) {
        if (e.key === "ArrowRight") { e.preventDefault(); next(); tabs[index].focus(); }
        if (e.key === "ArrowLeft") { e.preventDefault(); prev(); tabs[index].focus(); }
      });
    });

    // Sideways scroll (trackpad / shift+wheel). On the full-screen page, the normal wheel too.
    var acc = 0, anyWheel = root.dataset.wheel === "any";
    root.addEventListener("wheel", function (e) {
      var d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : (anyWheel || e.shiftKey ? e.deltaY : 0);
      if (!d) return;
      if (e.target.closest && e.target.closest(".spin-strip")) return;  // let the strip scroll
      e.preventDefault();
      acc += d;
      if (Math.abs(acc) > 40) { acc > 0 ? next() : prev(); acc = 0; }
    }, { passive: false });

    // Keyboard: arrows while the carousel is focused (anywhere on the full-screen page).
    document.addEventListener("keydown", function (e) {
      if (e.defaultPrevented || /INPUT|TEXTAREA|SELECT/.test((e.target.tagName || ""))) return;
      var inside = root.contains(document.activeElement) || (anyWheel && document.activeElement === document.body);
      if (!inside) return;
      if (e.key === "ArrowRight") { e.preventDefault(); next(); }
      if (e.key === "ArrowLeft") { e.preventDefault(); prev(); }
    });

    // Touch swipe on the text side (the bottle itself handles its own fling).
    var sx = null, sy = 0;
    $(".spin-info", root).addEventListener("pointerdown", function (e) { if (e.pointerType !== "mouse") { sx = e.clientX; sy = e.clientY; } });
    $(".spin-info", root).addEventListener("pointerup", function (e) {
      if (sx === null) return;
      var dx = e.clientX - sx, dy = e.clientY - sy; sx = null;
      if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.5) { dx < 0 ? next() : prev(); }
    });

    whenNear(root, function () {
      stage = startViewer(root, { autoRotate: true, onSwipe: function (dir) { dir > 0 ? next() : prev(); } }, items[index]);
    });
  });

  /* ---------------- product page 3D view ---------------- */
  $$("[data-bottle]").forEach(function (box) {
    var item = JSON.parse(box.dataset.bottle);
    whenNear(box, function () { startViewer(box, { autoRotate: true }, item); });
  });
  // /product/<slug>#3d opens the 3D tab directly.
  if (location.hash === "#3d") { var t = document.getElementById("t-3d"); if (t) t.click(); }
})();
