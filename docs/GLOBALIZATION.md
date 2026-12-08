# Taking Sadhana global: step by step

You've deployed static sites on Netlify before. Going global with *this* site has two new
parts: (A) **running a real server + database on the internet**, and (B) **selling physical
food across borders** (payments, shipping, tax, law). The code for Phase 3 is already in place.
This guide covers what you do around it, in the order to do it.

> Laws and fees change. Treat the tax/legal sections as a map of what to ask your CA
> (chartered accountant) and courier, not as final advice.

---

## Part A: Get the site online (the "Netlify step", but for a server)

### Why not Netlify?
Netlify serves **files** (HTML/CSS/JS) from a CDN. There's no always-on Python process and
no MySQL. This site needs:
* a **Python server** running Flask (to compute totals, save orders, call WhatsApp),
* a **MySQL database** that keeps orders permanently,
* a public **HTTPS URL** so Meta and Stripe can call your webhooks.

### Step A1: Pick a host (any one)
| Option | Good for | Notes |
|---|---|---|
| **Render** (Web Service) + a managed MySQL | Easiest, feels closest to Netlify | Connect GitHub → it builds and deploys on every push |
| **Railway** | Easy, has MySQL built in | App + DB in one project |
| **VPS** (DigitalOcean / AWS Lightsail / Hetzner) | Cheapest at scale, full control | You install nginx, gunicorn and MySQL yourself |

Choose a **Mumbai / Singapore region**: most early customers are in India and the Gulf.
Managed MySQL options: Railway MySQL, Aiven for MySQL, DigitalOcean Managed MySQL, AWS RDS.

### Step A2: Deploy (Render example)
1. Push this repo to GitHub (already done).
2. Render → **New → Web Service** → pick the repo.
   * Build command: `pip install -r requirements.txt`
   * Start command: `gunicorn app:app --workers 2 --timeout 60`
3. **Environment**: add every variable from `.env.example` with real values. This is the
   "server side" equivalent of Netlify env vars, except these are *never* sent to the browser.
4. Create the MySQL database, put its host/user/password in `DB_*`, then open the Render
   **Shell** and run `python migrate.py` once. Run it again after every deploy that changes the
   schema; it's safe to repeat.
5. **Custom domain**: add `www.yourdomain.com`, follow the DNS instructions. HTTPS is automatic.
   Set `PUBLIC_BASE_URL=https://www.yourdomain.com`.
6. **Cron job** (Render Cron Job / Railway cron / `crontab` on a VPS): run
   `python update_rates.py` once a day so currency prices stay current.

### Step A3: Put Cloudflare in front (recommended)
Point your domain's nameservers to Cloudflare (free plan). It speeds up images worldwide,
adds DDoS protection, and sends a `CF-IPCountry` header with every request. The app reads that
header to show prices in the visitor's currency automatically (a US visitor sees $, a Dubai
visitor sees AED). Without Cloudflare, prices default to INR and the visitor can switch
currency with the dropdown on the products page.

### Step A4: Fix the old secrets
The original `app.py` had the Razorpay key/secret, the DB password and the admin password
written in the code, and they are in this repo's git history. **Rotate all of them**: change the DB
password, use a new `ADMIN_PASSWORD`, and deactivate the Razorpay API key in the Razorpay
dashboard. From now on secrets live only in environment variables.

---

## Part B: Legal prerequisites in India (do these first; they take weeks)

1. **GST registration**: you need a GSTIN to export as a business.
2. **IEC (Importer-Exporter Code)** from DGFT (dgft.gov.in): online, linked to your PAN,
   issued quickly. Couriers (Shiprocket X, DHL) ask for it for commercial shipments.
3. **LUT (Letter of Undertaking)**: file it on the GST portal (form GST RFD-11) **every
   financial year**. With an LUT, exports are *zero-rated*: you charge **no GST** to foreign
   customers. That's why the code sets tax = 0 for international orders. Your export invoice
   must say *"Supply meant for export under LUT without payment of IGST"*.
4. **Bank / foreign payments**: tell your bank you're receiving export proceeds. Foreign money
   must be realised within the RBI time limit, and you'll need e-BRC/FIRA proofs, which your
   bank or PayPal/Stripe provides. Ask your CA which purpose code applies.
