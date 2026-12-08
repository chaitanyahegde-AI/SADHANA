import hmac
import json
import logging
import os
import re
import secrets
import time
from collections import defaultdict, deque
from decimal import Decimal

from authlib.integrations.flask_client import OAuth
from flask import (Flask, abort, g, jsonify, redirect, render_template, request,
                   session, url_for)
from markupsafe import Markup
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

import config
import orders as order_service
import payments
import pricing
import whatsapp
from db import get_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("sadhana")

app = Flask(__name__)
app.secret_key = config.SECRET_KEY
# Behind a reverse proxy (Render, Railway, nginx, Cloudflare) so request.remote_addr is the real client.
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

oauth = OAuth(app)
oauth.register(
    name='google',
    client_id=os.environ.get('GOOGLE_CLIENT_ID'),
    client_secret=os.environ.get('GOOGLE_CLIENT_SECRET'),
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid email profile'},
)


# =====================================================================
# Currency display (Phase 3)
# =====================================================================
def display_currency():
    if "display_currency" not in g:
        cur_code = session.get("currency")
        if cur_code not in config.SUPPORTED_CURRENCIES:
            # Cloudflare (and some hosts) send the visitor's country in a header.
            country = request.headers.get("CF-IPCountry") or request.headers.get("X-Country-Code")
            cur_code = (pricing.display_currency_for_country(country.upper())
                        if country and country.upper() != "XX" else "INR")
        rate = Decimal(1)
        if cur_code != "INR":
            conn = get_db()
            c = conn.cursor()
            try:
                rate = pricing.get_rate(c, cur_code)
            except pricing.QuoteError:
                cur_code = "INR"
            finally:
                c.close()
                conn.close()
        g.display_currency, g.display_rate = cur_code, rate
    return g.display_currency, g.display_rate


@app.template_filter("price")
def price_filter(amount_inr):
    """{{ product.price|price }} -> '₹199.00' or '$2.25' in the visitor's currency."""
    code, rate = display_currency()
    return pricing.format_money(Decimal(str(amount_inr or 0)) * rate, code)


@app.context_processor
def inject_globals():
    code, _ = display_currency()
    return {"display_currency": code, "supported_currencies": config.SUPPORTED_CURRENCIES,
            "store_name": config.STORE_NAME, "csrf_token": csrf_token}


@app.route("/set_currency/<code>")
def set_currency(code):
    if code.upper() in config.SUPPORTED_CURRENCIES:
        session["currency"] = code.upper()
    return redirect(request.referrer or url_for("products_page"))


# =====================================================================
# Small security helpers
# =====================================================================
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def check_csrf():
    sent = request.form.get("csrf") or request.headers.get("X-CSRF-Token") or ""
    if not hmac.compare_digest(sent, session.get("csrf", "")):
        abort(400, "Invalid or expired form. Please reload the page.")


_rate_hits = defaultdict(deque)


def rate_limited(key, limit, window):
    now = time.time()
    hits = _rate_hits[key]
    while hits and hits[0] < now - window:
        hits.popleft()
    if len(hits) >= limit:
        return True
    hits.append(now)
    return False


def require_admin():
    if not session.get("admin"):
        abort(redirect(url_for("admin_login")))


# =====================================================================
# Store pages (existing)
# =====================================================================
@app.route("/")
def home():
    return render_template("index.html")


@app.route("/products")
def products_page():
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM products")
    products = cursor.fetchall()
    cursor.close()
    conn.close()

    mapped = [{
        'product_id': p.get('product_id'),
        'name': p.get('product_name') or p.get('name'),
        'desc': p.get('description') or p.get('desc') or 'Our pure natural honey.',
        'price': p.get('price') or 0,
        'image': p.get('image') or '/static/sidehon.jpeg'
    } for p in products]

    if not mapped:
        mapped = [{'product_id': 0, 'name': 'Sample Honey', 'desc': 'Pure natural honey (demo item).',
                   'price': '199.00', 'image': '/static/sidehon.jpeg'}]

    return render_template("products.html", products=mapped)


