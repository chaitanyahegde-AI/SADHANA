# Sadhana Honey: Flask + MySQL store with WhatsApp checkout

Customers add honey to the cart, fill a short form, and click **Place Order**. They never leave the site
or press send in WhatsApp. The server:

1. **Phase 1**: recomputes the total from DB prices, saves the order (`SAD1042`, status
   `pending_payment`) and sends the owner a WhatsApp alert (`new_order` template). If WhatsApp
   is down, the order is still saved and the error is logged.
2. **Phase 2**: sends the customer an `order_confirmation` with a **Pay Now** button (if they
   ticked consent). India pays by **UPI** and the owner confirms in `/admin/orders`; international
   customers pay by **Stripe** (webhook) or **PayPal**. Then "Payment received ✅" goes to the customer, an alert
   goes to the owner, and later `order_shipped` goes out with a tracking button.
3. **Phase 3**: multi-currency prices, country-based shipping and tax, template translations,
   legal pages and consent records.

No Razorpay anywhere.

## Files

| File | What it does |
|---|---|
| `app.py` | Flask routes (store pages, `/checkout`, `/pay/<token>`, `/webhook/stripe`, `/webhook/whatsapp`, `/admin/orders/<id>/mark_paid` and `.../mark_shipped`, legal pages) |
| `whatsapp.py` | `send_template()` helper for the Meta Cloud API, logs every message, webhook signature check |
| `orders.py` | Create order, notifications, idempotent `mark_paid` / `mark_shipped`, STOP opt-out |
| `pricing.py` | The only place totals are computed: currency, shipping, GST |
| `payments.py` | UPI link + QR, Stripe Checkout, PayPal Orders |
| `schema.sql` | Full MySQL schema (fresh install) |
| `migrate.py` | Creates or upgrades the `sadhana_store` database in place (adds columns/tables, never drops) |
| `update_rates.py` | Daily exchange-rate refresh |
| `catalog.py` | Product listing queries: filters, sort, pagination, reviews, PIN-code delivery estimate |
| `content.py` | **The words and numbers on the Home and About pages**: edit this file to change them |
| `seed_demo.py` | Demo products, reviews and orders for an empty shop (`--remove-demo` deletes the demo customers) |
| `static/css/sadhana.css` | The one stylesheet: colours, fonts and every reusable class |
| `static/js/sadhana.js` | The one animation file: count-up, word pop-in, scroll reveal, steps line, reading bar, tabs, gallery |
| `static/js/checkout.js`, `static/js/admin-charts.js` | Checkout (live quote, places the order) and the admin charts |
| `templates/` | Every page: `home`, `products`, `product`, `cart`, `checkout`, `order_success`, `pay`, `track`, `about`, `account/*`, `auth/*`, `admin/*`, `legal/*` |
| `docs/WHATSAPP_SETUP.md` | Meta setup step by step + **exact template texts** (EN, HI, AR) |
| `docs/GLOBALIZATION.md` | Hosting, export paperwork, payments, shipping, tax, legal: step by step |
| `START_SADHANA.bat`, `setup_sadhana.py` | One-click setup + start |
| `tests/test_e2e.py` | End-to-end tests against real MySQL + a fake Meta/PayPal API |

## Start it (Windows): one double-click

You need **Python 3.11+** (tick "Add python.exe to PATH" when installing) and **MySQL Server** running.

1. Double-click **`START_SADHANA.bat`**.
2. The first time, it asks **only your MySQL password**. Everything else is automatic:
   * creates `.venv` and installs the packages,
   * writes `.env` (secret key, admin password and webhook token are generated),
   * creates the `sadhana_store` database and all tables (an older `honey_business` database is left untouched),
   * if the products table is empty, adds demo products, reviews and orders so every page looks alive,
   * runs the full test suite on a separate `sadhana_test` database,
   * starts the store and opens http://localhost:5000/products in your browser.
3. The window shows the **admin login** (`admin` / generated password, also saved in `.env`).
4. Next time, just double-click again. There are no questions, and it starts in a few seconds.

`TEST_SADHANA.bat` re-runs the tests any time. Mac/Linux: `./start.sh`.

**Going live (WhatsApp, UPI, card/PayPal, hosting): follow `docs/GO_LIVE.md` step by step.** There is no cash on delivery: customers pay online before you ship.

Until you fill in `.env`, WhatsApp runs in **test mode** (messages are printed in the window, not sent).
To go live, open `.env` in Notepad, fill these lines, then run `START_SADHANA.bat` again:

| Line in `.env` | What to put |
|---|---|
| `WA_TOKEN`, `WA_PHONE_ID`, `WA_APP_SECRET` | From Meta (see `docs/WHATSAPP_SETUP.md`) |
| `OWNER_NUMBER` | Your personal WhatsApp, e.g. `+919876543210` |
| `UPI_VPA` | Your business UPI ID, e.g. `sadhanahoney@okhdfcbank` |
| `STRIPE_*` / `PAYPAL_*` | Only if you take card/international payments |
| `PUBLIC_BASE_URL` | Your real `https://` domain once the site is online |