5. **Food-specific (honey)**:
   * **FSSAI** licence (you likely have one for domestic sales). Exporters typically need a
     **Central** licence; confirm with your CA/FSSAI consultant.
   * Honey is classed as an **animal product** in many countries. Commercial honey exports from India
     can require **Export Inspection Council (EIC)** certification, and the **EU** additionally
     requires an approved establishment under India's residue monitoring plan.
     **APEDA** registration (RCMC) is commonly needed for honey exporters.
   * **Destination rules decide which countries you can sell to at all.** Examples:
     **New Zealand prohibits honey imports from India** (so it's not in the checkout list).
     **Australia** allows honey but it is inspected at the border, and Western Australia has extra state rules.
     The **US** requires FDA food-facility registration and "Prior Notice" for commercial food shipments.
     The **EU/UK** have strict rules for animal products in commercial consignments.
   * Practical approach: ask your courier (Shiprocket X / DHL) for their **restricted
     commodities list per country for honey**, and only add a country to the checkout after
     you've confirmed it.

**Suggested first markets:** UAE/GCC (big Indian diaspora, Arabic + English templates ready),
then Singapore, then the US/UK once the FDA/UK paperwork is sorted.

---

## Part C: Payments

### India: UPI (already built)
* Customers pay to your `UPI_VPA` from the pay page (button on mobile, QR on desktop).
  The money goes straight to your bank with zero fees.
* You confirm payment in **/admin/orders → Mark paid** (the customer's UTR is shown there).
  This sends the "Payment received ✅" WhatsApp to the customer and an alert to you.
* **Use a merchant (business) UPI ID**, not a personal one. Several UPI apps block or warn on
  pre-filled-amount payment links to personal VPAs, and banks can flag business receipts into a
  personal account. Get a merchant VPA from your bank's merchant QR, or from PhonePe Business, Paytm for
  Business or BharatPe.
* Later upgrade: the WhatsApp **Payments API (India)** lets customers pay inside WhatsApp
  through a UPI-enabled payment configuration. It needs a payment gateway partner configured in WhatsApp Manager.
  The current pay-page flow works without it.

### International: Stripe or PayPal (both built; switch with `INTL_PROVIDER`)
* **Stripe** is **invite-only for Indian businesses** (since May 2024), and new Indian
  accounts go through video KYC. Request an invite. If you get it:
  1. Dashboard → Developers → API keys → `STRIPE_SECRET_KEY`.
  2. Developers → Webhooks → Add endpoint `https://www.yourdomain.com/webhook/stripe`,
     events `checkout.session.completed` and `checkout.session.async_payment_succeeded`
     → copy the signing secret to `STRIPE_WEBHOOK_SECRET`.
  3. Test locally with the Stripe CLI: `stripe listen --forward-to localhost:5000/webhook/stripe`.
* **PayPal** is the realistic alternative for an Indian seller receiving foreign payments.
  Set `INTL_PROVIDER=paypal`:
  1. Open a **PayPal Business** account (India), link your bank, and complete KYC including the export
     purpose code.
  2. developer.paypal.com → Apps & Credentials → create an app → `PAYPAL_CLIENT_ID`, `PAYPAL_SECRET`.
     Use the sandbox keys + `PAYPAL_API_BASE=https://api-m.sandbox.paypal.com` first, then live keys +
     `https://api-m.paypal.com`.
  3. No webhook is needed: the app captures the payment when the customer returns from PayPal
     and checks the amount and currency before marking the order paid.
* Either way the customer flow is the same: WhatsApp "Pay Now" → `/pay/<token>` →
  card/PayPal → order marked paid → WhatsApp receipt.

---

## Part D: Multi-currency (how the code does it)

1. Product prices stay in **INR** in the `products` table, so you have one price list to maintain.
2. `exchange_rates` holds "1 INR = x USD/EUR/...". `update_rates.py` refreshes it daily and adds a
   `FX_MARKUP` (default 3 %) to cover card/PayPal conversion fees.
3. Visitors see prices in their currency (auto via Cloudflare country, or the dropdown).
4. At checkout the **delivery country decides**: India → INR + UPI; elsewhere → the visitor's
   chosen currency, else the country's own currency, else **USD**.
5. The server recomputes everything. The order stores `currency`, the `fx_rate` used, and every amount
   in that currency, so later rate changes never alter an existing order.
6. Want "nice" prices like $12.00 instead of $11.87? A next step is a
   `product_prices(product_id, currency, price)` override table. Ask when you're ready.

## Part E: International shipping

1. Sign up with **Shiprocket X** (India's cross-border aggregator for DHL/FedEx/Aramex etc.;
   it handles export paperwork for courier shipments) or open a **DHL Express** account directly.
   KYC needs GST, IEC and PAN.
2. Get their **rate card** for 0.5 kg / 1 kg / 1.5 kg… for each target country.
3. Put it in the `shipping_rates` table: `base_fee_inr` = first 500 g,
   `per_500g_inr` = each extra 500 g, plus delivery days. The seeded rows are **made-up
   examples**, so replace them. Row `*` is "any other country in the checkout list".
   Set each product's real packed weight in `products.weight_grams`.
4. Ship as **DDU** (duties unpaid). The shipping policy and checkout note tell customers that
   import duties are theirs.
5. Packing honey: leak-proof sealed jars, a tamper seal, bubble wrap and an inner plastic bag. Couriers
   reject leaking parcels. Declare it correctly ("natural honey", HS code 0409) on the invoice.
6. When shipped, use **/admin/orders → Mark shipped** with the courier name and tracking URL.
   The customer gets the `order_shipped` WhatsApp with a "Track Order" button.
7. Later: automate step 6 with the Shiprocket/DHL API (create shipment → get AWB → save
   tracking URL → call `orders.mark_shipped`). The admin flow is the manual version of that.

## Part F: WhatsApp in more languages
1. Add translations to the 3 customer templates in WhatsApp Manager (texts in
   `docs/WHATSAPP_SETUP.md` §8: Hindi and Arabic ready).
2. When approved, set `WA_TEMPLATE_LANGS=en,hi,ar`.
3. The checkout sends the browser language. The app uses it if it's in that list and falls back
   to English otherwise, including automatically if Meta rejects a translation.
4. WhatsApp message prices differ by recipient country, so check Meta's rate card for UAE/US/UK.

## Part G: Legal & compliance pages (templates already in the site)
* `/privacy`, `/terms`, `/refund-policy`, `/shipping-policy` exist, linked from checkout.
  Fill every `[PLACEHOLDER]` and **have a lawyer review them** before launch.
* **WhatsApp consent records**: every opt-in is stored in `whatsapp_consents` (time, phone,
  IP, browser, exact checkbox text). A customer replying **STOP** is recorded as an opt-out and
  no further customer messages are sent. This is what Meta's policy, India's DPDP Act and
  GDPR (EU/UK customers) expect you to be able to show.
* If you add Google Analytics/Meta Pixel later, EU/UK visitors need a cookie-consent banner.
* **Foreign consumer taxes** (ask your CA):
  * **UK**: overseas sellers shipping goods ≤ £135 direct to UK consumers must register for
    UK VAT and charge it at checkout. Food like honey is usually zero-rated, but registration may still apply.
  * **EU**: optional **IOSS** registration lets you collect EU VAT at checkout for parcels ≤ €150.
    Without it the customer pays VAT plus a handling fee on delivery (fine for DDU, but less friendly).
  * **US**: low-value import rules changed in 2025, and duties may now apply even to small parcels.
    Check with your courier at launch time.

## Part H: Launch order (checklist)

1. [ ] Part A: site live on your domain over HTTPS, old secrets rotated
2. [ ] Phase 1 live in India: owner alerts working (WHATSAPP_SETUP.md §1-7)
3. [ ] Phase 2 live in India: UPI + Mark paid + shipped messages
4. [ ] Part B paperwork done: GST, IEC, LUT, FSSAI/EIC/APEDA as advised, courier account
5. [ ] Choose 1-2 countries and confirm honey import rules with the courier
6. [ ] Real shipping rates in `shipping_rates`, real weights in `products.weight_grams`
7. [ ] PayPal (or Stripe) live keys; test a real small international payment and refund it
8. [ ] Legal pages filled and reviewed; translations approved
9. [ ] `INTERNATIONAL_ENABLED=1`, and limit `pricing.COUNTRIES` to the countries you confirmed
10. [ ] Send a test parcel to a friend abroad before announcing
