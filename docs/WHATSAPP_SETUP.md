# WhatsApp Cloud API setup (Meta) + templates to submit

This is the one-time setup to get `WA_TOKEN`, `WA_PHONE_ID`, `WA_VERIFY_TOKEN` and
`WA_APP_SECRET`, and to get the message templates approved.

> **Important: you need two different numbers.**
> * The **business number** *sends* the messages. It is registered on the Cloud API and
>   can no longer be used in the normal WhatsApp / WhatsApp Business phone app.
> * `OWNER_NUMBER` is your **personal** WhatsApp that *receives* the order alerts.
>   It must not be the business number.

Meta renames menus fairly often. If a button below has moved, the step itself is the same.

---

## 1. Business portfolio

1. Go to **business.facebook.com** and create a **Business portfolio** for "Sadhana Honey"
   (legal name, address, website, business email).
2. Later (step 9), complete **Business verification** (Security Centre → Start verification).
   You can build and test without it. You need it to go past the starter messaging limit
   and to get your display name approved quickly.

## 2. Developer app

1. Go to **developers.facebook.com** → My Apps → **Create app**.
2. Use case: **"Connect with customers through WhatsApp"** (app type *Business*).
3. Link it to the business portfolio from step 1.
4. In the app's left menu open **WhatsApp → API Setup**. Meta gives you a **test business
   number** and a **temporary access token** (valid 24 h).

## 3. First test with the test number (5 minutes)

1. In *API Setup → "To"*, **add your personal number** as a recipient (test numbers can
   only message up to 5 verified recipients). Confirm the code Meta sends you on WhatsApp.
