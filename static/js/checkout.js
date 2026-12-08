/* Checkout: live server quote + JSON order submit. Prices always come from the server. */
(function () {
  "use strict";
  var form = document.getElementById("checkout-form");
  if (!form) return;
  var items = JSON.parse(form.dataset.cart || "[]");
  var errBox = document.getElementById("checkout-error");
  var btn = document.getElementById("place-order");
  var country = form.elements.country, dial = form.elements.dial_code;
  var q = function (k) { return form.querySelector("[data-q=" + k + "]"); };

  function delivery() { var r = form.querySelector("input[name=delivery]:checked"); return r ? r.value : "standard"; }
  function showError(msg) {
    errBox.textContent = msg; errBox.classList.toggle("hidden", !msg);
    if (msg) errBox.scrollIntoView({ behavior: "smooth", block: "center" });
  }
  function post(url, body) {
    return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(function (r) { return r.json().catch(function () { return { ok: false, error: "Something went wrong." }; }); });
  }
  var seq = 0;
  function refresh() {
    var mine = ++seq;
    post("/checkout/quote", { items: items, country: country.value, delivery: delivery() }).then(function (d) {
      if (mine !== seq) return;
      if (!d.ok) { showError(d.error); return; }
      var x = d.quote;
      q("subtotal").textContent = x.subtotal;
      q("shipping").textContent = x.shipping_is_free ? "Free" : x.shipping;
      q("tax").textContent = x.tax;
      q("total").textContent = x.total;
      q("eta").textContent = "Arrives in about " + x.eta_days + " working days.";
      showError("");
    });
  }
  country.addEventListener("change", function () {
    var opt = country.options[country.selectedIndex];
    for (var i = 0; i < dial.options.length; i++) if (dial.options[i].dataset.country === country.value) dial.selectedIndex = i;
    var isIN = country.value === "IN";
    form.querySelectorAll("input[name=delivery][value=express]").forEach(function (r) {
      r.disabled = !isIN; r.closest(".radio-card").classList.toggle("hidden", !isIN);
      if (!isIN && r.checked) form.querySelector("input[name=delivery][value=standard]").checked = true;
    });
    form.querySelector("label[for=postal_code]").textContent = isIN ? "PIN code" : "Postal code";
    refresh();
  });
  form.querySelectorAll("input[name=delivery]").forEach(function (r) { r.addEventListener("change", refresh); });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var bad = Array.prototype.find.call(form.querySelectorAll("[required]"), function (el) { return !el.value.trim(); });
    if (bad) { showError("Please fill in " + (form.querySelector("label[for=" + bad.id + "]") || {}).textContent + "."); bad.focus(); return; }
    var f = form.elements;
    var customer = {
      name: f.name.value, dial_code: f.dial_code.value, phone: f.phone.value, email: f.email.value,
      address: f.address.value, city: f.city.value, state: f.state.value, postal_code: f.postal_code.value,
      country: f.country.value, wa_consent: f.wa_consent.checked, lang: document.documentElement.lang || "en"
    };
    btn.disabled = true; btn.textContent = "Placing order…";
    post("/checkout", { customer: customer, items: items, delivery: delivery() }).then(function (d) {
      if (d.ok) { location.href = d.success_url; return; }
      showError(d.error || "Could not place the order."); btn.disabled = false; btn.textContent = "Place order";
    }).catch(function () { showError("Network error. Please try again."); btn.disabled = false; btn.textContent = "Place order"; });
  });
  country.dispatchEvent(new Event("change"));
})();
