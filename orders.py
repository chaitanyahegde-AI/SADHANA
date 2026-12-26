"""Order lifecycle: create -> paid -> shipped -> delivered.

Every step posts an automatic update to the order's message thread
(see messages.py), which the customer reads on their order page.
"""
import logging
import re
import secrets

import phonenumbers

import messages
import pricing
from db import get_db

log = logging.getLogger("sadhana.orders")

COUNTRY_NAMES = {code: name for code, name, _ in pricing.COUNTRIES}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class OrderError(ValueError):
    pass


# ------------------------------------------------------------------ validation
def normalize_phone(dial_code, number):
    """Returns the number in E.164 (+919876543210) or raises OrderError."""
    number = (number or "").strip()
    if number.startswith("+"):
        raw = "+" + re.sub(r"\D", "", number)
    else:
        digits = re.sub(r"\D", "", number).lstrip("0")
        raw = "+" + re.sub(r"\D", "", dial_code or "") + digits
    try:
        parsed = phonenumbers.parse(raw, None)
    except phonenumbers.NumberParseException:
        raise OrderError("Please enter a valid phone number.")
    if not phonenumbers.is_valid_number(parsed):
        raise OrderError("Please enter a valid phone number.")
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def _text(data, key, min_len, max_len, label):
    value = re.sub(r"\s+", " ", str(data.get(key) or "")).strip()
    if len(value) < min_len:
        raise OrderError(f"Please enter your {label}.")
    return value[:max_len]


def validate_customer(data):
    country = str(data.get("country") or "IN").upper()
    if country not in COUNTRY_NAMES:
        raise OrderError("Please choose a delivery country.")
    email = str(data.get("email") or "").strip()[:255]
    if email and not EMAIL_RE.match(email):
        raise OrderError("Please enter a valid email or leave it empty.")
    customer = {
        "name": _text(data, "name", 2, 100, "name"),
        "phone_e164": normalize_phone(data.get("dial_code"), data.get("phone")),
        "email": email or None,
        "address": _text(data, "address", 5, 500, "full delivery address"),
        "city": _text(data, "city", 2, 100, "city"),
        "state": re.sub(r"\s+", " ", str(data.get("state") or "")).strip()[:100],
        "postal_code": _text(data, "postal_code", 3, 20, "PIN / postal code"),
        "country": country,
        "lang": re.sub(r"[^A-Za-z_-]", "", str(data.get("lang") or "en"))[:10] or "en",
    }
    customer["full_address"] = ", ".join(x for x in (
        customer["address"], customer["city"],
        f"{customer['state']} {customer['postal_code']}".strip(),
        COUNTRY_NAMES[country]) if x)
    return customer


# ------------------------------------------------------------------ helpers
def items_text(items):
    return ", ".join(f"{it['product_name']} x{it['quantity']}" for it in items)


def load_order_by_code(order_code):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("SELECT order_id FROM orders WHERE order_code=%s", (order_code,))
        row = cur.fetchone()
    finally:
        cur.close()
        conn.close()
    return load_order(row[0]) if row else None


def load_order(order_id=None, pay_token=None):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        if order_id is not None:
            cur.execute("SELECT * FROM orders WHERE order_id=%s", (order_id,))
        else:
            cur.execute("SELECT * FROM orders WHERE pay_token=%s", (pay_token,))
        order = cur.fetchone()
        if not order:
            return None
        cur.execute(
            "SELECT oi.product_id, COALESCE(oi.product_name, p.product_name) AS product_name, "
            "oi.quantity, oi.price_per_unit FROM order_items oi "
            "LEFT JOIN products p ON p.product_id = oi.product_id WHERE oi.order_id=%s",
            (order["order_id"],))
        order["items"] = cur.fetchall()
        cur.execute("SELECT status, note, created_at FROM order_events WHERE order_id=%s ORDER BY created_at, id",
                    (order["order_id"],))
        order["events"] = cur.fetchall()
        order["total_fmt"] = pricing.format_money(order["total"] or 0, order["currency"] or "INR")
        return order
    finally:
        cur.close()
        conn.close()


ACCOUNT = "(password IS NOT NULL OR email_verified = 1)"


