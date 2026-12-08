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
| `migrate.py` | Upgrades your existing `honey_business` DB in place (adds columns/tables, never drops) |
| `update_rates.py` | Daily exchange-rate refresh |
| `templates/checkout.html`, `static/checkout.js` | Checkout form; JS POSTs JSON to `/checkout` and shows the order ID |
| `templates/pay.html` | The page behind the WhatsApp "Pay Now" button |
| `templates/admin_orders.html` | Admin: filter orders, mark paid / shipped, see WhatsApp delivery status |
| `docs/WHATSAPP_SETUP.md` | Meta setup step by step + **exact template texts** (EN, HI, AR) |
| `docs/GLOBALIZATION.md` | Hosting, export paperwork, payments, shipping, tax, legal: step by step |
| `tests/test_e2e.py` | End-to-end tests against real MySQL + a fake Meta/PayPal API |

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
```
```bash
pip install -r requirements.txt
```
```bash
cp .env.example .env
```
Edit `.env` (DB password, `ADMIN_PASSWORD`, `UPI_VPA`, `OWNER_NUMBER`…). Leave `WA_TOKEN` empty at
first: the app then runs in **dry-run** mode and prints WhatsApp messages to the console
instead of sending them.

```bash
python migrate.py
```
```bash
flask --app app run --debug
```

Open http://localhost:5000/products → add to cart → checkout → Place Order. Admin: http://localhost:5000/admin

## Tests

The suite creates and wipes its own database (`sadhana_test` by default):

```bash
TEST_DB_PASSWORD=your-mysql-root-password python -m pytest -q tests/
```

It covers: server-side totals ignoring a tampered client total, the owner alert payload, order saved
when WhatsApp returns 500 or is unreachable, validation, rate limiting, the customer confirmation
with the Pay Now button, the UPI pay page, admin mark-paid (login, CSRF, no double receipts),
shipped + tracking, the Stripe webhook (bad signature, wrong amount, retries), the PayPal
create/capture flow, the WhatsApp webhook (verify handshake, signature, status ordering, STOP
opt-out), per-country quotes, international on/off, and template language + fallback.

## API: `POST /checkout`

```json
{
  "customer": {"name": "Asha Rao", "dial_code": "+91", "phone": "98450 12345", "email": "",
               "address": "12 MG Road", "city": "Bengaluru", "state": "Karnataka",
               "postal_code": "560038", "country": "IN", "wa_consent": true, "lang": "en"},
  "items": [{"product_id": 1, "qty": 2}],
  "currency": "INR"
}
```
→ `201 {"ok": true, "order_id": "SAD1042", "total": "₹1,197.90", "pay_url": "https://…/pay/<token>", "whatsapp_sent": true}`
or `400 {"ok": false, "error": "Please enter a valid phone number."}`

Any `total`/`price` the browser sends is ignored.

## Order statuses
`pending_payment` → `paid` → `shipped` → (`delivered` / `cancelled`)