@app.route("/order/<int:product_id>")
def order_page(product_id):
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM products WHERE product_id=%s", (product_id,))
    product = cursor.fetchone()
    cursor.execute("""
        SELECT r.*, c.name
        FROM reviews r
        JOIN customers c ON r.customer_id = c.customer_id
        WHERE r.product_id=%s
        ORDER BY r.review_date DESC
    """, (product_id,))
    reviews = cursor.fetchall()
    cursor.close()
    conn.close()

    if not product:
        if product_id == 0:
            product = {'product_id': 0, 'name': 'Sample Honey', 'desc': 'Pure natural honey (demo item).',
                       'price': '199.00', 'image': '/static/sidehon.jpeg'}
        else:
            abort(404)
    product.setdefault('name', product.get('product_name'))
    product.setdefault('desc', product.get('description'))

    return render_template("order.html", product=product, reviews=reviews)


@app.route("/about")
def about():
    return render_template("about.html")


# =====================================================================
# Cart (session based, unchanged behaviour)
# =====================================================================
def _cart_products(cart_items):
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    products, total = [], 0
    for item in cart_items:
        cursor.execute("SELECT * FROM products WHERE product_id=%s", (item["product_id"],))
        p = cursor.fetchone()
        if p:
            p["qty"] = item["qty"]
            p["subtotal"] = float(p["price"]) * item["qty"]
            total += p["subtotal"]
            products.append(p)
    cursor.close()
    conn.close()
    return products, total


@app.route("/add_to_cart/<int:product_id>/<int:qty>")
def add_to_cart(product_id, qty):
    session.setdefault("cart", []).append({"product_id": product_id, "qty": max(1, min(qty, 50))})
    session.modified = True
    return redirect(url_for("cart"))


@app.route("/buy_now/<int:product_id>/<int:qty>")
@app.route("/checkout/<int:product_id>/<int:qty>")
def buy_now(product_id, qty):
    session["cart"] = [{"product_id": product_id, "qty": max(1, min(qty, 50))}]
    session.modified = True
    return redirect(url_for("checkout_page"))


@app.route("/cart")
def cart():
    products, total = _cart_products(session.get("cart", []))
    return render_template("cart.html", products=products, total=total)


@app.route("/remove_from_cart/<int:index>")
def remove_from_cart(index):
    cart_items = session.get("cart", [])
    if 0 <= index < len(cart_items):
        cart_items.pop(index)
    session["cart"] = cart_items
    session.modified = True
    return redirect(url_for("cart"))


# =====================================================================
# PHASE 1: checkout -> save order -> WhatsApp alert to owner
# =====================================================================
@app.get("/checkout")
def checkout_page():
    cart_items = session.get("cart", [])
    if not cart_items:
        return redirect(url_for("cart"))
    products, _ = _cart_products(cart_items)
    code, _ = display_currency()
    return render_template(
        "checkout.html",
        products=products,
        cart_json=[{"product_id": i["product_id"], "qty": i["qty"]} for i in cart_items],
        countries=pricing.COUNTRIES if config.INTERNATIONAL_ENABLED else pricing.COUNTRIES[:1],
        preferred_currency=code,
        prefill_name=session.get("user_fullname") or "",
        prefill_email=session.get("user") or "",
    )


@app.post("/checkout/quote")
def checkout_quote():
    data = request.get_json(silent=True) or {}
    conn = get_db()
    cur = conn.cursor()
    try:
        q = pricing.quote(cur, data.get("items"), data.get("country"), data.get("currency"))
        return jsonify({"ok": True, "quote": pricing.quote_to_json(q)})
    except pricing.QuoteError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    finally:
        cur.close()
        conn.close()


