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

## Product book (the Shop page)

* **/products** opens as a book: the photo on the left page, the details on the right. Scrolling turns the page;
  the arrow buttons, arrow keys and the contents page jump to a product. On phones it is one page at a time.
  **Grid** (top right) switches to the normal grid with filters and sorting.
* Add to cart works inside the book without leaving the page.
* Each product's page uses its photo (`static/images/products/...`, portrait 1200×1500 looks best) and its
  colour from **Admin → Products** (the colour box). Default colours and tasting notes per category: `FLAVOURS` in `catalog.py`.
* Code: `templates/_book.html`, `static/js/book.js`, styles under "Product book" in `static/css/sadhana.css`.


## React cart and admin

The cart page and the admin Orders, Products and Customers screens run on React; every other page is unchanged.

- Cart: change quantities and remove items without reloading, with **Undo** after a remove. The header bag count updates too.
- Orders: status tabs and search with no reload. Mark paid / shipped / delivered / cancel right in the row. New orders show up by themselves every minute.
- Products: edit price, stock (+/-), page colour and the Live switch. Edited rows are highlighted; save one at a time or use **Save all**.
- Customers: search, filters, click a column to sort, **Export CSV**.

The built file `static/react/sadhana-react.js` is committed, so running the shop **never needs Node**. If that script fails to load, the old server pages still work underneath.

To change the React code (only then you need Node 18+):

```
cd frontend
npm install
npm run build
```

Code is in `frontend/src/` (`Cart.jsx`, `admin/*.jsx`). It talks to small JSON endpoints in `app.py` (`/api/cart...`, `/api/admin/...`) that use the same login and CSRF protection as the forms.

## Android app

The shop installs on Android phones as an app (its own icon, full screen, an offline screen).
* Online with https: phone visitors see a **Get app** bar. Android Chrome installs in one tap; on iPhone and other browsers the button shows 3 simple steps.
* Test at home: `START_SADHANA.bat --phone` shows an address like `http://192.168.1.5:5000` to open on a phone on the same Wi-Fi.
* Files: `static/manifest.webmanifest`, `static/js/sw.js` (offline helper), `templates/offline.html`, icons in `static/images/app/`.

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
