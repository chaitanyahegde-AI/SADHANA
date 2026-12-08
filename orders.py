"""Order lifecycle: create -> (WhatsApp alerts) -> paid -> shipped.

WhatsApp messages are sent only AFTER the DB transaction commits, and
send failures are logged, never raised: the order is always saved.
"""
import logging
import re
import secrets

import phonenumbers

import config
import pricing
import whatsapp
from db import get_db

log = logging.getLogger("sadhana.orders")

COUNTRY_NAMES = {code: name for code, name, _ in pricing.COUNTRIES}
CONSENT_TEXT = "I agree to receive order updates on WhatsApp"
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
        "wa_consent": data.get("wa_consent") is True,
        "lang": re.sub(r"[^A-Za-z_-]", "", str(data.get("lang") or config.WA_DEFAULT_LANG))[:10] or "en",
    }
    customer["full_address"] = ", ".join(x for x in (
        customer["address"], customer["city"],
        f"{customer['state']} {customer['postal_code']}".strip(),
        COUNTRY_NAMES[country]) if x)
    return customer


# ------------------------------------------------------------------ helpers
def items_text(items):
    return ", ".join(f"{it['product_name']} x{it['quantity']}" for it in items)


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


def customer_opted_in(order):
    """Order-level consent AND the customer hasn't replied STOP since."""
    if not order.get("wa_consent") or not order.get("phone_e164"):
        return False
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("SELECT wa_opt_in FROM customers WHERE customer_id=%s", (order["customer_id"],))
        row = cur.fetchone()
        return bool(row and row[0])
    finally:
        cur.close()
        conn.close()


