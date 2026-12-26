/* Sadhana: small, dependency-free UI + animation helpers. */
(function () {
  "use strict";
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  /* ---- <form data-confirm="Sure?"> asks first; <select data-autosubmit> sends its form when changed.
     Listeners sit on the page itself, so they also work for content added later. */
  document.addEventListener("submit", function (e) {
    var q = e.target.getAttribute("data-confirm");
    if (q && !window.confirm(q)) e.preventDefault();
  });
  document.addEventListener("change", function (e) {
    if (e.target.hasAttribute("data-autosubmit")) e.target.form.submit();
  });

  /* ---- Reading progress bar */
  var bar = document.querySelector(".reading-bar");
  if (bar) {
    var onScroll = function () {
      var h = document.documentElement.scrollHeight - innerHeight;
      bar.style.transform = "scaleX(" + (h > 0 ? Math.min(1, scrollY / h) : 0) + ")";
    };
    addEventListener("scroll", onScroll, { passive: true }); onScroll();
  }

  /* ---- Headline word pop-in: <h1 class="words">..</h1> */
  $$(".words").forEach(function (el) {
    var i = 0;
    (function split(node) {
      Array.prototype.slice.call(node.childNodes).forEach(function (child) {
        if (child.nodeType === 3) {
          var frag = document.createDocumentFragment();
          child.textContent.split(/(\s+)/).forEach(function (part) {
            if (!part) return;
            if (/^\s+$/.test(part)) { frag.appendChild(document.createTextNode(part)); return; }
            var s = document.createElement("span");
            s.className = "w"; s.style.setProperty("--i", i++); s.textContent = part;
            frag.appendChild(s);
          });
          child.replaceWith(frag);
        } else if (child.nodeType === 1 && !child.classList.contains("grad-text")) {
          split(child);
        } else if (child.nodeType === 1) {
          child.classList.add("w"); child.style.setProperty("--i", i++);
        }
      });
    })(el);
    el.dataset.words = i;
  });

  /* ---- Count-up: <span data-count="1234" data-decimals="1" data-prefix="₹"> */
  function fmt(n, dec, indian) {
    var s = n.toFixed(dec);
    var parts = s.split("."), int = parts[0];
    if (indian && int.length > 3) {
      var last = int.slice(-3), rest = int.slice(0, -3);
      int = rest.replace(/\B(?=(\d{2})+(?!\d))/g, ",") + "," + last;
    } else if (!indian) { int = int.replace(/\B(?=(\d{3})+(?!\d))/g, ","); }
    return int + (parts[1] ? "." + parts[1] : "");
  }
  function countUp(el) {
    var target = parseFloat(el.dataset.count) || 0, dec = parseInt(el.dataset.decimals || "0", 10);
    var pre = el.dataset.prefix || "", suf = el.dataset.suffix || "", indian = el.dataset.indian !== "0";
    var noSep = el.dataset.plain === "1";
    var show = function (v) { el.textContent = pre + (noSep ? v.toFixed(dec) : fmt(v, dec, indian)) + suf; };
    if (reduce) return show(target);
    var start = null, dur = 1400;
    requestAnimationFrame(function step(t) {
      if (!start) start = t;
      var p = Math.min(1, (t - start) / dur), e = 1 - Math.pow(1 - p, 3);
      show(target * e);
      if (p < 1) requestAnimationFrame(step);
    });
  }

  /* ---- Reveal on scroll (+ triggers count-up, words, chips) */
  function activate(el) {
    el.classList.add("in");
    if (el.dataset.count !== undefined) countUp(el);
    $$("[data-count]", el).forEach(countUp);
  }
  var targets = $$(".reveal, .words, .fade-up, [data-count], .chip.pop, .stagger");
  $$(".stagger").forEach(function (group) {
    $$(".reveal", group).forEach(function (child, i) { child.style.setProperty("--d", (i * 90) + "ms"); });
  });
  if (reduce || !("IntersectionObserver" in window)) {
    targets.forEach(activate);
  } else {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (en.isIntersecting) { activate(en.target); io.unobserve(en.target); }
      });
    }, { threshold: 0.15, rootMargin: "0px 0px -40px 0px" });
    targets.forEach(function (el) {
      if (el.matches(".stagger")) return;
      if (el.dataset.count !== undefined && el.closest(".reveal")) return; // counted with its parent
      io.observe(el);
    });
  }
  // Hero sequence: words first, then paragraph/buttons/chips.
  $$(".hero-seq").forEach(function (hero) {
    var words = parseInt((hero.querySelector(".words") || {}).dataset ? hero.querySelector(".words").dataset.words : 0, 10) || 0;
    var base = reduce ? 0 : words * 70 + 250;
    $$(".fade-up", hero).forEach(function (el, i) { el.style.setProperty("--d", (base + i * 120) + "ms"); });
    $$(".chip.pop", hero).forEach(function (el, i) { el.style.animationDelay = (base + 400 + i * 260) + "ms, " + (base + 1000 + i * 260) + "ms"; });
  });

  /* ---- Connected steps: fill line with scroll, light up dots */
  $$(".steps").forEach(function (wrap) {
    var line = wrap.querySelector(".steps-line"), steps = $$(".step", wrap);
    if (!line) return;
    var update = function () {
      var r = wrap.getBoundingClientRect(), vh = innerHeight;
      var p = reduce ? 1 : Math.max(0, Math.min(1, (vh * 0.75 - r.top) / (r.height * 0.9)));
      line.style.setProperty("--p", p);
      steps.forEach(function (s, i) {
        var at = steps.length > 1 ? i / (steps.length - 1) : 0;
        s.classList.toggle("on", p >= at - 0.001 && p > 0);
      });
    };
    addEventListener("scroll", update, { passive: true }); addEventListener("resize", update); update();
  });

  /* ---- Mobile menu */
  $$("[data-toggle]").forEach(function (btn) {
    var target = document.getElementById(btn.getAttribute("data-toggle"));
    var backdrop = document.querySelector(".drawer-backdrop");
    if (!target) return;
    var set = function (open) {
      target.classList.toggle("open", open);
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      if (backdrop && target.classList.contains("filters")) backdrop.classList.toggle("open", open);
    };
    btn.addEventListener("click", function () { set(!target.classList.contains("open")); });
    $$("[data-close='" + target.id + "']").forEach(function (c) { c.addEventListener("click", function () { set(false); }); });
    if (backdrop) backdrop.addEventListener("click", function () { set(false); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") set(false); });
  });

  /* ---- Flash close + auto hide */
  $$(".flash").forEach(function (f) {
    var close = function () { f.remove(); };
    var b = f.querySelector("button"); if (b) b.addEventListener("click", close);
    setTimeout(close, 6000);
  });

  /* ---- Quantity steppers */
  $$(".qty").forEach(function (q) {
    var input = q.querySelector("input");
    $$("button", q).forEach(function (b) {
      b.addEventListener("click", function () {
        var v = (parseInt(input.value, 10) || 1) + parseInt(b.dataset.step, 10);
        var min = parseInt(input.min || "1", 10), max = parseInt(input.max || "50", 10);
        input.value = Math.max(min, Math.min(max, v));
        input.dispatchEvent(new Event("change", { bubbles: true }));
      });
    });
  });
  $$("form[data-autosubmit] input").forEach(function (i) {
    i.addEventListener("change", function () { i.form.submit(); });
  });

  /* ---- Add to cart without leaving the page: <form data-add>. "Buy now" and no-JavaScript still go the normal way. */
  var bag = document.querySelector('.nav-actions a[href="/cart"]'), tab = document.querySelector("[data-tab-cart]"), toastTimer;
  function setPill(link, n) {
    var pill = link.querySelector(".count-pill");
    if (!pill) { pill = document.createElement("span"); pill.className = "count-pill"; link.appendChild(pill); }
    if (pill.textContent !== String(n)) pill.textContent = n;
    pill.hidden = !+n;
  }
  function toast(text, withCart) {
    var old = document.querySelector(".toast"); if (old) old.remove();
    var t = document.createElement("div"); t.className = "toast"; t.setAttribute("role", "status"); t.textContent = text;
    if (withCart) { var a = document.createElement("a"); a.href = "/cart"; a.textContent = "View cart"; t.appendChild(a); }
    document.body.appendChild(t);
    clearTimeout(toastTimer); toastTimer = setTimeout(function () { t.remove(); }, 5000);
  }
  if (bag && tab && window.MutationObserver) {            // the phone's tab bar always shows the header's number
    new MutationObserver(function () {
      var pill = bag.querySelector(".count-pill"); setPill(tab, pill && !pill.hidden ? pill.textContent : 0);
    }).observe(bag, { childList: true, subtree: true, characterData: true });
  }
  $$("form[data-add]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (!window.fetch || (e.submitter && e.submitter.name === "buy_now")) return;
      e.preventDefault();
      var btn = e.submitter || form.querySelector("[type=submit]");
      if (btn.classList.contains("is-busy")) return;
      btn.classList.add("is-busy");
      fetch(form.action, { method: "POST", body: new FormData(form), credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(function (d) { if (bag) { setPill(bag, d.count); bag.setAttribute("aria-label", "Cart, " + d.count + " items"); } toast("Added to your cart", true); })
        .catch(function () { toast("Not added. Please reload the page."); })
        .then(function () { btn.classList.remove("is-busy"); });
    });
  });

  /* ---- Phone buy bar: only while the page's own button is off screen */
  var buybar = document.querySelector("[data-buybar]"), buyForm = document.getElementById("buy");
  if (buybar && buyForm && "IntersectionObserver" in window) {
    new IntersectionObserver(function (en) { buybar.hidden = en[0].isIntersecting; }).observe(buyForm);
  }

  /* ---- Gallery thumbnails */
  $$("[data-gallery]").forEach(function (g) {
    var main = g.querySelector(".gallery-main img");
    $$(".thumbs button", g).forEach(function (b) {
      b.addEventListener("click", function () {
        if (main) { main.src = b.dataset.src; }
        $$(".thumbs button", g).forEach(function (x) { x.setAttribute("aria-current", x === b ? "true" : "false"); });
      });
    });
  });

  /* ---- Tabs */
  $$("[role=tablist]").forEach(function (list) {
    var tabs = $$("[role=tab]", list);
    tabs.forEach(function (t) {
      t.addEventListener("click", function () {
        tabs.forEach(function (x) {
          var on = x === t;
          x.setAttribute("aria-selected", on ? "true" : "false");
          x.tabIndex = on ? 0 : -1;
          document.getElementById(x.getAttribute("aria-controls")).hidden = !on;
        });
      });
      t.addEventListener("keydown", function (e) {
        var i = tabs.indexOf(t);
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
          var n = tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
          n.focus(); n.click();
        }
      });
    });
  });

  /* ---- PIN code delivery estimate */
  $$("[data-pincode]").forEach(function (form) {
    var out = form.parentNode.querySelector("[data-pincode-out]");
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var pin = form.querySelector("input").value;
      fetch("/api/delivery-estimate?pincode=" + encodeURIComponent(pin))
        .then(function (r) { return r.json(); })
        .then(function (d) {
          out.className = "small " + (d.ok ? "muted" : "oos");
          out.textContent = d.ok
            ? "Delivery to " + d.zone + " by " + d.from + " to " + d.to + " (express: by " + d.express + ")."
            : d.error;
        })
        .catch(function () { out.textContent = "Could not check right now. Please try again."; });
    });
  });

  /* ---------- Android app (installable website) ---------- */
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () { navigator.serviceWorker.register("/sw.js").catch(function () {}); });
  }
  var q = function (sel) { return Array.prototype.slice.call(document.querySelectorAll(sel)); };
  var standalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
  var ua = navigator.userAgent || "";
  var isIOS = /iphone|ipad|ipod/i.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
  var isPhone = /android|iphone|ipad|ipod|mobile/i.test(ua);
  var installEvent = null;
  var banner = document.querySelector("[data-app-banner]");
  var sheet = document.querySelector("[data-app-sheet]");
  var store = { get: function (k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
                set: function (k, v) { try { localStorage.setItem(k, v); } catch (e) {} } };

  function hideAll() {
    q("[data-install-open]").forEach(function (b) { b.hidden = true; });
    if (banner) banner.hidden = true;
    document.body.classList.remove("has-app-banner");
  }
  function showBanner() {
    var snoozed = parseInt(store.get("sadhana-app-banner") || "0", 10);
    if (!banner || !isPhone || store.get("sadhana-app-installed") || Date.now() < snoozed) return;
    banner.hidden = false;
    document.body.classList.add("has-app-banner");
  }
  function openSheet() {
    if (!sheet) return;
    var kind = isIOS ? "ios" : "other";
    q("[data-steps]").forEach(function (o) { o.hidden = o.dataset.steps !== kind; });
    q("[data-steps-note]").forEach(function (o) { o.hidden = o.dataset.stepsNote !== kind; });
    sheet.hidden = false;
    var close = sheet.querySelector("[data-app-sheet-close]");
    if (close) close.focus();
  }
  function closeSheet() { if (sheet) sheet.hidden = true; }

  if (standalone) {
    hideAll();                                  // opened as the app: no install buttons
  } else {
    window.addEventListener("beforeinstallprompt", function (e) { e.preventDefault(); installEvent = e; });
    q("[data-install-open]").forEach(function (b) {
      b.addEventListener("click", function () {
        if (installEvent) {                     // Android Chrome, Edge, Samsung: one-tap install
          installEvent.prompt();
          installEvent.userChoice.then(function (c) { if (c.outcome === "accepted") hideAll(); });
          installEvent = null;
        } else {
          openSheet();                          // iPhone and other browsers: show the steps
        }
      });
    });
    q("[data-app-sheet-close]").forEach(function (b) { b.addEventListener("click", closeSheet); });
    if (sheet) sheet.addEventListener("click", function (e) { if (e.target === sheet) closeSheet(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeSheet(); });
    var bx = document.querySelector("[data-app-banner-close]");
    if (bx) bx.addEventListener("click", function () {
      store.set("sadhana-app-banner", String(Date.now() + 14 * 24 * 3600 * 1000));   // ask again in 2 weeks
      banner.hidden = true; document.body.classList.remove("has-app-banner");
    });
    window.addEventListener("appinstalled", function () { store.set("sadhana-app-installed", "1"); hideAll(); });
    setTimeout(showBanner, 2500);
  }
})();
