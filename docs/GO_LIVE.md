# Run Sadhana and go live: WhatsApp + payments (no cash on delivery)

Customers pay online before you ship: **UPI** in India, and optionally **card / PayPal**.
There is no cash-on-delivery option anywhere in the store or the admin.

---

## Step 1: Run it on your computer (10 minutes)

1. Install **Python 3.11 or newer** from python.org. On the first installer screen tick **"Add python.exe to PATH"**.
2. Install **MySQL Server 8** (dev.mysql.com → MySQL Community Server). Remember the root password you set.
3. Download the project from GitHub (branch `claude/awesome-ptolemy-w6lj07`) and unzip it.
4. Double-click **`START_SADHANA.bat`**. Type your **MySQL password** when asked. That is the only question.
5. It installs everything, creates the database, adds demo products, runs the tests, and opens
   **http://localhost:5000** in your browser.
6. The black window shows the **admin login** (also saved in the `.env` file). Admin page: http://localhost:5000/admin

Next time: just double-click `START_SADHANA.bat` again. Keep the black window open while the shop runs.

At this point WhatsApp is in **test mode**: messages are printed in the black window instead of being sent.

---

## Step 2: UPI payments (free, money goes straight to your bank)

1. Get a **business UPI ID** for your bank account (for example from your bank's merchant app,
   Google Pay for Business, PhonePe Business or Paytm for Business). It looks like `sadhanahoney@okhdfcbank`.
2. Open `.env` in Notepad and fill:
   ```
   UPI_VPA=sadhanahoney@okhdfcbank
   UPI_PAYEE_NAME=Sadhana Honey
   ```
3. Restart (`START_SADHANA.bat`). The payment page now shows a **UPI QR code** and an **Open UPI app** button
   with the exact amount and order number filled in.

How you confirm a UPI payment:
1. The customer pays and (optionally) types the 12-digit UTR on the payment page.
2. You check your bank / UPI app for the amount and order number (it is in the payment note).
3. In **Admin → Orders**, press **Mark paid** (method UPI, paste the UTR).
   The customer gets "Payment received" on WhatsApp automatically.
4. When you post it, press **Mark shipped** with the courier name and tracking link.
   The customer gets the tracking message. Later press **Mark delivered**.

Orders that are never paid stay in "Pending payment". You can **Cancel** them; stock goes back.

---

## Step 3: WhatsApp (Meta WhatsApp Cloud API)

Full click-by-click guide with the exact template texts: **`docs/WHATSAPP_SETUP.md`**.
The two templates with buttons need your real web address (Step 5), so decide the domain first. Short version:

1. **business.facebook.com** → create a Business portfolio for Sadhana Honey (verify the business when asked).
2. **developers.facebook.com** → My Apps → Create app → type **Business** → add the **WhatsApp** product.
3. Add your **business phone number** (a number that is NOT already used in the normal WhatsApp app)
   and verify it by SMS or call.
4. Create a **permanent token**: Business settings → Users → System users → Add (Admin) →
   Assign the app → Generate token with `whatsapp_business_messaging` and `whatsapp_business_management`.
5. Submit the 5 message templates from `docs/WHATSAPP_SETUP.md` (category **Utility**, names exactly as written):
   `new_order`, `order_confirmation`, `payment_received`, `owner_payment_alert`, `order_shipped`.
   Approval usually takes minutes to a few hours.
6. Put the values in `.env`:
   ```
   WA_TOKEN=the permanent token
   WA_PHONE_ID=the Phone number ID (not the phone number itself)
   WA_APP_SECRET=App settings → Basic → App secret
   OWNER_NUMBER=+919876543210      (your personal WhatsApp, gets the new-order alerts)
   ```
7. Restart. Place a test order with your own phone number and tick the WhatsApp box:
   you should get the owner alert and the customer confirmation with the **Pay now** button.
   If something fails, the reason is in **Admin → Orders** (WhatsApp column).

The webhook (Step 5 below) is needed for delivery ticks and for customers replying **STOP**.
Sending messages works without it.

---

## Step 4: Card / international payments (optional)

Skip this if you only sell in India by UPI.

* **PayPal** (easiest for an Indian seller taking foreign customers): create a **PayPal Business** account,
  then developer.paypal.com → Apps & Credentials → **Live** → Create app. In `.env`:
  ```
  INTL_PROVIDER=paypal
  PAYPAL_CLIENT_ID=...
  PAYPAL_SECRET=...
  PAYPAL_API_BASE=https://api-m.paypal.com
  INTERNATIONAL_ENABLED=true
  ```
* **Stripe**: Stripe accounts for Indian businesses are invite-only, so use it only if you already have one.
  Set `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET`, and add the webhook
  `https://YOUR-DOMAIN/webhook/stripe` (event `checkout.session.completed`) in the Stripe dashboard.

Card and PayPal payments are confirmed automatically; you do not press Mark paid for them.

Test first with sandbox keys (`PAYPAL_API_BASE=https://api-m.sandbox.paypal.com`, Stripe `sk_test_...`).

---

## Step 5: Put the shop online (needed for real customers)

Customers open the **Pay now** and **Track** links on their phones, so the shop must be on the internet,
not only on `localhost`.

1. Host it on any Python host with MySQL (for example a small VPS, Railway, Render or PythonAnywhere).
   Start command: `gunicorn app:app`. Copy your `.env` values into the host's environment settings.
2. Point your domain at it and make sure it uses **https**.
3. The **Pay now** and **Track** buttons in WhatsApp take their web address from the templates, not from `.env`:
   when you create `order_confirmation` and `order_shipped` in Meta, set the button URL to
   `https://your-domain.in/pay/{{1}}` and `https://your-domain.in/track/{{1}}` (see `docs/WHATSAPP_SETUP.md`).
   So create those two templates only once you know your domain.
4. Meta app → WhatsApp → Configuration → Webhook:
   * Callback URL: `https://your-domain.in/webhook/whatsapp`
   * Verify token: the `WA_VERIFY_TOKEN` value from `.env`
   * Subscribe to the **messages** field.
5. Before launch: `START_SADHANA.bat --remove-demo` (removes demo customers, orders and reviews),
   then edit or hide the demo products in **Admin → Products**, and add your real photos.

`docs/GLOBALIZATION.md` covers hosting, export paperwork and international shipping in more detail.

---

## Launch checklist

- [ ] Test order with your own phone: owner alert + customer confirmation arrive
- [ ] Paid by UPI → Mark paid → "Payment received" arrives
- [ ] Mark shipped → tracking message arrives
- [ ] Reply STOP from the test phone → no more messages to it
- [ ] Demo data removed, real products, prices and photos in place
- [ ] Policy pages (`templates/legal/`) read and correct
- [ ] Admin password changed if you have shared it; `.env` never uploaded to GitHub