def _find_or_create_customer(cur, c, session_email):
    row = None
    if session_email:
        cur.execute("SELECT customer_id FROM customers WHERE email=%s", (session_email,))
        row = cur.fetchone()
    if not row:
        cur.execute("SELECT customer_id FROM customers WHERE phone_e164=%s ORDER BY customer_id LIMIT 1",
                    (c["phone_e164"],))
        row = cur.fetchone()
    if not row and c["email"]:
        cur.execute("SELECT customer_id FROM customers WHERE email=%s", (c["email"],))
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
            (c["name"], c["email"], c["phone_e164"].lstrip("+"), c["phone_e164"], c["full_address"],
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
    Returns the saved order dict (with 'wa_owner' / 'wa_customer' send results)."""
    if not isinstance(payload, dict):
        raise OrderError("Invalid request.")
    c = validate_customer(payload.get("customer") or {})

    conn = get_db()
    cur = conn.cursor()
    try:
        q = pricing.quote(cur, payload.get("items"), c["country"], payload.get("currency"),
                          payload.get("delivery") or "standard")
        customer_id = _find_or_create_customer(cur, c, session_email)

        if c["wa_consent"]:
            cur.execute("UPDATE customers SET wa_opt_in=1, wa_opt_in_at=NOW() WHERE customer_id=%s",
                        (customer_id,))
            cur.execute(
                "INSERT INTO whatsapp_consents (customer_id, phone_e164, consent, source, consent_text, ip, user_agent) "
                "VALUES (%s, %s, 1, 'checkout', %s, %s, %s)",
                (customer_id, c["phone_e164"], CONSENT_TEXT, ip, (user_agent or "")[:255]))

        pay_token = secrets.token_urlsafe(24)
        cur.execute(
            "INSERT INTO orders (customer_id, order_status, pay_token, customer_name, phone_e164, "
            "shipping_address, country, currency, fx_rate, subtotal, shipping_fee, tax, total, "
            "delivery_option, wa_consent, preferred_lang) "
            "VALUES (%s, 'pending_payment', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (customer_id, pay_token, c["name"], c["phone_e164"], c["full_address"], q["country"],
             q["currency"], q["fx_rate"], q["subtotal"], q["shipping"], q["tax"], q["total"],
             q["delivery"], int(c["wa_consent"]), c["lang"]))
        order_id = cur.lastrowid
        order_code = f"SAD{1000 + order_id}"
        cur.execute("UPDATE orders SET order_code=%s WHERE order_id=%s", (order_code, order_id))

        cur.executemany(
            "INSERT INTO order_items (order_id, product_id, product_name, quantity, price_per_unit) "
            "VALUES (%s, %s, %s, %s, %s)",
            [(order_id, ln["product_id"], ln["name"], ln["qty"], ln["unit_price"]) for ln in q["lines"]])
        cur.executemany("UPDATE products SET stock = GREATEST(stock - %s, 0) WHERE product_id=%s",
                        [(ln["qty"], ln["product_id"]) for ln in q["lines"]])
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
    order["wa_owner"] = notify_owner_new_order(order)
    order["wa_customer"] = notify_customer_confirmation(order) if c["wa_consent"] else None
    return order


# ------------------------------------------------------------------ notifications
def notify_owner_new_order(order):
    # new_order: "New order {{1}} from {{2}} ({{3}}). Items: {{4}}. Total: {{5}}. Address: {{6}}"
    return whatsapp.send_template(
        config.OWNER_NUMBER, "new_order",
        [order["order_code"], order["customer_name"], order["phone_e164"],
         items_text(order["items"]), order["total_fmt"], order["shipping_address"]],
        lang=config.WA_DEFAULT_LANG, order_id=order["order_id"])


def notify_customer_confirmation(order):
    # order_confirmation: {{1}} name {{2}} order id {{3}} items {{4}} total; button /pay/{{1}}
    if not customer_opted_in(order):
        return None
    return whatsapp.send_template(
        order["phone_e164"], "order_confirmation",
        [order["customer_name"], order["order_code"], items_text(order["items"]), order["total_fmt"]],
        lang=order["preferred_lang"], button_param=order["pay_token"], order_id=order["order_id"])


def notify_paid(order):
    results = {}
    if customer_opted_in(order):
        # payment_received: {{1}} name {{2}} amount {{3}} order id
        results["customer"] = whatsapp.send_template(
            order["phone_e164"], "payment_received",
            [order["customer_name"], order["total_fmt"], order["order_code"]],
            lang=order["preferred_lang"], order_id=order["order_id"])
    # owner_payment_alert: {{1}} order id {{2}} amount {{3}} method {{4}} name
    results["owner"] = whatsapp.send_template(
        config.OWNER_NUMBER, "owner_payment_alert",
        [order["order_code"], order["total_fmt"], (order["payment_method"] or "").upper(),
         order["customer_name"]],
        lang=config.WA_DEFAULT_LANG, order_id=order["order_id"])
    return results


def notify_shipped(order):
    if not customer_opted_in(order):
        return None
    # order_shipped: {{1}} name {{2}} order id {{3}} courier; button /track/{{1}}
    return whatsapp.send_template(
        order["phone_e164"], "order_shipped",
        [order["customer_name"], order["order_code"], order["courier"] or "our courier partner"],
        lang=order["preferred_lang"], button_param=order["pay_token"], order_id=order["order_id"])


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
        return changed
    finally:
        cur.close()
        conn.close()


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
        return changed
    finally:
        cur.close()
        conn.close()


def record_opt_out(phone_e164, source="whatsapp_stop"):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("SELECT customer_id FROM customers WHERE phone_e164=%s", (phone_e164,))
        ids = [r[0] for r in cur.fetchall()]
        cur.execute("UPDATE customers SET wa_opt_in=0 WHERE phone_e164=%s", (phone_e164,))
        cur.execute(
            "INSERT INTO whatsapp_consents (customer_id, phone_e164, consent, source, consent_text) "
            "VALUES (%s, %s, 0, %s, 'Customer replied STOP')",
            (ids[0] if ids else None, phone_e164, source))
        conn.commit()
    finally:
        cur.close()
        conn.close()