def _find_or_create_customer(cur, c, session_email):
    """The customer record for this order. A guest's order never joins somebody's account: typing an email
    or phone number does not prove it is yours, and an account shows its orders and addresses."""
    row, email = None, c["email"]
    if session_email:
        cur.execute("SELECT customer_id FROM customers WHERE email=%s", (session_email,))
        row = cur.fetchone()
    if not row and email:
        cur.execute(f"SELECT customer_id, {ACCOUNT} FROM customers WHERE email=%s", (email,))
        found = cur.fetchone()
        if found and found[1]:
            email = None                      # belongs to an account: the order keeps it as contact_email only
        else:
            row = found
    if not row and not email:
        cur.execute(f"SELECT customer_id FROM customers WHERE phone_e164=%s AND email IS NULL AND NOT {ACCOUNT} "
                    "ORDER BY customer_id LIMIT 1", (c["phone_e164"],))
        row = cur.fetchone()

    if row:
        customer_id = row[0]
        cur.execute(
            "UPDATE customers SET phone=%s, phone_e164=%s, address=%s, country=%s, preferred_lang=%s, "
            "name=COALESCE(NULLIF(name, ''), %s) WHERE customer_id=%s",
            (c["phone_e164"].lstrip("+"), c["phone_e164"], c["full_address"], c["country"],
             c["lang"], c["name"], customer_id))
    else:
        cur.execute(
            "INSERT INTO customers (name, email, phone, phone_e164, address, country, preferred_lang) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (c["name"], email, c["phone_e164"].lstrip("+"), c["phone_e164"], c["full_address"],
             c["country"], c["lang"]))
        customer_id = cur.lastrowid
    return customer_id


def _save_address(cur, customer_id, c):
    """Remember the delivery address in the customer's account (no duplicates)."""
    cur.execute("SELECT address_id FROM addresses WHERE customer_id=%s AND line1=%s AND postal_code=%s",
                (customer_id, c["address"], c["postal_code"]))
    if cur.fetchone():
        return
    cur.execute("SELECT COUNT(*) FROM addresses WHERE customer_id=%s", (customer_id,))
    first = cur.fetchone()[0] == 0
    cur.execute(
        "INSERT INTO addresses (customer_id, label, name, phone_e164, line1, city, state, postal_code, country, is_default) "
        "VALUES (%s, 'Home', %s, %s, %s, %s, %s, %s, %s, %s)",
        (customer_id, c["name"], c["phone_e164"], c["address"], c["city"], c["state"], c["postal_code"],
         c["country"], int(first)))


def add_event(cur, order_id, status, note):
    cur.execute("INSERT INTO order_events (order_id, status, note) VALUES (%s, %s, %s)", (order_id, status, note))


# ------------------------------------------------------------------ create
def create_order(payload, ip=None, user_agent=None, session_email=None):
    """payload = {"customer": {...}, "items": [{"product_id", "qty"}], "currency": "USD"}.
    Returns the saved order dict."""
    if not isinstance(payload, dict):
        raise OrderError("Invalid request.")
    customer = payload.get("customer")
    c = validate_customer(customer if isinstance(customer, dict) else {})

    conn = get_db()
    cur = conn.cursor()
    try:
        q = pricing.quote(cur, payload.get("items"), c["country"], payload.get("currency"),
                          payload.get("delivery") or "standard")
        customer_id = _find_or_create_customer(cur, c, session_email)

        pay_token = secrets.token_urlsafe(24)
        cur.execute(
            "INSERT INTO orders (customer_id, order_status, pay_token, customer_name, phone_e164, "
            "contact_email, shipping_address, country, currency, fx_rate, subtotal, shipping_fee, tax, total, "
            "delivery_option, preferred_lang) "
            "VALUES (%s, 'pending_payment', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (customer_id, pay_token, c["name"], c["phone_e164"], c["email"], c["full_address"], q["country"],
             q["currency"], q["fx_rate"], q["subtotal"], q["shipping"], q["tax"], q["total"],
             q["delivery"], c["lang"]))
        order_id = cur.lastrowid
        order_code = f"SAD{1000 + order_id}"
        cur.execute("UPDATE orders SET order_code=%s WHERE order_id=%s", (order_code, order_id))

        cur.executemany(
            "INSERT INTO order_items (order_id, product_id, product_name, quantity, price_per_unit) "
            "VALUES (%s, %s, %s, %s, %s)",
            [(order_id, ln["product_id"], ln["name"], ln["qty"], ln["unit_price"]) for ln in q["lines"]])
        # Take the stock only if it is still there: two people may be buying the last bottle right now.
        for ln in sorted(q["lines"], key=lambda ln: ln["product_id"]):
            cur.execute("UPDATE products SET stock = stock - %s WHERE product_id=%s AND stock >= %s",
                        (ln["qty"], ln["product_id"], ln["qty"]))
            if cur.rowcount != 1:
                raise OrderError(f"Sorry, {ln['name']} was just sold. Please check your cart and try again.")
        cur.execute("INSERT INTO order_events (order_id, status, note) VALUES (%s, 'pending_payment', 'Order placed')",
                    (order_id,))
        if session_email:
            _save_address(cur, customer_id, c)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

    order = load_order(order_id)
    notify_placed(order)
    return order


# ------------------------------------------------------------------ automatic messages
def _first(order):
    return (order.get("customer_name") or "there").split(" ")[0]


def notify_placed(order):
    messages.post(order["order_id"], "store", (
        f"Thank you, {_first(order)}! We have your order {order['order_code']} "
        f"({items_text(order['items'])}) for {order['total_fmt']}.\n"
        "Next step: tap Pay now on this page. As soon as your payment is confirmed we pack your order "
        "and post every update here. You can reply here any time if you have a question."), auto=True)