Forgot the MySQL password you typed, or it changed? Edit `DB_PASSWORD` in `.env`, or delete `.env` and run the batch file again.

## Change the look

**Brand colour.** Open `static/css/sadhana.css`. The first block (`:root { ... }`) holds every colour.
Change `--primary` (buttons, links) and `--primary-hover` (a slightly darker shade of it), and the page follows.
`--accent` is the pale tint behind selected items; `--dark` is the background of the dark sections;
`--glow-1`, `--glow-2` and `--glow-3` are the soft drifting lights in the hero. Reload the page (Ctrl+F5).

**Words.** Edit `content.py` (hero headline, chips, steps, offers, About page letter and numbers), then restart.

**Photos.** Put JPG files with these names in `static/images/` (a missing photo shows a neutral box):
`hero.jpg` and `hero-2.jpg` (home hero, main and tilted), `band.jpg` (photo band), `about-hero.jpg` (About page; falls back to `band.jpg`),
`account.jpg`, `login.jpg`, and `category-<slug>.jpg` for each category (for example `category-wild-honey.jpg`).
Product photos go in `static/images/products/`; set the file name in the product's `image` column.
Keep photos around 1600px wide and under 300 KB.

**Fonts and icons** (Inter, Bootstrap Icons) and **Chart.js** are stored in `static/vendor/`, so the site works without any CDN.

## 3D flavour spin

* **/spin**: full-screen carousel. Each bottle is real 3D: drag to turn it; swipe, scroll sideways,
  use the arrow keys or the arrows for the next flavour. Also on the home page, as a **3D** chip on every
  product card, and as a **Photos | 3D** switch on each product page (`/product/<slug>#3d` opens it directly).
* Photos it uses, found by the product's slug (see `docs/PHOTO_PROMPTS.md` for sizes and AI prompts):
  `static/images/products/<slug>.jpg`, `static/images/cutouts/<slug>.png` (shown on phones without 3D),
  `static/images/labels/<slug>.png` (flat label wrapped round the bottle; without it a label is drawn from the name),
  and optionally `static/images/spin/<slug>/01.png…24.png` (real photos all the way round, used instead of 3D).
* On the home page the spin is pinned: it stays on screen and each scroll step brings the next bottle.
* Bottle colour: **Admin → Products**, the colour box. Default colours and tasting notes per category: `FLAVOURS` in `catalog.py`.
  A product with "comb" in its name is shown as a jar.
* The 3D code is `static/js/src/bottle3d.js` (three.js, MIT), bundled into `static/js/bottle3d.js`. It loads only when a 3D view is on screen.
  After editing the source, rebuild with esbuild:
  `npx esbuild static/js/src/bottle3d.js --bundle --minify --format=iife --target=es2019 --outfile=static/js/bottle3d.js`
  (needs `npm install three esbuild` once).

## Before you launch

1. Remove the demo customers, orders and reviews: `START_SADHANA.bat --remove-demo` (Mac/Linux: `./start.sh --remove-demo`).
   Then edit or hide the demo products in **Admin > Products**.
2. Check the text in `content.py` and the four policy pages in `templates/legal/`.
3. Change `ADMIN_PASSWORD` in `.env` if you have shared it, and never commit `.env`.

## Tests

`TEST_SADHANA.bat` (or `./start.sh --test --no-run`). They run against `sadhana_test` and never touch `sadhana_store`.
They cover: server-side totals ignoring a tampered client total, the owner alert payload, order saved
when WhatsApp returns 500 or is unreachable, validation, rate limiting, the customer confirmation
with the Pay Now button, the UPI pay page, admin mark-paid (login, CSRF, no double receipts),
shipped + tracking, the Stripe webhook (bad signature, wrong amount, retries), the PayPal
create/capture flow, the WhatsApp webhook (verify handshake, signature, status ordering, STOP
opt-out), per-country quotes, international on/off, template language + fallback, and a smoke test
that opens every store, account and admin page.

## API: `POST /checkout`

```json
{
  "customer": {"name": "Asha Rao", "dial_code": "+91", "phone": "98450 12345", "email": "",
               "address": "12 MG Road", "city": "Bengaluru", "state": "Karnataka",
               "postal_code": "560038", "country": "IN", "wa_consent": true, "lang": "en"},
  "items": [{"product_id": 1, "qty": 2}],
  "delivery": "standard"
}
```
→ `201 {"ok": true, "order_id": "SAD1042", "total": "₹1,197.90", "pay_url": "https://…/pay/<token>", "success_url": "/order-success/<token>", "whatsapp_sent": true}`
or `400 {"ok": false, "error": "Please enter a valid phone number."}`

Any `total`/`price` the browser sends is ignored.

## Order statuses
`pending_payment` → `paid` → `shipped` → (`delivered` / `cancelled`)
