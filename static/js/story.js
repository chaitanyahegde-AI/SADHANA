/* Our Story: a pinned canvas that plays the honey film as you scroll (forward and back).
   Frame 1 shows at once; the rest preload behind a slim bar. Reduced motion or no
   film yet: the plain stills in the page are shown instead and nothing here runs
   except the Add to cart helper. */
(function () {
  "use strict";
  var root = document.getElementById("story");
  if (!root) return;

  var header = document.querySelector(".site-header");   // the story sits just under the header
  if (header) document.documentElement.style.setProperty("--hdr", header.offsetHeight + "px");
  setupCart();
  if (!document.documentElement.classList.contains("story-motion")) return;
  if (!window.gsap || !window.ScrollTrigger) { fallBack(); return; }

  var frames = JSON.parse(root.getAttribute("data-frames") || "{}");
  var portrait = matchMedia("(orientation: portrait)").matches;
  var version = (portrait && frames.mobile) || !frames.desktop ? "mobile" : "desktop";
  var info = frames[version];
  if (!info || !info.count) { fallBack(); return; }

  var count = info.count;
  var base = root.getAttribute("data-base") + version + "/";
  var stage = root.querySelector(".story-stage");
  var canvas = root.querySelector(".story-canvas");
  var ctx = canvas.getContext("2d", { alpha: false });
  var bar = root.querySelector(".story-progress");
  var barFill = bar.querySelector("span");
  var lines = [].slice.call(root.querySelectorAll("[data-scene]"));
  var scenes = lines.length;                       // 4 lines + the product card
  var hint = root.querySelector(".story-hint");
  var images = new Array(count);
  var loaded = 0, current = -1, scene = 0;

  function src(i) { return base + "f" + String(i + 1).padStart(3, "0") + ".webp?v=" + (frames.rev || 1); }

  /* ---- canvas size: crisp but light (cap the pixel ratio on phones) ---- */
  function resize() {
    var dpr = Math.min(window.devicePixelRatio || 1, portrait ? 1.5 : 2);
    var w = stage.clientWidth, h = stage.clientHeight;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    current = -1;
    draw(target());
  }

  function nearestLoaded(i) {
    for (var d = 0; d < count; d++) {
      if (i - d >= 0 && images[i - d] && images[i - d].complete && images[i - d].naturalWidth) return images[i - d];
      if (i + d < count && images[i + d] && images[i + d].complete && images[i + d].naturalWidth) return images[i + d];
    }
    return null;
  }

  function draw(i) {
    var img = nearestLoaded(i);
    if (!img) return;
    var cw = canvas.width, ch = canvas.height;
    var s = Math.max(cw / img.naturalWidth, ch / img.naturalHeight);   // cover
    var w = img.naturalWidth * s, h = img.naturalHeight * s;
    ctx.drawImage(img, (cw - w) / 2, (ch - h) / 2, w, h);
    current = i;
  }

  /* ---- loading: frame 1 first (already on screen), then the rest ---- */
  function load(i) {
    return new Promise(function (done) {
      var img = new Image();
      img.decoding = "async";
      img.onload = img.onerror = function () {
        loaded++;
        barFill.style.width = Math.round((loaded / count) * 100) + "%";
        if (i === Math.round(state.f) || current < 0) draw(Math.round(state.f));
        done();
      };
      img.src = src(i);
      images[i] = img;
    });
  }

  function preload() {
    var order = [];
    for (var step = 16; step >= 1; step = step >> 1)      // a coarse pass first, so scrubbing
      for (var i = 0; i < count; i += step)               // early still shows nearby frames
        if (order.indexOf(i) < 0) order.push(i);
    var next = 0, running = 0, limit = 6;
    return new Promise(function (finish) {
      (function pump() {
        if (next >= order.length && running === 0) return finish();
        while (running < limit && next < order.length) {
          running++;
          load(order[next++]).then(function () { running--; pump(); });
        }
      })();
    });
  }

  /* ---- scroll ---- */
  var state = { f: 0 };
  function target() { return Math.round(state.f); }

  function setScene(progress) {
    var s = Math.min(scenes - 1, Math.floor(progress * scenes * 0.999));
    if (s === scene) return;
    scene = s;
    lines.forEach(function (el, n) { el.classList.toggle("is-on", n === s); });
  }

  gsap.registerPlugin(ScrollTrigger);
  ScrollTrigger.config({ ignoreMobileResize: true });

  var lenis = null;
  if (window.Lenis) {
    lenis = new Lenis({ lerp: 0.1, smoothWheel: true });
    lenis.on("scroll", ScrollTrigger.update);
    gsap.ticker.add(function (t) { lenis.raf(t * 1000); });
    gsap.ticker.lagSmoothing(0);
  }

  gsap.to(state, {
    f: count - 1,
    ease: "none",
    scrollTrigger: {
      trigger: root,
      start: "top top",
      end: "+=" + scenes * 100 + "%",
      pin: stage,
      scrub: lenis ? true : 0.4,
      onUpdate: function (self) {
        setScene(self.progress);
        if (hint && self.progress > 0.02) { hint.classList.add("is-gone"); }
      }
    },
    onUpdate: function () {
      var i = target();
      if (i !== current) draw(i);
    }
  });

  // frame 1 is the poster already on screen: use it straight away
  var poster = root.querySelector(".story-poster img");
  images[0] = poster;
  if (poster.complete) { loaded++; resize(); } else poster.addEventListener("load", function () { loaded++; resize(); }, { once: true });
  window.addEventListener("resize", function () { portrait = matchMedia("(orientation: portrait)").matches; resize(); });
  resize();
  preload().then(function () {
    bar.classList.add("is-done");
    root.classList.add("is-ready");
  });

  // links to #shop etc. scroll smoothly through Lenis
  if (lenis) {
    document.addEventListener("click", function (e) {
      var a = e.target.closest && e.target.closest('a[href^="#"]');
      if (!a || a.getAttribute("href").length < 2) return;
      var el = document.querySelector(a.getAttribute("href"));
      if (el) { e.preventDefault(); lenis.scrollTo(el, { offset: -80 }); }
    });
  }

  function fallBack() { document.documentElement.classList.remove("story-motion"); }

  /* ---- Add to cart without leaving the page (uses the shop's own /cart/add) ---- */
  function setupCart() {
    [].forEach.call(document.querySelectorAll("[data-story-cart]"), function (form) {
      var price = form.querySelector("[data-story-price]");
      form.addEventListener("change", function (e) {
        if (e.target.name === "product_id" && e.target.dataset.price && price) price.textContent = e.target.dataset.price;
      });
      form.addEventListener("submit", function (e) {
        if (!window.fetch) return;
        e.preventDefault();
        var btn = form.querySelector("button[type=submit]");
        var note = form.querySelector(".story-added");
        if (btn) btn.disabled = true;
        fetch(form.action, { method: "POST", body: new FormData(form), credentials: "same-origin",
                             headers: { "X-Requested-With": "fetch" } })
          .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
          .then(function (data) {
            updateCount(data.count);
            if (note) note.innerHTML = 'Added to your cart. <a href="/cart">View cart</a>';
          })
          .catch(function () { form.submit(); })
          .then(function () { if (btn) btn.disabled = false; });
      });
    });
  }

  function updateCount(n) {
    var cart = document.querySelector('.nav-actions a[href="/cart"]');
    if (!cart || typeof n !== "number") return;
    var pill = cart.querySelector(".count-pill");
    if (!pill) { pill = document.createElement("span"); pill.className = "count-pill"; cart.appendChild(pill); }
    pill.textContent = n;
    cart.setAttribute("aria-label", "Cart, " + n + " items");
  }
})();