def notify_paid(order):
    method = {"upi": "UPI", "bank": "bank transfer",
              "phonepe": "UPI (PhonePe)"}.get(
        (order.get("payment_method") or "").lower(), (order.get("payment_method") or "").upper())
    messages.post(order["order_id"], "store", (
        f"Payment of {order['total_fmt']} received by {method}. Thank you! "
        "We are packing your order now and will message you here when it ships."), auto=True)


def notify_shipped(order):
    text = f"Good news: order {order['order_code']} has shipped"
    text += f" with {order['courier']}." if order.get("courier") else "."
    if order.get("tracking_url"):
        text += f"\nTrack your parcel: {order['tracking_url']}"
    messages.post(order["order_id"], "store", text, auto=True)


def notify_delivered(order):
    messages.post(order["order_id"], "store", (
        f"Order {order['order_code']} is delivered. We hope you enjoy it! "
        "If you have a minute, please rate what you bought below; it really helps a small shop."), auto=True)


def notify_cancelled(order, note):
    messages.post(order["order_id"], "store", (
        f"Order {order['order_code']} was cancelled ({note.lower()}). "
        "If this is a mistake, reply here and we will sort it out."), auto=True)


# ------------------------------------------------------------------ state changes
def mark_paid(order_id, method, ref=None, amount=None, currency=None):
    """Idempotent: only the first call for an order changes it and sends messages.
    Returns True if this call marked it paid."""
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE orders SET order_status='paid', paid_at=NOW(), payment_method=%s, payment_ref=%s "
            "WHERE order_id=%s AND order_status='pending_payment'",
            (method, ref, order_id))
        if cur.rowcount != 1:
            conn.rollback()
            return False
        cur.execute("SELECT total, currency FROM orders WHERE order_id=%s", (order_id,))
        total, cur_code = cur.fetchone()
        cur.execute(
            "INSERT INTO payments (order_id, payment_method, payment_status, amount, currency, provider_ref) "
            "VALUES (%s, %s, 'Completed', %s, %s, %s)",
            (order_id, method, amount if amount is not None else total, currency or cur_code, ref))
        add_event(cur, order_id, "paid", f"Payment received ({method.upper()})")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

    notify_paid(load_order(order_id))
    return True


def record_late_payment(order_id, method, ref, amount, currency):
    """Money that arrived after the order was cancelled: keep a record once, and tell both sides."""
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("UPDATE orders SET payment_method=%s, payment_ref=%s WHERE order_id=%s "
                    "AND order_status='cancelled' AND payment_ref IS NULL", (method, ref, order_id))
        if cur.rowcount != 1:
            conn.rollback()
            return False
        cur.execute("INSERT INTO payments (order_id, payment_method, payment_status, amount, currency, provider_ref) "
                    "VALUES (%s, %s, 'Refund due', %s, %s, %s)", (order_id, method, amount, currency, ref))
        add_event(cur, order_id, "cancelled", "Paid after cancelling: refund due")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()
    messages.post(order_id, "store", (
        f"We received {pricing.format_money(amount, currency)} after this order was cancelled. "
        "We will refund it to the account you paid from."), auto=True, alert_store=True)
    return True


def mark_shipped(order_id, courier, tracking_url):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE orders SET order_status='shipped', shipped_at=NOW(), courier=%s, tracking_url=%s "
            "WHERE order_id=%s AND order_status='paid'",
            (courier, tracking_url, order_id))
        changed = cur.rowcount == 1
        if changed:
            add_event(cur, order_id, "shipped", f"Shipped with {courier}" if courier else "Shipped")
        conn.commit()
    finally:
        cur.close()
        conn.close()
    if changed:
        notify_shipped(load_order(order_id))
    return changed


def mark_delivered(order_id):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("UPDATE orders SET order_status='delivered', delivered_at=NOW() "
                    "WHERE order_id=%s AND order_status='shipped'", (order_id,))
        changed = cur.rowcount == 1
        if changed:
            add_event(cur, order_id, "delivered", "Delivered")
        conn.commit()
    finally:
        cur.close()
        conn.close()
    if changed:
        notify_delivered(load_order(order_id))
    return changed


def cancel_order(order_id, note="Cancelled"):
    """Only unpaid orders can be cancelled here (refund paid ones from your payment dashboard first)."""
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("UPDATE orders SET order_status='cancelled' WHERE order_id=%s AND order_status='pending_payment'",
                    (order_id,))
        changed = cur.rowcount == 1
        if changed:
            cur.execute("SELECT product_id, quantity FROM order_items WHERE order_id=%s", (order_id,))
            cur.executemany("UPDATE products SET stock = stock + %s WHERE product_id=%s",
                            [(q, pid) for pid, q in cur.fetchall() if pid])
            add_event(cur, order_id, "cancelled", note)
        conn.commit()
    finally:
        cur.close()
        conn.close()
    if changed:
        notify_cancelled(load_order(order_id), note)
    return changed
