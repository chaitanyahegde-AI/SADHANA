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

  /* Real-photo 360: draws photo N of the set on a canvas; drag turns it, it turns slowly by itself. */
  function seqPlayer(canvas, opts) {
    var ctx = canvas.getContext("2d"), imgs = [], f = 0, raf = 0, last = 0, drag = false, lx = 0, dx = 0, t0 = 0, on = false;
    var auto = opts.autoRotate !== false && !reduce;
    function draw() {
      if (!imgs.length) return;
      var im = imgs[((Math.round(f) % imgs.length) + imgs.length) % imgs.length];
      if (!im.complete || !im.naturalWidth) return;
      var dpr = Math.min(window.devicePixelRatio || 1, 2), w = canvas.clientWidth, h = canvas.clientHeight;
      if (canvas.width !== Math.round(w * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
      var k = Math.min(canvas.width / im.naturalWidth, canvas.height / im.naturalHeight) * 0.92;
      var iw = im.naturalWidth * k, ih = im.naturalHeight * k;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(im, (canvas.width - iw) / 2, (canvas.height - ih) / 2, iw, ih);
    }
    function tick(t) {
      raf = 0; if (!on) return;
      var dt = Math.min(0.05, (t - last) / 1000); last = t;
      if (auto && !drag) f += dt * 10;
      draw();
      if (auto || drag) raf = requestAnimationFrame(tick);
    }
    function kick() { if (!raf && on) { last = performance.now(); raf = requestAnimationFrame(tick); } }
    canvas.addEventListener("pointerdown", function (e) { drag = true; lx = e.clientX; dx = 0; t0 = Date.now(); canvas.setPointerCapture(e.pointerId); kick(); });
    canvas.addEventListener("pointermove", function (e) { if (!drag) return; var d = e.clientX - lx; lx = e.clientX; dx += d; f -= d / 9; draw(); });
    function up() {
      if (!drag) return; drag = false;
      var fling = Math.abs(dx) > canvas.clientWidth * 0.35 || (Math.abs(dx) > 60 && Math.abs(dx) / (Date.now() - t0) > 1.1);
      if (fling && opts.onSwipe) opts.onSwipe(dx < 0 ? 1 : -1);
    }
    canvas.addEventListener("pointerup", up); canvas.addEventListener("pointercancel", up);
    return {
      load: function (frames) {
        // Preload every frame; start drawing as soon as the first one is in.
        imgs = frames.map(function (src, i) { var im = new Image(); im.decoding = "async"; if (i === 0) im.onload = draw; im.src = src; return im; });
        f = 0; on = true; draw(); kick();
      },
      stop: function () { on = false; }
    };
  }

  function startViewer(root, opts, first) {
    var canvasBox = $("[data-spin-canvas]", root), fallback = $("[data-spin-fallback]", root), seqCanvas = $("[data-spin-seq]", root);
    var viewer = null, want = null, no3d = false, seq = null;
    function photo(item) {
      if (!fallback) return;
      if (item.cutout) { fallback.src = item.cutout; fallback.hidden = false; } else { fallback.hidden = true; }
      fallback.classList.remove("swap"); void fallback.offsetWidth; fallback.classList.add("swap");
    }
    function show(item, dir) {
      if (item.frames && item.frames.length && seqCanvas) {
        want = null; canvasBox.hidden = true; if (fallback) fallback.hidden = true;
        seqCanvas.hidden = false; seq = seq || seqPlayer(seqCanvas, opts); seq.load(item.frames);
        seqCanvas.classList.remove("swap"); void seqCanvas.offsetWidth; seqCanvas.classList.add("swap");
        return;
      }
      if (seqCanvas) { seqCanvas.hidden = true; if (seq) seq.stop(); }
      canvasBox.hidden = false;
      if (viewer) { viewer.show(item, dir); return; }
      photo(item); want = item;
      if (no3d) return;
      loadBottle().then(function (B) {
        if (!B.supported()) { no3d = true; return; }
        if (!viewer) { viewer = B.create(canvasBox, opts); root.classList.add("is-3d"); }
        if (want) { viewer.show(want, 0); want = null; if (fallback) fallback.hidden = true; }
      }).catch(function () { no3d = true; /* keep the photo */ });
    }
    show(first, 0);
    return { show: show };
  }

  /* ---------------- carousel ---------------- */
  $$("[data-spin]").forEach(function (root) {
    var items = JSON.parse(($("[data-spin-items]", root) || {}).textContent || "[]");
    if (!items.length) return;
    var index = Math.min(parseInt(root.dataset.start || "0", 10) || 0, items.length - 1);
    var tabs = $$(".spin-strip [role=tab]", root);
    var f = function (k) { return $('[data-f="' + k + '"]', root); };
    var stage = null, busyUntil = 0, dots = $$("[data-dot]", root);
    var pin = root.parentNode && root.parentNode.hasAttribute("data-spin-pin") ? root.parentNode : null;
    var pad = function (n) { return (n < 10 ? "0" : "") + n; };

    function render(item) {
      root.style.setProperty("--flavour", item.color);
      f("count").textContent = pad(index + 1) + " / " + pad(items.length);
      f("category").textContent = item.category;
      f("name").textContent = item.name;
      var ghost = f("ghost"); if (ghost) ghost.textContent = item.name.split(/[ ,]/)[0];
      var qty = f("qty"); if (qty) qty.value = 1;
      dots.forEach(function (d, i) { if (i === index) d.setAttribute("aria-current", "true"); else d.removeAttribute("aria-current"); });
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

    function select(i, dir) {
      index = i;
      render(items[index]);
      if (stage) stage.show(items[index], dir || 0);
    }
    // Pinned (home page): the page scroll decides the bottle; buttons scroll the page to that bottle.
    function pinTop(i) {
      var top = pin.getBoundingClientRect().top + window.pageYOffset, span = pin.offsetHeight - root.offsetHeight;
      return top + span * (items.length > 1 ? i / (items.length - 1) : 0);
    }
    function go(i, dir) {
      if (pin) {
        i = Math.max(0, Math.min(items.length - 1, i));
        window.scrollTo({ top: pinTop(i) + 2, behavior: reduce ? "auto" : "smooth" });
        return;
      }
      var now = Date.now();
      if (now < busyUntil) return;
      busyUntil = now + (reduce ? 120 : 650);
      select((i + items.length) % items.length, dir);
    }
    if (pin) {
      var ticking = false;
      var onScroll = function () {
        ticking = false;
        var span = pin.offsetHeight - root.offsetHeight;
        if (span <= 0) return;
        var p = (window.pageYOffset - (pin.getBoundingClientRect().top + window.pageYOffset)) / span;
        var i = Math.max(0, Math.min(items.length - 1, Math.round(p * (items.length - 1))));
        if (i !== index) select(i, i > index ? 1 : -1);
      };
      window.addEventListener("scroll", function () { if (!ticking) { ticking = true; requestAnimationFrame(onScroll); } }, { passive: true });
    }
    dots.forEach(function (d, i) { d.addEventListener("click", function () { go(i, i > index ? 1 : -1); }); });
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