@app.post("/checkout")
def checkout_submit():
    """JSON in: {"customer": {name, dial_code, phone, email, address, city, state, postal_code,
                              country, wa_consent, lang}, "items": [{product_id, qty}], "currency"}
    JSON out: {"ok": true, "order_id": "SAD1042", "pay_url": ..., ...}"""
    if not request.is_json:
        return jsonify({"ok": False, "error": "Expected JSON"}), 415
    ip = request.remote_addr or "unknown"
    if rate_limited(f"checkout:{ip}", config.CHECKOUT_RATE_LIMIT, config.CHECKOUT_RATE_WINDOW):
        return jsonify({"ok": False, "error": "Too many orders from your network. Please try again later."}), 429

    try:
        order = order_service.create_order(
            request.get_json(silent=True), ip=ip,
            user_agent=request.headers.get("User-Agent"), session_email=session.get("user"))
    except (order_service.OrderError, pricing.QuoteError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    except Exception:
        log.exception("checkout failed")
        return jsonify({"ok": False, "error": "Something went wrong. Please try again."}), 500

    session["cart"] = []
    session.modified = True
    wa_customer = order.get("wa_customer")
    return jsonify({
        "ok": True,
        "order_id": order["order_code"],
        "status": order["order_status"],
        "total": order["total_fmt"],
        "currency": order["currency"],
        "pay_url": url_for("pay_page", token=order["pay_token"], _external=True),
        "whatsapp_sent": bool(wa_customer and wa_customer.get("ok")),
    }), 201


# =====================================================================
# PHASE 2: pay page (UPI / Stripe / PayPal), webhooks, admin mark-paid
# =====================================================================
def _order_or_404(token):
    order = order_service.load_order(pay_token=token)
    if not order:
        abort(404)
    return order


@app.get("/pay/<token>")
def pay_page(token):
    order = _order_or_404(token)
    upi = qr = None
    if order["order_status"] == "pending_payment" and order["currency"] == "INR" and config.UPI_VPA:
        upi = payments.upi_link(order)
        svg = payments.upi_qr_svg(upi)
        qr = Markup(svg) if svg else None
    return render_template(
        "pay.html", order=order, upi_link=upi, upi_qr=qr, upi_vpa=config.UPI_VPA,
        intl_provider=config.INTL_PROVIDER,
        just_paid=request.args.get("status") == "success",
        cancelled=request.args.get("status") == "cancelled",
        error=request.args.get("error"),
        fmt=lambda v: pricing.format_money(v, order["currency"]),
    )


@app.post("/pay/<token>/utr")
def pay_submit_utr(token):
    """Customer tells us their UPI transaction reference so the owner can match it."""
    order = _order_or_404(token)
    utr = re.sub(r"[^A-Za-z0-9]", "", request.form.get("utr", ""))[:40]
    if order["order_status"] == "pending_payment" and 6 <= len(utr) <= 40:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("UPDATE orders SET customer_payment_ref=%s WHERE order_id=%s", (utr, order["order_id"]))
        conn.commit()
        cur.close()
        conn.close()
        return redirect(url_for("pay_page", token=token, error="utr_saved"))
    return redirect(url_for("pay_page", token=token, error="utr_invalid"))


@app.post("/pay/<token>/start")
def pay_start(token):
    """International: create a Stripe Checkout Session / PayPal order on demand and redirect."""
    order = _order_or_404(token)
    if order["order_status"] != "pending_payment" or order["currency"] == "INR":
        return redirect(url_for("pay_page", token=token))
    back = url_for("pay_page", token=token, _external=True)
    try:
        if config.INTL_PROVIDER == "paypal":
            provider_id, url = payments.paypal_checkout_url(
                order, url_for("paypal_return", token=token, _external=True), back + "?status=cancelled")
        else:
            provider_id, url = payments.stripe_checkout_url(
                order, back + "?status=success", back + "?status=cancelled")
    except Exception:
        log.exception("could not start %s payment for %s", config.INTL_PROVIDER, order["order_code"])
        return redirect(url_for("pay_page", token=token, error="provider"))

    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE orders SET provider_session_id=%s WHERE order_id=%s", (provider_id, order["order_id"]))
    conn.commit()
    cur.close()
    conn.close()
    return redirect(url, code=303)


@app.get("/pay/<token>/paypal/return")
def paypal_return(token):
    order = _order_or_404(token)
    paypal_order_id = request.args.get("token", "")
    if order["order_status"] == "pending_payment" and paypal_order_id == order["provider_session_id"]:
        try:
            capture_id, amount, currency = payments.paypal_capture(paypal_order_id)
            if currency == order["currency"] and Decimal(amount) == Decimal(order["total"]):
                order_service.mark_paid(order["order_id"], "paypal", capture_id, Decimal(amount), currency)
                return redirect(url_for("pay_page", token=token, status="success"))
            log.error("PayPal amount mismatch for %s: got %s %s", order["order_code"], amount, currency)
        except payments.PaymentError:
            log.exception("PayPal capture failed for %s", order["order_code"])
    return redirect(url_for("pay_page", token=token, error="provider"))


@app.get("/track/<token>")
def track(token):
    order = _order_or_404(token)
    if order.get("tracking_url"):
        return redirect(order["tracking_url"])
    return redirect(url_for("pay_page", token=token))


@app.post("/webhook/stripe")
def stripe_webhook():
    import stripe
    if not config.STRIPE_WEBHOOK_SECRET:
        log.error("Stripe webhook received but STRIPE_WEBHOOK_SECRET is not set")
        return "not configured", 500
    payload = request.get_data()
    try:
        stripe.Webhook.construct_event(payload, request.headers.get("Stripe-Signature", ""),
                                       config.STRIPE_WEBHOOK_SECRET)
    except (ValueError, stripe.SignatureVerificationError):
        return "invalid signature", 400

    event = json.loads(payload)
    if event.get("type") in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        obj = event["data"]["object"]
        if obj.get("payment_status") == "paid":
            try:
                order_id = int((obj.get("metadata") or {}).get("order_id") or obj.get("client_reference_id"))
            except (TypeError, ValueError):
                log.error("Stripe session %s has no order id", obj.get("id"))
                return jsonify(received=True)
            order = order_service.load_order(order_id)
            if not order:
                log.error("Stripe paid for unknown order %s", order_id)
            elif (obj.get("amount_total") != payments.to_minor_units(order["total"])
                  or (obj.get("currency") or "").upper() != order["currency"]):
                log.error("Stripe amount mismatch for %s: %s %s", order["order_code"],
                          obj.get("amount_total"), obj.get("currency"))
            else:
                order_service.mark_paid(order_id, "stripe", obj.get("payment_intent") or obj.get("id"),
                                        Decimal(obj["amount_total"]) / 100, order["currency"])
    return jsonify(received=True)


STATUS_RANK = {"dry_run": 0, "error": 0, "accepted": 1, "sent": 2, "delivered": 3, "read": 4, "failed": 5}
STOP_WORDS = {"STOP", "UNSUBSCRIBE", "STOP ALL", "OPT OUT", "OPTOUT"}


@app.route("/webhook/whatsapp", methods=["GET", "POST"])
def whatsapp_webhook():
    if request.method == "GET":
        # Meta's one-time verification handshake.
        if (request.args.get("hub.mode") == "subscribe" and config.WA_VERIFY_TOKEN
                and hmac.compare_digest(request.args.get("hub.verify_token", ""), config.WA_VERIFY_TOKEN)):
            return request.args.get("hub.challenge", ""), 200
        return "forbidden", 403

    raw = request.get_data()
    if not whatsapp.verify_signature(raw, request.headers.get("X-Hub-Signature-256")):
        return "invalid signature", 403
    data = request.get_json(silent=True) or {}

    conn = get_db()
    cur = conn.cursor()
    try:
        for entry in data.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                for st in value.get("statuses", []):
                    new = st.get("status")
                    errors = "; ".join(f"{e.get('code')}: {e.get('title')} {e.get('message', '')}".strip()
                                       for e in st.get("errors", [])) or None
                    cur.execute("SELECT status FROM whatsapp_messages WHERE wamid=%s", (st.get("id"),))
                    row = cur.fetchone()
                    if row and STATUS_RANK.get(new, 0) > STATUS_RANK.get(row[0], 0):
                        cur.execute("UPDATE whatsapp_messages SET status=%s, error=COALESCE(%s, error) "
                                    "WHERE wamid=%s", (new, errors, st.get("id")))
                    if new == "failed":
                        log.error("WhatsApp message %s to %s failed: %s", st.get("id"), st.get("recipient_id"), errors)
                for msg in value.get("messages", []):
                    body = (msg.get("text") or {}).get("body", "") if msg.get("type") == "text" else ""
                    sender = "+" + str(msg.get("from", "")).lstrip("+")
                    log.info("Incoming WhatsApp from %s: %s", sender, body[:200])
                    if body.strip().upper() in STOP_WORDS:
                        order_service.record_opt_out(sender)
        conn.commit()
    finally:
        cur.close()
        conn.close()
    return "OK", 200


# =====================================================================
# Admin
# =====================================================================
@app.route("/admin", methods=["GET", "POST"])
def admin_login():
    if session.get("admin"):
        return redirect(url_for("admin_orders"))
    error = None
    if request.method == "POST":
        if not config.ADMIN_PASSWORD:
            error = "Admin login is disabled: set ADMIN_PASSWORD in the environment."
        elif (hmac.compare_digest(request.form.get("username", ""), config.ADMIN_USERNAME)
              and hmac.compare_digest(request.form.get("password", ""), config.ADMIN_PASSWORD)):
            session["admin"] = True
            return redirect(url_for("admin_orders"))
        else:
            error = "Invalid username or password"
    return render_template("admin_login.html", error=error)


@app.route("/admin/orders")
def admin_orders():
    require_admin()
    status = request.args.get("status", "")
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    where, params = "", ()
    if status:
        where, params = "WHERE o.order_status=%s", (status,)
    cursor.execute(f"""
        SELECT o.*, c.name AS account_name, c.phone AS legacy_phone, c.address AS legacy_address,
               GROUP_CONCAT(CONCAT(COALESCE(oi.product_name, p.product_name), ' x', oi.quantity)
                            ORDER BY oi.order_item_id SEPARATOR ', ') AS items,
               (SELECT CONCAT(m.template, ': ', m.status) FROM whatsapp_messages m
                 WHERE m.order_id = o.order_id ORDER BY m.id DESC LIMIT 1) AS last_wa
        FROM orders o
        LEFT JOIN customers c ON o.customer_id = c.customer_id
        LEFT JOIN order_items oi ON oi.order_id = o.order_id
        LEFT JOIN products p ON p.product_id = oi.product_id
        {where}
        GROUP BY o.order_id
        ORDER BY o.order_id DESC
        LIMIT 200
    """, params)
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    for r in rows:
        r["total_fmt"] = pricing.format_money(r.get("total") or 0, r.get("currency") or "INR")
    return render_template("admin_orders.html", orders=rows, status=status,
                           message=request.args.get("msg"))


@app.post("/admin/orders/<int:order_id>/mark_paid")
def admin_mark_paid(order_id):
    require_admin()
    check_csrf()
    method = request.form.get("method", "upi")
    if method not in ("upi", "bank", "cash", "stripe", "paypal"):
        method = "upi"
    ref = (request.form.get("ref") or "").strip()[:255] or None
    changed = order_service.mark_paid(order_id, method, ref)
    return redirect(url_for("admin_orders", msg="Marked paid, WhatsApp receipts sent." if changed
                            else "Order was not pending payment, nothing changed."))


@app.post("/admin/orders/<int:order_id>/mark_shipped")
def admin_mark_shipped(order_id):
    require_admin()
    check_csrf()
    courier = (request.form.get("courier") or "").strip()[:100]
    tracking_url = (request.form.get("tracking_url") or "").strip()[:500]
    if tracking_url and not tracking_url.startswith(("https://", "http://")):
        return redirect(url_for("admin_orders", msg="Tracking link must start with https://"))
    changed = order_service.mark_shipped(order_id, courier, tracking_url or None)
    return redirect(url_for("admin_orders", msg="Marked shipped, customer notified." if changed
                            else "Only paid orders can be marked shipped."))


@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect(url_for("admin_login"))


# =====================================================================
# Accounts (existing)
# =====================================================================
@app.route("/signup", methods=["GET", "POST"])
def signup():
    if session.get("user"):
        return redirect(url_for("dashboard"))
    error = None
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")
        first_name = request.form.get("first_name")
        last_name = request.form.get("last_name") or ""
        email = request.form.get("email")
        if not (username and password and first_name and email):
            error = "All fields required"
        else:
            conn = get_db()
            cursor = conn.cursor()
            try:
                cursor.execute("SELECT customer_id FROM customers WHERE username=%s OR email=%s",
                               (username, email))
                if cursor.fetchone():
                    error = "Username or email already registered"
                else:
                    cursor.execute(
                        "INSERT INTO customers (name, email, username, password) VALUES (%s, %s, %s, %s)",
                        ((first_name + " " + last_name).strip(), email, username,
                         generate_password_hash(password)))
                    conn.commit()
                    session["user"] = email
                    session["user_fullname"] = (first_name + " " + last_name).strip()
                    return redirect(url_for("dashboard"))
            except Exception as e:
                error = f"Error: {str(e)}"
            finally:
                cursor.close()
                conn.close()
    return render_template("signup.html", error=error)


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user"):
        return redirect(url_for("dashboard"))
    error = None
    if request.method == "POST":
        credential = request.form.get("username")
        password = request.form.get("password")
        conn = get_db()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM customers WHERE username=%s OR email=%s", (credential, credential))
        user = cursor.fetchone()
        cursor.close()
        conn.close()
        if user and user.get("password") and check_password_hash(user["password"], password):
            session["user"] = user["email"]
            session["user_fullname"] = user["name"]
            return redirect(url_for("dashboard"))
        error = "Invalid username/email or password"
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.pop("user", None)
    session.pop("user_fullname", None)
    return redirect(url_for("home"))


@app.route('/login/google')
def login_google():
    redirect_uri = url_for('authorize_google', _external=True)
    return oauth.google.authorize_redirect(redirect_uri)


@app.route('/authorize/google')
def authorize_google():
    token = oauth.google.authorize_access_token()
    user_info = None
    try:
        user_info = oauth.google.parse_id_token(token)
    except Exception:
        try:
            user_info = oauth.google.get('userinfo').json()
        except Exception:
            user_info = {}

    email = user_info.get('email')
    given = user_info.get('given_name') or ''
    family = user_info.get('family_name') or ''

    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM customers WHERE email=%s", (email,))
    if not cursor.fetchone():
        cursor.execute("INSERT INTO customers(name, email) VALUES(%s, %s)", ((given + " " + family).strip(), email))
        conn.commit()
    session['user'] = email
    session['user_fullname'] = (given + " " + family).strip()
    cursor.close()
    conn.close()
    return redirect(url_for('dashboard'))


@app.route("/dashboard")
def dashboard():
    if not session.get("user"):
        return redirect(url_for("login"))
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM customers WHERE email=%s", (session["user"],))
    customer = cursor.fetchone()
    if not customer:
        cursor.close()
        conn.close()
        return redirect(url_for("logout"))
    customer_id = customer["customer_id"]

    cursor.execute("""
        SELECT o.order_id, o.order_code, o.order_status, o.pay_token, o.currency,
               oi.product_id, COALESCE(oi.product_name, p.product_name) AS product_name,
               oi.price_per_unit AS price, p.image
        FROM orders o
        JOIN order_items oi ON o.order_id = oi.order_id
        LEFT JOIN products p ON oi.product_id = p.product_id
        WHERE o.customer_id=%s
        ORDER BY o.order_id DESC
    """, (customer_id,))
    orders = cursor.fetchall()

    cursor.execute("""
        SELECT r.*, c.name AS customer_name, p.product_name
        FROM reviews r
        JOIN customers c ON r.customer_id = c.customer_id
        JOIN products p ON r.product_id = p.product_id
        WHERE r.customer_id=%s
        ORDER BY r.review_date DESC
    """, (customer_id,))
    reviews = cursor.fetchall()
    cursor.execute("SELECT COUNT(*) AS total_reviews FROM reviews WHERE customer_id=%s", (customer_id,))
    review_data = cursor.fetchone()
    cursor.close()
    conn.close()

    delivered = [o for o in orders if (o["order_status"] or "").lower() == "delivered"]
    return render_template(
        "dashboard.html", customer=customer, orders=orders, reviews=reviews,
        total_orders=len(orders), delivered_orders=len(delivered),
        upcoming_orders=len(orders) - len(delivered), total_reviews=review_data["total_reviews"])


@app.route("/add_review", methods=["POST"])
def add_review():
    if not session.get("user"):
        return redirect(url_for("login"))
    product_id = request.form.get("product_id")
    rating = request.form.get("rating")
    comment = request.form.get("comment")
    if not product_id:
        return "Product ID missing"
    if not rating:
        return "Rating missing"

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT customer_id FROM customers WHERE email=%s", (session["user"],))
        customer = cursor.fetchone()
        if not customer:
            return "Customer not found"
        cursor.execute(
            "INSERT INTO reviews (customer_id, product_id, rating, comment) VALUES (%s, %s, %s, %s)",
            (customer[0], int(product_id), int(rating), comment))
        conn.commit()
    except Exception as e:
        conn.rollback()
        return f"Error: {str(e)}"
    finally:
        cursor.close()
        conn.close()
    return redirect(request.referrer or url_for("products_page"))


# =====================================================================
# Legal pages (Phase 3)
# =====================================================================
LEGAL_PAGES = {"privacy": "Privacy Policy", "terms": "Terms of Service",
               "refund-policy": "Refund & Cancellation Policy", "shipping-policy": "Shipping Policy"}


@app.route("/<any(privacy, terms, 'refund-policy', 'shipping-policy'):page>")
def legal(page):
    return render_template(f"legal/{page.replace('-', '_')}.html", title=LEGAL_PAGES[page])


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
