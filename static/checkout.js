// Checkout: quote totals from the server, POST the order as JSON to /checkout,
// then show the order ID. No secrets live here; prices are recomputed server-side.
(function () {
  const cfg = JSON.parse(document.getElementById("checkout-data").textContent);
  const $ = (id) => document.getElementById(id);
  const form = $("checkout-form");
  const country = $("country");
  const dial = $("dial_code");
  const errorBox = $("form-error");

  function showError(msg) {
    errorBox.textContent = msg;
    errorBox.classList.toggle("hidden", !msg);
  }

  // Guess the country from the browser locale (e.g. en-GB -> GB) when we ship there.
  const localeCountry = (navigator.language || "").split("-")[1];
  if (localeCountry && [...country.options].some((o) => o.value === localeCountry.toUpperCase())) {
    country.value = localeCountry.toUpperCase();
  }
  function syncDialCode() {
    const opt = country.selectedOptions[0];
    if (opt) dial.value = opt.dataset.dial;
  }
  syncDialCode();

  // ---------- live quote (shipping, tax and currency depend on the country)
  let quoteSeq = 0;
  async function refreshQuote() {
    const seq = ++quoteSeq;
    try {
      const res = await fetch("/checkout/quote", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ items: cfg.items, country: country.value, currency: cfg.currency }),
      });
      const data = await res.json();
      if (seq !== quoteSeq) return; // a newer request is in flight
      $("q-error").classList.toggle("hidden", data.ok);
      $("place-order").disabled = !data.ok;
      if (!data.ok) {
        $("q-error").textContent = data.error;
        return;
      }
      const q = data.quote;
      $("q-subtotal").textContent = q.subtotal;
      $("q-shipping").textContent = q.shipping;
      $("q-tax").textContent = q.tax;
      $("q-total").textContent = q.total;
      $("q-eta").textContent = q.eta_days ? `(${q.eta_days} days)` : "";
      $("q-tax-label").textContent = q.country === "IN" ? "Taxes (GST)" : "Taxes (export, zero-rated)";
      $("q-currency").textContent = q.currency;
      $("q-intl-note").classList.toggle("hidden", q.country === "IN");
      q.lines.forEach((ln) => {
        const el = document.querySelector(`[data-line="${ln.product_id}"]`);
        if (el) el.textContent = ln.line_total;
      });
    } catch (e) {
      console.error(e);
    }
  }
  country.addEventListener("change", () => { syncDialCode(); refreshQuote(); });
  refreshQuote();

  // ---------- place order
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    showError("");
    const f = new FormData(form);
    const phoneDigits = String(f.get("phone") || "").replace(/\D/g, "");
    if (!String(f.get("name") || "").trim()) return showError("Please enter your name.");
    if (phoneDigits.length < 6) return showError("Please enter a valid phone number.");
    for (const field of ["address", "city", "postal_code"]) {
      if (!String(f.get(field) || "").trim()) return showError("Please fill in your full delivery address.");
    }

    const payload = {
      customer: {
        name: f.get("name"),
        dial_code: f.get("dial_code"),
        phone: f.get("phone"),
        email: f.get("email"),
        address: f.get("address"),
        city: f.get("city"),
        state: f.get("state"),
        postal_code: f.get("postal_code"),
        country: f.get("country"),
        wa_consent: $("wa_consent").checked,
        lang: (navigator.language || "en").split("-")[0],
      },
      items: cfg.items,
      currency: cfg.currency,
    };

    const btn = $("place-order");
    btn.disabled = true;
    btn.textContent = "Placing order…";
    try {
      const res = await fetch("/checkout", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || "Could not place the order.");

      $("success-order-id").textContent = data.order_id;
      $("success-total").textContent = data.total;
      $("success-pay-link").href = data.pay_url;
      $("success-wa-msg").textContent = data.whatsapp_sent
        ? "We've sent the confirmation and your payment link to your WhatsApp."
        : payload.customer.wa_consent
          ? "We'll message you on WhatsApp shortly. You can also pay right now:"
          : "Use the button below to pay. Keep your order ID for reference.";
      $("form-section").classList.add("hidden");
      $("success-section").classList.remove("hidden");
      $("success-section").scrollIntoView({ behavior: "smooth", block: "center" });
    } catch (e) {
      showError(e.message);
      btn.disabled = false;
      btn.textContent = "Place Order";
    }
  });
})();