2. Copy the **Phone number ID** (a long number, *not* the phone number itself) → `WA_PHONE_ID`.
3. Copy the temporary token → `WA_TOKEN` (only for today's test).
4. Send the built-in `hello_world` template to prove it works:

```bash
curl -X POST "https://graph.facebook.com/v21.0/$WA_PHONE_ID/messages" -H "Authorization: Bearer $WA_TOKEN" -H "Content-Type: application/json" -d '{"messaging_product":"whatsapp","to":"919876543210","type":"template","template":{"name":"hello_world","language":{"code":"en_US"}}}'
```

You should get `{"messages":[{"id":"wamid..."}]}` and a message on your phone.

## 4. Permanent token (System User)

Temporary tokens expire in 24 h. For the live site:

1. **business.facebook.com → Settings → Users → System users → Add**. Name it
   `sadhana-server`, role **Admin**.
2. **Assign assets**: your **app** (Full control) and your **WhatsApp account** (Full control).
3. **Generate new token**: pick the app, expiry **Never**, permissions
   `whatsapp_business_messaging` and `whatsapp_business_management`.
4. Put it in `WA_TOKEN` in your server's environment variables. Never put it in
   frontend JS or commit it to git. If it ever leaks, revoke it and generate a new one.

## 5. Your real business number

1. **WhatsApp → API Setup → Add phone number**. Use a number that is **not** currently
   on WhatsApp. If it is, delete that WhatsApp account in the phone app first. A cheap
   new SIM or a landline that can receive a voice-call OTP both work.
2. Set the **display name** "Sadhana Honey". It must match your website/brand, and Meta reviews it.
3. Copy the new number's **Phone number ID** → `WA_PHONE_ID`.
4. **WhatsApp Manager → Payment settings**: add a card. Template messages to customers are
   charged per message (utility templates are cheap, and free inside an open
   24-hour customer service window). Check current rates per country on Meta's pricing page.

## 6. Webhook (delivery statuses + STOP opt-outs)

Your site must be online over **HTTPS** first (see GLOBALIZATION.md, step 1). To test from
your laptop, run a tunnel: `cloudflared tunnel --url http://localhost:5000` or `ngrok http 5000`.

1. Choose any random string for `WA_VERIFY_TOKEN` and set it on the server.
2. App dashboard → **WhatsApp → Configuration → Webhook → Edit**:
   * Callback URL: `https://www.yourdomain.com/webhook/whatsapp`
   * Verify token: the same `WA_VERIFY_TOKEN`
   * Click **Verify and save**. Meta calls `GET /webhook/whatsapp?hub.challenge=...` and
     the app answers it.
3. Under webhook fields, **Subscribe** to `messages`. This field carries both delivery
   statuses and incoming messages.
4. **App settings → Basic → App secret → Show** → `WA_APP_SECRET`. The app uses it to
   reject forged webhook calls.
5. Switch the app to **Live** mode (top of the app dashboard). It asks for a privacy
   policy URL: use `https://www.yourdomain.com/privacy`.

## 7. Create the templates

**WhatsApp Manager → Account tools → Message templates → Create template.**
For every template: Category **Utility**, the exact **name** below, language **English**
(code `en`; pick plain "English", not "English (US)", because `WA_DEFAULT_LANG=en`).
Type the body exactly, use **Add variable** for each `{{n}}`, and fill the sample values
Meta asks for.

Rules that commonly get templates rejected, and how these texts avoid them:
* A variable at the very start or end of the body → each body here starts and ends with fixed text.
  Your original `new_order` text ended with `{{6}}`, so it got an extra closing sentence.
* Too many variables for too little text → each template has enough fixed wording.
* Promotional wording in a Utility template ("offer", "discount") → it gets reclassified as
  Marketing, which costs more. Keep these purely transactional.
* Variables can't contain new lines. The code collapses items into a comma-separated
  line ("Wild Honey x2, Forest Honey x1") and strips line breaks from addresses.

### 7.1 `new_order` (to the owner)

```
New order {{1}} received on Sadhana Honey.
Customer: {{2}} ({{3}})
Items: {{4}}
Total: {{5}}
Delivery address: {{6}}
Payment is pending. You will get another message when it is paid.
```
Samples: `SAD1042` · `Asha Rao` · `+919845012345` · `Wild Forest Honey 500g x2, Ondu Hejje Honey 250g x1` · `₹1,511.85` · `12 MG Road, Indiranagar, Bengaluru, Karnataka 560038, India`

### 7.2 `order_confirmation` (to the customer, with Pay Now button)

```
Hi {{1}}, thank you for ordering from Sadhana Honey! 🍯
Order ID: {{2}}
Items: {{3}}
Total: {{4}}
Tap "Pay Now" below to complete your payment. We ship as soon as the payment is confirmed.
```
* Footer (optional): `Reply STOP to stop order updates`
* Button: **Visit website** → text `Pay Now` → URL type **Dynamic** →
  `https://www.yourdomain.com/pay/{{1}}` (sample: `https://www.yourdomain.com/pay/k3J9xQ`)

Samples: `Asha` · `SAD1042` · `Wild Forest Honey 500g x2` · `₹1,511.85`

The code fills the button's `{{1}}` with the order's secret `pay_token`, so nobody can open
another customer's order by guessing `SAD1043`.

### 7.3 `payment_received` (to the customer)

```
Payment received ✅
Hi {{1}}, we have received your payment of {{2}} for order {{3}}. We will pack your honey with care and send you the tracking link once it ships. Thank you for choosing Sadhana Honey!
```
Samples: `Asha` · `₹1,511.85` · `SAD1042`

### 7.4 `owner_payment_alert` (to the owner)

```
Payment received for order {{1}}: {{2}} via {{3}} from {{4}}. Please pack and ship this order.
```
Samples: `SAD1042` · `₹1,511.85` · `UPI` · `Asha Rao`

### 7.5 `order_shipped` (to the customer, with Track button)

```
Good news, {{1}}! Your Sadhana Honey order {{2}} has been shipped with {{3}}. Tap "Track Order" below to follow your parcel.
```
* Button: **Visit website** → text `Track Order` → Dynamic URL
  `https://www.yourdomain.com/track/{{1}}`

Samples: `Asha` · `SAD1042` · `DHL Express`

Approval usually takes from a few minutes to 24 hours. You'll get an email, and the
status shows in the template list. Until a template is approved, sending it fails with an
error. The app logs the error in `whatsapp_messages` and the order is still saved.

---

## 8. Translations (Phase 3)

Open each **customer** template → **Add language**, and paste the text below. The **name stays
the same**. The variables must keep the same count and the same order. Then set
`WA_TEMPLATE_LANGS=en,hi,ar` on the server. The app sends each customer the
language of their browser if a translation is listed there. If Meta says a translation
isn't approved yet (error 132001), the app automatically resends in English.
Owner templates stay English only.

Have a native speaker proofread these before submitting.

**Hindi (`hi`)**

`order_confirmation`:
```
नमस्ते {{1}}, साधना हनी से ऑर्डर करने के लिए धन्यवाद! 🍯
ऑर्डर आईडी: {{2}}
सामान: {{3}}
कुल राशि: {{4}}
भुगतान पूरा करने के लिए नीचे "अभी भुगतान करें" पर टैप करें। भुगतान की पुष्टि होते ही हम आपका ऑर्डर भेज देंगे।
```
Button text: `अभी भुगतान करें` (same dynamic URL). Footer: `अपडेट बंद करने के लिए STOP भेजें`

`payment_received`:
```
भुगतान प्राप्त हुआ ✅
नमस्ते {{1}}, हमें आपका {{2}} का भुगतान ऑर्डर {{3}} के लिए मिल गया है। हम आपका शहद सावधानी से पैक करेंगे और भेजते ही ट्रैकिंग लिंक साझा करेंगे। साधना हनी चुनने के लिए धन्यवाद!
```

`order_shipped`:
```
खुशखबरी, {{1}}! आपका साधना हनी ऑर्डर {{2}} भेज दिया गया है (कूरियर: {{3}})। अपना पार्सल ट्रैक करने के लिए नीचे "ऑर्डर ट्रैक करें" पर टैप करें।
```
Button text: `ऑर्डर ट्रैक करें`

**Arabic (`ar`)**: for the UAE / Gulf market

`order_confirmation`:
```
مرحباً {{1}}، شكراً لطلبك من Sadhana Honey! 🍯
رقم الطلب: {{2}}
المنتجات: {{3}}
المجموع: {{4}}
اضغط على "ادفع الآن" بالأسفل لإتمام الدفع. سنشحن طلبك فور تأكيد الدفع.
```
Button text: `ادفع الآن`. Footer: `أرسل STOP لإيقاف التحديثات`

`payment_received`:
```
تم استلام الدفع ✅
مرحباً {{1}}، استلمنا دفعتك بقيمة {{2}} للطلب {{3}}. سنغلّف العسل بعناية ونرسل لك رابط التتبع فور الشحن. شكراً لاختيارك Sadhana Honey!
```

`order_shipped`:
```
أخبار سارة يا {{1}}! تم شحن طلبك {{2}} من Sadhana Honey عبر {{3}}. اضغط على "تتبع الطلب" بالأسفل لمتابعة شحنتك.
```
Button text: `تتبع الطلب`

## 9. Before going live checklist

- [ ] Business verification done; display name approved
- [ ] Permanent System User token in `WA_TOKEN`; temporary token no longer used
- [ ] All 5 templates **Approved** (and translations, if `WA_TEMPLATE_LANGS` lists them)
- [ ] Webhook verified, `messages` subscribed, `WA_APP_SECRET` set, app in Live mode
- [ ] Payment method added in WhatsApp Manager
- [ ] Place a real test order: owner alert arrives, customer gets the Pay Now link,
      `/admin/orders` shows "delivered"/"read" in the WhatsApp column
- [ ] Reply `STOP` from the customer phone → the next "payment received" isn't sent to it

## Troubleshooting (see the `whatsapp_messages.error` column or `/admin/orders`)

| Error | Meaning / fix |
|---|---|
| `131030` recipient not in allowed list | You're on the test number; add the recipient in API Setup or use your real number |
| `132001` template does not exist | Name/language mismatch or not approved yet. Check spelling and language code (`en` vs `en_US`) |
| `132000` number of parameters mismatch | Template body has a different number of `{{n}}` than the code sends (see the counts above) |
| `132018` parameter issue | New line/tab in a variable. The code strips these; report it if it still happens |
| `190` / HTTP 401 | Token expired or revoked: generate a new System User token |
| `131026` message undeliverable | Number isn't on WhatsApp, or the user blocked you / is on an old app version |
| `131047` re-engagement | You sent a *free-form* message outside 24 h. This app only sends templates, so this shouldn't happen |
| Messages say `dry_run` | `WA_TOKEN`/`WA_PHONE_ID` aren't set, so the app is only logging |
