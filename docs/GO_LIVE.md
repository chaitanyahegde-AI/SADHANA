# Run Sadhana and go live: payments (no cash on delivery)

Customers pay online before you ship: **UPI** (QR, or PhonePe Payment Gateway). The shop sells within India only for now.
There is no cash-on-delivery option anywhere in the store or the admin.
All order updates and customer messages happen **on the website** (the customer's order page and
Admin → Messages), so there is no WhatsApp or Meta account to set up.

---

## Step 1: Run it on your computer (10 minutes)

1. Install **Python 3.11 or newer** from python.org. On the first installer screen tick **"Add python.exe to PATH"**.
2. Install **MySQL Server 8** (dev.mysql.com → MySQL Community Server). Remember the root password you set.
3. Get the project from GitHub (branch `claude/awesome-ptolemy-w6lj07`):
   `git clone -b claude/awesome-ptolemy-w6lj07 https://github.com/chaitanyahegde-AI/SADHANA.git`
4. Double-click **`START_SADHANA.bat`**. Type your **MySQL password** when asked. That is the only question.
5. It installs everything, creates the database, adds starter products, runs the tests, and opens
   the **home page** (http://localhost:5000) in your browser.
6. The black window shows the **admin login** (also saved in the `.env` file). Admin page: http://localhost:5000/admin

Next time: just double-click `START_SADHANA.bat` again. Keep the black window open while the shop runs.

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
   That UTR also arrives in **Admin → Messages** as a message from the customer.
2. You check your bank / UPI app for the amount and order number (it is in the payment note).
3. In **Admin → Orders**, press **Mark paid** (method UPI, paste the UTR).
   "Payment received" is posted on the customer's order page automatically.
4. When you post it, press **Mark shipped** with the courier name and tracking link.
   The tracking link is posted on the order page. Later press **Mark delivered**:
   the customer is asked to rate what they bought.

Orders that are never paid stay in "Pending payment". You can **Cancel** them; stock goes back.

---

## Step 2b: PhonePe Payment Gateway (UPI confirmed automatically)

With this on, the pay page shows a big **Pay now** button. The customer pays by any UPI app, card or
net banking, and the order becomes **Paid** by itself with the receipt posted on their order page.
The QR + Mark paid stays underneath as a backup.

1. In the **PhonePe Business** app (or business.phonepe.com) open **Payment Gateway / Online payments**,
   finish the KYC, and add your website address.
2. Open **Developer settings** and copy the **Client ID**, **Client Secret** and **Client Version**.
   Start with the **test (UAT)** keys.
3. Open `.env` in Notepad and fill (never paste these anywhere else):
   ```
   PHONEPE_CLIENT_ID=...
   PHONEPE_CLIENT_SECRET=...
   PHONEPE_CLIENT_VERSION=1
   PHONEPE_ENV=sandbox
   ```
4. Restart. Place a test order and press **Pay now**: PhonePe's test page opens. Pay, and you come back to a
   "Payment received" page; Admin → Payments shows it under **Paid** with the customer's UPI ID and UTR.
5. When the site is online (Step 5), add the webhook in the PhonePe dashboard:
   URL `https://your-domain.in/webhook/phonepe`, choose a **username** and **password**, and put the same in `.env`:
   ```
   PHONEPE_WEBHOOK_USER=...
   PHONEPE_WEBHOOK_PASSWORD=...
   ```
   The webhook confirms payments even if the customer closes the browser before coming back.
6. Going live: switch to the **live** keys and set `PHONEPE_ENV=production`. PhonePe may ask you to finish their
   test sign-off first.

Safety: the website never trusts the browser or the webhook text for "paid". It always asks PhonePe's
status service and checks the amount matches the order before marking it paid.

---

## Step 3: Customer messages

* Every order has its own conversation. The customer sees it on their order page
  (the link after checkout, and under My account → Orders).
* You answer in **Admin → Messages**. The side menu shows how many are unread, and the screen
  checks for new messages every 15 seconds. Quick-reply buttons fill in common answers.
* Keep the admin page open on your phone or computer during the day so you see new messages.
* **Admin → Payments** has three lists: **Unpaid** (customers who say they paid are on top, with the
  UPI ID and UTR they typed), **Paid**, and **Not seen** (customers who haven't opened your latest update).
  Use **Remind** / **Remind all unpaid** for payment reminders, and **Text** or **Call** for anyone not seeing updates.
* **Phone notifications:** customers tap **Notify me** on their order page and get a notification each time
  you reply or the order moves. START_SADHANA.bat creates the keys; it needs the site on https (or localhost).
  Put your email in `VAPID_SUBJECT=mailto:you@example.com` in `.env`.
* **Email copies (optional):** fill `SMTP_*` in `.env` (for Gmail use an App Password) and customers who
  gave an email also get each update by email.

---

## Step 4: Selling abroad (off for now)

The shop sells **within India only**: checkout shows only India and prices are in rupees.
Selling abroad later needs an international payment provider added to the code; ask for it when
you are ready.

---

## Step 5: Put the shop online free (Render + TiDB Cloud)

Customers open their order page and the payment page on their phones, so the shop must be on the
internet. The free setup: **TiDB Cloud** for the database (MySQL-compatible) and **Render** for the website.

1. **TiDB Cloud** (tidbcloud.com): sign up → create a free **Starter** cluster (region Singapore or Mumbai if offered)
   → **Connect** → choose "General" / Python → note **host**, **port** (4000), **user** (like `abcd1234.root`)
   and **password** (generate one and copy it).
2. **Render** (render.com): sign up with GitHub → **New → Blueprint** → pick this repository and the branch
   `claude/awesome-ptolemy-w6lj07`. Render reads `render.yaml` and asks for:
   `DB_HOST`, `DB_USER`, `DB_PASSWORD` (from TiDB), `ADMIN_PASSWORD` (choose a strong one), `UPI_VPA`
   (your UPI ID). Optional: `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` copied from your computer's `.env`.
3. Press **Apply**. The first deploy installs everything, creates the tables (secure connection) and adds
   the starter products. Your shop is at `https://sadhana-honey.onrender.com` (or the name Render shows).
4. Every `git push` to that branch updates the live shop automatically. Tables are upgraded on each deploy;
   nothing is ever deleted.

Free-plan limits: the site **sleeps after 15 minutes** without visitors and the next visitor waits about a
minute. Your orders are safe in TiDB. Product photos come from the repository, so nothing is lost when it sleeps.
To end the wait, upgrade the Render service to a paid instance later; no code changes.

Before launch: if the admin dashboard shows **Sample data is still in your shop**, click **Remove sample data**.
Then edit or hide the starter products in **Admin → Products** and add your real photos.

`docs/GLOBALIZATION.md` covers export paperwork and international shipping for later.

---

## Launch checklist

- [ ] Test order: the order page shows "Thank you..." and the payment options
- [ ] Send a message from the order page → it appears in Admin → Messages → reply → the reply shows on the order page
- [ ] Paid by UPI → Mark paid → "Payment received" appears on the order page
- [ ] PhonePe (if used): Pay now → test payment → order turns Paid by itself; webhook added with live keys
- [ ] Mark shipped → tracking link appears; Mark delivered → review form appears
- [ ] Sample data removed, real products, prices and photos in place
- [ ] Policy pages (`templates/legal/`) read and correct
- [ ] Admin password changed if you have shared it; `.env` never uploaded to GitHub
