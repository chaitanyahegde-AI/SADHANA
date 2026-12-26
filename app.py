import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps
from urllib.parse import urlsplit

import mysql.connector
from authlib.integrations.base_client import OAuthError
from authlib.integrations.flask_client import OAuth
from flask import (Flask, abort, flash, g, jsonify, redirect, render_template, request,
                   session, url_for)
from markupsafe import Markup
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

import catalog
import config
import content
import messages as chat
import notify
import orders as order_service
import payments
import pricing
from db import get_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("sadhana")

HERE = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__)
app.secret_key = config.SECRET_KEY
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 60 * 60 * 24 * 7
app.config["MAX_CONTENT_LENGTH"] = 256 * 1024          # no page sends more than this
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=config.HTTPS)
if config.BEHIND_PROXY:                                # so request.remote_addr is the real visitor
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

oauth = OAuth(app)
oauth.register(
    name='google',
    client_id=os.environ.get('GOOGLE_CLIENT_ID'),
    client_secret=os.environ.get('GOOGLE_CLIENT_SECRET'),
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid email profile'},
)

STATUS_LABELS = {"pending_payment": "Pending payment", "paid": "Paid", "shipped": "Shipped",
                 "delivered": "Delivered", "cancelled": "Cancelled", "placed": "Placed"}
STATUS_TONE = {"pending_payment": "amber", "paid": "blue", "shipped": "blue", "delivered": "green",
               "cancelled": "red"}


# =====================================================================
# Template helpers
# =====================================================================
@app.template_filter("inr")
def inr_filter(amount):
    """{{ 1234|inr }} -> ₹1,234 (Indian grouping)."""
    try:
        return pricing.format_money(Decimal(str(amount or 0)), "INR")
    except InvalidOperation:
        return "₹0"


@app.template_filter("money")
def money_filter(amount, currency="INR"):
    return pricing.format_money(Decimal(str(amount or 0)), currency or "INR")


@app.template_filter("status_label")
def status_label(status):
    return STATUS_LABELS.get(status or "", (status or "").replace("_", " ").capitalize())


@app.template_filter("status_tone")
def status_tone(status):
    return STATUS_TONE.get(status or "", "neutral")


@app.template_filter("dt")
def dt_filter(value, fmt="%d %b %Y"):
    return value.strftime(fmt).lstrip("0") if value else ""


def image_url(path):
    """Return the URL if the file exists under static/, else None (template shows a placeholder)."""
    if not path:
        return None
    if path.startswith(("http://", "https://")):
        return path
    rel = path if path.startswith("/static/") else "/static/images/" + path
    return rel if os.path.exists(os.path.join(HERE, rel.lstrip("/"))) else None


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def cart_items():
    return session.get("cart", [])


def current_customer():
    """The logged-in customer's row (cached per request) or None."""
    if "customer" not in g:
        g.customer = None
        if session.get("user"):
            conn = get_db()
            cur = conn.cursor(dictionary=True)
            cur.execute("SELECT * FROM customers WHERE email=%s", (session["user"],))
            row = cur.fetchone()
            cur.close()
            conn.close()
            if row and _same(session.get("user_key"), _customer_key(row)):
                g.customer = row
            else:                                      # password changed since, or the account is gone
                _sign_out_customer()
    return g.customer


def _same(a, b):
    """Compare two secrets safely, in any language."""
    return hmac.compare_digest(str(a or "").encode("utf-8"), str(b or "").encode("utf-8"))


def _key(*parts):
    return hmac.new(str(app.secret_key).encode(), "|".join(map(str, parts)).encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def _customer_key(cust):
    """Goes in the login cookie. It changes with the password, so a new password signs out every other device."""
    return _key("customer", cust["customer_id"], cust.get("password") or "")


def _admin_key():
    return _key("admin", config.ADMIN_USERNAME, config.ADMIN_PASSWORD)


def _sign_in_customer(email):
    """Start a customer's session from their saved record."""
    cust = _query("SELECT * FROM customers WHERE email=%s", (email,), one=True)
    session["user"], session["user_fullname"] = cust["email"], cust["name"]
    session["user_key"] = _customer_key(cust)
    g.pop("customer", None)


def _sign_out_customer():
    for name in ("user", "user_fullname", "user_key"):
        session.pop(name, None)


def _sign_in_admin():
    session["admin"], session["admin_key"] = True, _admin_key()


def wishlist_ids():
    if "wishlist_ids" not in g:
        g.wishlist_ids = set()
        cust = current_customer()
        if cust:
            conn = get_db()
            cur = conn.cursor()
            cur.execute("SELECT product_id FROM wishlist WHERE customer_id=%s", (cust["customer_id"],))
            g.wishlist_ids = {r[0] for r in cur.fetchall()}
            cur.close()
            conn.close()
    return g.wishlist_ids


@app.template_filter("neat")
def neat_name(name):
    """Product names never break inside "Rock-Bee" or between a number and its unit."""
    return re.sub(r"(\d) (?=(?:ml|l|g|kg)\b)", "\\1\u00a0", name or "", flags=re.I).replace("-", "\u2060-\u2060")


@app.url_defaults
def static_version(endpoint, values):
    """Add ?v=<file time> to CSS/JS links so browsers load the new file after an update, not an old copy."""
    if endpoint == "static" and "filename" in values and "v" not in values:
        try:
            values["v"] = int(os.stat(os.path.join(app.static_folder, values["filename"])).st_mtime)
        except OSError:
            pass


def _admin_unread():
    """Unread customer messages, for the admin side nav (only queried on admin pages)."""
    if not session.get("admin"):
        return 0
    try:
        return chat.unread_for_store()
    except Exception:
        return 0


def _customer_unread():
    """Unread shop messages across the signed-in customer's orders (dot on the account icon)."""
    if not session.get("user"):
        return 0
    try:
        row = _query("""SELECT COUNT(*) n FROM messages m JOIN orders o ON o.order_id = m.order_id
                        JOIN customers c ON c.customer_id = o.customer_id
                        WHERE c.email=%s AND m.sender='store' AND m.read_by_customer=0""",
                     (session["user"],), one=True)
        return row["n"] if row else 0
    except Exception:
        return 0


@app.context_processor
def inject_globals():
    return {
        "store_name": config.STORE_NAME,
        "csrf_token": csrf_token,
        "image_url": image_url,
        "cart_count": sum(int(i.get("qty", 1)) for i in cart_items()),
        "wishlist_ids": wishlist_ids,
        "logged_in": bool(session.get("user")),
        "user_name": session.get("user_fullname") or "",
        "is_admin": bool(session.get("admin")),
        "admin_unread": _admin_unread,
        "admin_to_check": lambda: _payments_to_check() if session.get("admin") else 0,
        "customer_unread": _customer_unread,
        "free_shipping_above": config.FREE_SHIPPING_ABOVE_INR,
        "google_login": bool(os.environ.get("GOOGLE_CLIENT_ID")),
        "content": content,
        "csp_nonce": csp_nonce,
    }


# =====================================================================
# Security helpers
# =====================================================================
def check_csrf():
    sent = request.form.get("csrf") or request.headers.get("X-CSRF-Token") or ""
    if not session.get("csrf") or not _same(sent, session["csrf"]):
        abort(400, "Your session expired. Please reload the page and try again.")


def csp_nonce():
    """Marks our own inline script, so the browser refuses any other."""
    if "csp_nonce" not in g:
        g.csp_nonce = secrets.token_urlsafe(16)
    return g.csp_nonce


PRIVATE_PATHS = ("/pay/", "/track/", "/order-success/", "/checkout", "/account", "/dashboard", "/admin", "/api/")


@app.after_request
def security_headers(res):
    h = res.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")    # order links carry a private code
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    nonce = f" 'nonce-{g.csp_nonce}'" if "csp_nonce" in g else ""
    h.setdefault("Content-Security-Policy", (
        f"default-src 'self'; script-src 'self'{nonce}; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; "
        "object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self' https://*.phonepe.com"))
    if config.HTTPS:
        h.setdefault("Strict-Transport-Security", "max-age=31536000")
    if request.path.startswith(PRIVATE_PATHS):                            # never kept by the browser or Google
        h["Cache-Control"] = "no-store"
        h["X-Robots-Tag"] = "noindex, nofollow"
    return res


@app.before_request
def admin_session_check():
    if session.get("admin") and not _same(session.get("admin_key"), _admin_key()):
        session.pop("admin", None)                                        # the admin password was changed


# Old links that change something with a plain click. Another website must not be able to trigger them.
CLICK_ACTIONS = {"add_to_cart", "buy_now", "remove_from_cart", "logout", "admin_logout"}


@app.before_request
def block_cross_site_clicks():
    if request.endpoint in CLICK_ACTIONS and request.headers.get("Sec-Fetch-Site") == "cross-site":
        return redirect(url_for("home"))


@app.before_request
def csrf_protect():
    # Every HTML form POST must carry the session's CSRF token. JSON endpoints are safe
    # (browsers can't send application/json cross-site without CORS) and webhooks are signed.
    if request.method == "POST" and not request.path.startswith("/webhook/") and not request.is_json:
        check_csrf()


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


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not current_customer():
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapper


def _int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _local_path(target):
    """target if it is a page of this site, else None. Stops links that bounce visitors to other sites."""
    target = target or ""
    if not target.startswith("/") or target.startswith("//") or "\\" in target or any(ord(ch) < 32 for ch in target):
        return None
    return target


def _back(default=None):
    """The page of this site the visitor came from."""
    ref = urlsplit(request.referrer or "")
    if ref.netloc != request.host:
        return default
    return _local_path(ref.path + (f"?{ref.query}" if ref.query else "")) or default


# =====================================================================
# Store pages
# =====================================================================
@app.route("/")
def home():
    wild = catalog.get_product(HEJJENU_SLUG)
    return render_template(
        "home.html",
        categories=catalog.categories(),
        featured=catalog.featured(8),
        testimonials=catalog.testimonials(6),
        hejjenu=bool(wild and wild.get("is_active", 1)),
    )


@app.route("/products")
def products_page():
    q = (request.args.get("q") or "").strip()[:100]
    cats = [c for c in request.args.getlist("category") if c]
    min_price = _int(request.args.get("min"))
    max_price = _int(request.args.get("max"))
    min_rating = _int(request.args.get("rating"))
    in_stock = request.args.get("stock") == "1"
    sort = request.args.get("sort") if request.args.get("sort") in catalog.SORTS else "featured"
    view = "book" if request.args.get("view") == "book" else "grid"
    # Book: every matching product, one page each. Grid: normal pages of 9.
    result = catalog.list_products(q, cats, min_price, max_price, min_rating, in_stock, sort,
                                   1 if view == "book" else _int(request.args.get("page"), 1),
                                   per_page=200 if view == "book" else catalog.PER_PAGE)
    args = request.args.to_dict(flat=False)
    args.pop("page", None)
    args.pop("view", None)
    return render_template(
        "products.html", view=view, result=result, products=result["items"], categories=catalog.categories(),
        q=q, selected=cats, min_price=min_price, max_price=max_price, min_rating=min_rating,
        in_stock=in_stock, sort=sort, sorts=catalog.SORTS, base_args=args,
        active_filters=bool(q or cats or min_price or max_price or min_rating or in_stock),
    )


@app.route("/product/<slug>")
def product_detail(slug):
    product = catalog.get_product(slug)
    if not product or not product.get("is_active", 1):
        abort(404)
    return render_template("product.html", product=product, similar=catalog.similar(product),
                           sizes=catalog.sizes(product))


@app.route("/spin")
def spin_page():
    """Old 3D page: now the product book."""
    return redirect(url_for("products_page", view="book"), 301)


@app.route("/order/<int:product_id>")
def order_page(product_id):
    """Old product URL: keep links working."""
    product = catalog.get_product(str(product_id))
    if not product:
        abort(404)
    return redirect(url_for("product_detail", slug=product["slug"]), code=301)


@app.route("/sw.js")
def service_worker():
    """The app's offline helper. Served from the site root so it covers every page."""
    res = app.send_static_file("js/sw.js")
    res.headers["Cache-Control"] = "no-cache"
    res.headers["Content-Type"] = "application/javascript; charset=utf-8"
    return res


@app.route("/offline")
def offline():
    """Shown by the Android app when the phone has no internet."""
    return render_template("offline.html")


@app.route("/about")
def about():
    return render_template("about.html")


_story_cache = {"mtime": None, "data": {}}


def story_frames():
    """static/story/manifest.json, written by scripts/build_story_frames.py ({} until then)."""
    path = os.path.join(app.static_folder, "story", "manifest.json")
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return {}
    if _story_cache["mtime"] != mtime:
        try:
            with open(path, encoding="utf-8") as f:
                _story_cache["data"] = json.load(f)
        except (OSError, ValueError):
            _story_cache["data"] = {}
        _story_cache["mtime"] = mtime
    return _story_cache["data"]


@app.route("/our-story")
def our_story():
    S = content.STORY
    sizes = []
    try:
        for slug in S["product_slugs"]:
            p = catalog.get_product(slug)
            if p and p.get("is_active", 1) not in (0, False):   # hidden products stay hidden
                sizes.append(p)
        if not sizes:
            sizes = (catalog.list_products(cats=("wild-honey", "hill-honey"), in_stock=True, per_page=1)["items"]
                     or catalog.list_products(q="honey", in_stock=True, per_page=1)["items"])
    except Exception:   # the story still shows if the shop data can't be read
        app.logger.exception("Our Story: could not load products")
    return render_template("our_story.html", S=S, sizes=sizes, frames=story_frames())


HEJJENU_SLUG = "hejjenu-wild-rock-bee-honey-500-ml"


@app.route("/hejjenu")
def hejjenu():
    """Landing page for the 500 ml Hejjenu bottle. Price, stock and facts come from its product record."""
    product = catalog.get_product(HEJJENU_SLUG)
    if not product or not product.get("is_active", 1):
        abort(404)
    return render_template("hejjenu.html", p=product, facts=dict(product["details_list"]),
                           shipping=config.DOMESTIC_SHIPPING_INR)


@app.get("/api/delivery-estimate")
def delivery_estimate():
    return jsonify(catalog.delivery_estimate(request.args.get("pincode")))


@app.post("/newsletter")
def newsletter():
    email = (request.form.get("email") or "").strip().lower()[:255]
    if rate_limited(f"newsletter:{request.remote_addr}", 10, 3600):
        flash("Too many tries. Please come back later.", "error")
    elif not order_service.EMAIL_RE.match(email):
        flash("Please enter a valid email address.", "error")
    else:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("INSERT IGNORE INTO newsletter (email) VALUES (%s)", (email,))
        conn.commit()
        cur.close()
        conn.close()
        flash("Thank you. You're on the list for new harvests and offers.", "success")
    return redirect(_back(url_for("home")) + "#newsletter")


# =====================================================================
# Cart (session based)
# =====================================================================
def _cart_add(product_id, qty):
    qty = max(1, min(int(qty), 50))
    cart = session.setdefault("cart", [])
    for item in cart:
        if item["product_id"] == product_id:
            item["qty"] = min(50, item["qty"] + qty)
            break
    else:
        if len(cart) < pricing.MAX_LINES:
            cart.append({"product_id": product_id, "qty": qty})
    session.modified = True


def _cart_view():
    items = cart_items()
    products = {p["product_id"]: p for p in catalog.products_by_ids([i["product_id"] for i in items])}
    lines, total = [], Decimal(0)
    for idx, item in enumerate(items):
        p = products.get(item["product_id"])
        if not p:
            continue
        line_total = p["price"] * item["qty"]
        total += line_total
        lines.append({"index": idx, "product": p, "qty": item["qty"], "line_total": line_total})
    return lines, total


@app.route("/add_to_cart/<int:product_id>/<int:qty>")
def add_to_cart(product_id, qty):
    _cart_add(product_id, qty)
    return redirect(url_for("cart"))


@app.post("/cart/add")
def cart_add():
    pid = _int(request.form.get("product_id"))
    if pid is None:
        abort(400)
    qty = _int(request.form.get("qty"), 1)
    if request.form.get("buy_now"):
        session["cart"] = []
        _cart_add(pid, qty)
        return redirect(url_for("checkout_page"))
    _cart_add(pid, qty)
    if request.headers.get("X-Requested-With") == "fetch":   # the product book adds without leaving the page
        return jsonify(ok=True, count=sum(int(i.get("qty", 1)) for i in cart_items()))
    flash("Added to your cart.", "success")
    return redirect(_local_path(request.form.get("next")) or _back(url_for("cart")))


@app.post("/cart/update")
def cart_update():
    idx, qty = _int(request.form.get("index"), -1), _int(request.form.get("qty"), 1)
    cart = cart_items()
    if 0 <= idx < len(cart):
        if qty <= 0:
            cart.pop(idx)
        else:
            cart[idx]["qty"] = min(qty, 50)
        session["cart"] = cart
        session.modified = True
    return redirect(url_for("cart"))


@app.route("/buy_now/<int:product_id>/<int:qty>")
@app.route("/checkout/<int:product_id>/<int:qty>")
def buy_now(product_id, qty):
    session["cart"] = []
    _cart_add(product_id, qty)
    return redirect(url_for("checkout_page"))


@app.route("/cart")
def cart():
    lines, total = _cart_view()
    shipping = Decimal(0) if total >= config.FREE_SHIPPING_ABOVE_INR else config.DOMESTIC_SHIPPING_INR
    return render_template("cart.html", lines=lines, total=total, shipping=shipping,
                           to_free=max(Decimal(0), config.FREE_SHIPPING_ABOVE_INR - total),
                           suggestions=catalog.featured(4) if not lines else [], react_data=_cart_json())


@app.route("/remove_from_cart/<int:index>")
def remove_from_cart(index):
    cart = cart_items()
    if 0 <= index < len(cart):
        cart.pop(index)
    session["cart"] = cart
    session.modified = True
    return redirect(url_for("cart"))


# =====================================================================
# Checkout -> save order -> pay -> updates in the order's messages
# =====================================================================
@app.get("/checkout")
def checkout_page():
    if not cart_items():
        return redirect(url_for("cart"))
    lines, _ = _cart_view()
    cust = current_customer()
    address = None
    if cust:
        conn = get_db()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT * FROM addresses WHERE customer_id=%s ORDER BY is_default DESC, address_id DESC LIMIT 1",
                    (cust["customer_id"],))
        address = cur.fetchone()
        cur.close()
        conn.close()
    return render_template(
        "checkout.html",
        lines=lines,
        cart_json=[{"product_id": i["product_id"], "qty": i["qty"]} for i in cart_items()],
        countries=pricing.COUNTRIES if config.INTERNATIONAL_ENABLED else pricing.COUNTRIES[:1],
        delivery_options=pricing.DELIVERY_OPTIONS,
        express_fee=config.EXPRESS_SHIPPING_INR, standard_fee=config.DOMESTIC_SHIPPING_INR,
        prefill={
            "name": (address or {}).get("name") or (cust or {}).get("name") or "",
            "email": (cust or {}).get("email") or "",
            "phone": ((address or {}).get("phone_e164") or (cust or {}).get("phone_e164") or ""),
            "address": (address or {}).get("line1", ""), "city": (address or {}).get("city", ""),
            "state": (address or {}).get("state", ""), "postal_code": (address or {}).get("postal_code", ""),
            "country": (address or {}).get("country", "IN"),
        },
    )


@app.post("/checkout/quote")
def checkout_quote():
    data = _json_dict()
    if rate_limited(f"quote:{request.remote_addr}", 120, 600):
        return jsonify({"ok": False, "error": "Please wait a moment and try again."}), 429
    conn = get_db()
    cur = conn.cursor()
    try:
        q = pricing.quote(cur, data.get("items"), data.get("country"), data.get("currency"),
                          data.get("delivery") or "standard")
        return jsonify({"ok": True, "quote": pricing.quote_to_json(q)})
    except pricing.QuoteError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    finally:
        cur.close()
        conn.close()


@app.post("/checkout")
def checkout_submit():
    """JSON in: {"customer": {name, dial_code, phone, email, address, city, state, postal_code,
                              country, lang}, "items": [{product_id, qty}], "delivery"}
    JSON out: {"ok": true, "order_id": "SAD1042", "pay_url": ..., "success_url": ...}"""
    if not request.is_json:
        return jsonify({"ok": False, "error": "Expected JSON"}), 415
    ip = request.remote_addr or "unknown"
    if rate_limited(f"checkout:{ip}", config.CHECKOUT_RATE_LIMIT, config.CHECKOUT_RATE_WINDOW):
        return jsonify({"ok": False, "error": "Too many orders from your network. Please try again later."}), 429

    payload = _json_dict()                             # outside the try: an oversized request stops here
    try:
        order = order_service.create_order(
            payload, ip=ip,
            user_agent=request.headers.get("User-Agent"),
            session_email=(current_customer() or {}).get("email"))
    except (order_service.OrderError, pricing.QuoteError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    except Exception:
        log.exception("checkout failed")
        return jsonify({"ok": False, "error": "Something went wrong. Please try again."}), 500

    session["cart"] = []
    session.modified = True
    return jsonify({
        "ok": True,
        "order_id": order["order_code"],
        "status": order["order_status"],
        "total": order["total_fmt"],
        "currency": order["currency"],
        "pay_url": url_for("pay_page", token=order["pay_token"], _external=True),
        "success_url": url_for("order_success", token=order["pay_token"]),
    }), 201


def _order_or_404(token):
    order = order_service.load_order(pay_token=token)
    if not order:
        abort(404)
    return order


@app.get("/order-success/<token>")
def order_success(token):
    order = _order_or_404(token)
    return render_template("order_success.html", order=order,
                           fmt=lambda v: pricing.format_money(v, order["currency"]))


# =====================================================================
# Payment page (PhonePe / UPI), tracking, webhooks
# =====================================================================
@app.get("/pay/<token>")
def pay_page(token):
    order = _order_or_404(token)
    if _payment_open(order) and _phonepe_attempt(order):
        _phonepe_reconcile(order)                     # customer came back: maybe it is paid already
        order = _order_or_404(token)
    upi = qr = None
    if order["order_status"] == "pending_payment" and order["currency"] == "INR" and config.UPI_VPA:
        upi = payments.upi_link(order)
        svg = payments.upi_qr_svg(upi)
        qr = Markup(svg) if svg else None
    return render_template(
        "pay.html", order=order, upi_link=upi, upi_qr=qr, upi_vpa=config.UPI_VPA,
        phonepe=payments.phonepe_enabled() and order["currency"] == "INR",
        pending=request.args.get("status") == "pending",
        just_paid=request.args.get("status") == "success",
        cancelled=request.args.get("status") == "cancelled",
        error=request.args.get("error"),
        fmt=lambda v: pricing.format_money(v, order["currency"]),
    )


UPI_ID_RE = re.compile(r"^[a-z0-9.\-_]{2,256}@[a-z][a-z0-9]{1,63}$")


@app.post("/pay/<token>/utr")
def pay_submit_utr(token):
    """Customer tells us their UPI transaction reference so the owner can match it."""
    order = _order_or_404(token)
    if rate_limited(f"utr:{token}", 10, 600):
        abort(429)
    utr = re.sub(r"[^A-Za-z0-9]", "", request.form.get("utr", ""))[:40]
    upi_id = (request.form.get("upi_id") or "").strip().lower()[:100]
    if upi_id and not UPI_ID_RE.match(upi_id):
        return redirect(url_for("pay_page", token=token, error="upi_invalid"))
    if order["order_status"] == "pending_payment" and 6 <= len(utr) <= 40:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("UPDATE orders SET customer_payment_ref=%s, customer_upi_id=COALESCE(%s, customer_upi_id) "
                    "WHERE order_id=%s", (utr, upi_id or None, order["order_id"]))
        conn.commit()
        cur.close()
        conn.close()
        text = f"I have paid by UPI. My reference (UTR) is {utr}."
        if upi_id:
            text += f" I paid from the UPI ID {upi_id}."
        chat.post(order["order_id"], "customer", text)
        return redirect(url_for("pay_page", token=token, error="utr_saved"))
    return redirect(url_for("pay_page", token=token, error="utr_invalid"))


# ------------------------------------------------------------------ PhonePe (automatic UPI)
def _phonepe_attempt(order):
    """The PhonePe merchant order id of this order's latest attempt, if any."""
    sid = order.get("provider_session_id") or ""
    return sid if payments.order_code_from_merchant_id(sid) == order["order_code"] else None


def _payment_open(order):
    """Could PhonePe still have news? Yes while unpaid, and after a cancel until a late payment is recorded."""
    return order["order_status"] == "pending_payment" or (
        order["order_status"] == "cancelled" and not order.get("payment_ref"))


def _phonepe_reconcile(order, merchant_order_id=None):
    """Ask PhonePe for the real state and mark the order paid if it is. Returns the state or None.
    Never trusts the browser or the webhook body for the amount."""
    mid = merchant_order_id or _phonepe_attempt(order)
    if not mid or not payments.phonepe_enabled():
        return None
    try:
        st = payments.phonepe_status(mid)
    except payments.PaymentError:
        log.exception("PhonePe status check failed for %s", order["order_code"])
        return None
    if st["state"] == "COMPLETED":
        if st["amount"] != payments.to_minor_units(order["total"]) or order["currency"] != "INR":
            log.error("PhonePe amount mismatch for %s: got %s paise", order["order_code"], st["amount"])
            return "MISMATCH"
        if _payment_open(order):
            conn = get_db()
            cur = conn.cursor()
            cur.execute("UPDATE orders SET customer_payment_ref=COALESCE(%s, customer_payment_ref), "
                        "customer_upi_id=COALESCE(%s, customer_upi_id) WHERE order_id=%s",
                        (st["utr"], (st["vpa"] or "").lower() or None, order["order_id"]))
            conn.commit()
            cur.close()
            conn.close()
            paid = (order["order_id"], "phonepe", st["txn"] or mid, Decimal(st["amount"]) / 100, "INR")
            if not order_service.mark_paid(*paid):
                order_service.record_late_payment(*paid)       # only if it was cancelled meanwhile
    return st["state"]


@app.post("/pay/<token>/phonepe")
def pay_phonepe(token):
    order = _order_or_404(token)
    if order["order_status"] != "pending_payment" or not payments.phonepe_enabled() or order["currency"] != "INR":
        return redirect(url_for("pay_page", token=token))
    if rate_limited(f"phonepe:{token}", 8, 600):
        return redirect(url_for("pay_page", token=token, error="provider"))
    if _phonepe_reconcile(order) == "COMPLETED":          # paid on an earlier try
        return redirect(url_for("pay_page", token=token, status="success"))
    mid = payments.phonepe_merchant_order_id(order)
    try:
        url = payments.phonepe_checkout_url(order, mid, url_for("phonepe_return", token=token, _external=True))
    except payments.PaymentError:
        log.exception("could not start PhonePe for %s", order["order_code"])
        return redirect(url_for("pay_page", token=token, error="provider"))
    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE orders SET provider_session_id=%s WHERE order_id=%s", (mid, order["order_id"]))
    conn.commit()
    cur.close()
    conn.close()
    return redirect(url, code=303)


@app.get("/pay/<token>/phonepe/return")
def phonepe_return(token):
    order = _order_or_404(token)
    if not _payment_open(order):
        return redirect(url_for("pay_page", token=token, status="success"))
    state = _phonepe_reconcile(order)
    if state == "COMPLETED":
        return redirect(url_for("pay_page", token=token, status="success"))
    if state == "PENDING":
        return redirect(url_for("pay_page", token=token, status="pending"))
    return redirect(url_for("pay_page", token=token, error="phonepe_failed"))


@app.post("/webhook/phonepe")
def phonepe_webhook():
    if not payments.phonepe_webhook_ok(request.headers.get("Authorization")):
        return "unauthorized", 401
    data = request.get_json(silent=True) or {}
    p = data.get("payload") or {}
    mid = p.get("merchantOrderId") or p.get("originalMerchantOrderId") or ""
    code = payments.order_code_from_merchant_id(mid)
    order = order_service.load_order_by_code(code) if code else None
    if not order:
        log.warning("PhonePe webhook for unknown order %r (%s)", mid, data.get("event") or data.get("type"))
        return jsonify(received=True)
    _phonepe_reconcile(order, mid)                    # the status API decides, not the webhook body
    return jsonify(received=True)


TIMELINE = [("pending_payment", "Order placed", "bi-receipt"), ("paid", "Payment received", "bi-credit-card-2-front"),
            ("shipped", "Shipped", "bi-truck"), ("delivered", "Delivered", "bi-house-check")]


def timeline_for(order):
    seen = {e["status"]: e for e in order.get("events", [])}
    steps, reached = [], True
    rank = {s: i for i, (s, _, _) in enumerate(TIMELINE)}
    current = rank.get(order["order_status"], -1)
    for i, (status, label, icon) in enumerate(TIMELINE):
        ev = seen.get(status)
        when = ev["created_at"] if ev else {"pending_payment": order.get("created_at"), "paid": order.get("paid_at"),
                                             "shipped": order.get("shipped_at"),
                                             "delivered": order.get("delivered_at")}.get(status)
        done = i <= current
        steps.append({"status": status, "label": label, "icon": icon, "done": done, "when": when if done else None,
                      "note": ev["note"] if ev else None, "current": i == current})
        reached = reached and done
    return steps


@app.get("/track/<token>")
def track(token):
    order = _order_or_404(token)
    return render_template("track.html", order=order, steps=timeline_for(order),
                           fmt=lambda v: pricing.format_money(v, order["currency"]),
                           react_data=_customer_thread_json(order),
                           reviewable=_reviewable_items(order))


# =====================================================================
# Accounts
# =====================================================================
def _safe_next(target):
    return _local_path(target) or url_for("dashboard")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if current_customer():
        return redirect(url_for("dashboard"))
    error = None
    form = request.form
    if request.method == "POST":
        username = (form.get("username") or "").strip()
        password = form.get("password") or ""
        first_name = (form.get("first_name") or "").strip()
        last_name = (form.get("last_name") or "").strip()
        email = (form.get("email") or "").strip().lower()
        if rate_limited(f"signup:{request.remote_addr}", 20, 3600):
            error = "Too many new accounts from your network. Please try again later."
        elif not (username and password and first_name and email):
            error = "Please fill in all the fields."
        elif len(username) > 50 or "@" in username or re.search(r"\s", username):
            error = "Choose a username of up to 50 letters or numbers, without spaces or @."
        elif len(first_name) > 100 or len(last_name) > 100 or len(email) > 255 or len(password) > 200:
            error = "That is too long. Please shorten it."
        elif not order_service.EMAIL_RE.match(email):
            error = "Please enter a valid email address."
        elif len(password) < 8:
            error = "Use at least 8 characters for your password."
        else:
            conn = get_db()
            cursor = conn.cursor()
            try:
                cursor.execute("SELECT customer_id, password FROM customers WHERE username=%s OR email=%s",
                               (username, email))
                existing = cursor.fetchone()
                full_name = (first_name + " " + last_name).strip()
                if existing and existing[1]:
                    error = "That username or email is already registered. Try signing in."
                elif existing:
                    # Used for a guest order or Google sign-in. A password here would open those orders and
                    # addresses to anyone who knows the email, so its owner has to prove it is theirs.
                    error = "This email was used before, for an order or with Google. "
                    error += ("Choose Continue with Google to open it" if os.environ.get("GOOGLE_CLIENT_ID")
                              else "Please use another email")
                    error += ". Your order page link keeps working."
                else:
                    cursor.execute(
                        "INSERT INTO customers (name, email, username, password) VALUES (%s, %s, %s, %s)",
                        (full_name, email, username, generate_password_hash(password)))
                if not error:
                    conn.commit()
                    _sign_in_customer(email)
                    return redirect(_safe_next(request.args.get("next")))
            except mysql.connector.IntegrityError:         # someone took it a moment ago
                error = "That username or email is already registered. Try signing in."
            finally:
                cursor.close()
                conn.close()
    return render_template("auth/register.html", error=error, form=form)


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_customer():
        return redirect(url_for("dashboard"))
    error = None
    if request.method == "POST":
        credential = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        if rate_limited(f"login:{request.remote_addr}", 10, 300) or \
                rate_limited(f"login-name:{credential.lower()[:100]}", 30, 900):
            error = "Too many attempts. Please wait a few minutes."
        elif admin_credentials_ok(credential, password):
            # The shop owner signed in on the customer page: take them to the admin.
            _sign_in_admin()
            return redirect(url_for("admin_dashboard"))
        else:
            conn = get_db()
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT * FROM customers WHERE username=%s OR email=%s", (credential, credential.lower()))
            user = cursor.fetchone()
            cursor.close()
            conn.close()
            if user and user.get("password") and check_password_hash(user["password"], password):
                _sign_in_customer(user["email"])
                return redirect(_safe_next(request.args.get("next")))
            error = "That email/username and password don't match."
    return render_template("auth/login.html", error=error)


@app.route("/logout")
def logout():
    _sign_out_customer()
    return redirect(url_for("home"))


@app.route('/login/google')
def login_google():
    if not os.environ.get("GOOGLE_CLIENT_ID"):
        abort(404)
    redirect_uri = url_for('authorize_google', _external=True)
    return oauth.google.authorize_redirect(redirect_uri)


@app.route('/authorize/google')
def authorize_google():
    try:
        info = oauth.google.authorize_access_token().get("userinfo") or {}
    except OAuthError:
        flash("Google sign-in did not finish. Please try again.", "error")
        return redirect(url_for("login"))
    email = (info.get("email") or "").strip().lower()
    if not email or info.get("email_verified") not in (True, "true"):
        flash("Google has not confirmed that email address. Please use another account.", "error")
        return redirect(url_for("login"))
    full_name = (info.get("name") or f"{info.get('given_name') or ''} {info.get('family_name') or ''}").strip()[:255]
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT customer_id, email_verified FROM customers WHERE email=%s", (email,))
    row = cursor.fetchone()
    if not row:
        cursor.execute("INSERT INTO customers (name, email, email_verified) VALUES (%s, %s, 1)", (full_name, email))
    elif not row["email_verified"]:
        # First proof of who owns this email. A password set earlier may be a stranger's, so it stops working.
        cursor.execute("UPDATE customers SET email_verified=1, password=NULL WHERE customer_id=%s", (row["customer_id"],))
    conn.commit()
    cursor.close()
    conn.close()
    _sign_in_customer(email)
    return redirect(url_for('dashboard'))


def _customer_orders(customer_id, limit=None):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute(f"""
        SELECT o.*, COUNT(oi.order_item_id) AS item_count,
               GROUP_CONCAT(COALESCE(oi.product_name, p.product_name) ORDER BY oi.order_item_id SEPARATOR ', ') AS items,
               MIN(p.image) AS image
        FROM orders o
        LEFT JOIN order_items oi ON oi.order_id = o.order_id
        LEFT JOIN products p ON p.product_id = oi.product_id
        WHERE o.customer_id=%s GROUP BY o.order_id ORDER BY o.order_id DESC {'LIMIT %s' if limit else ''}""",
                (customer_id, limit) if limit else (customer_id,))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


@app.route("/dashboard")
@login_required
def dashboard():
    cust = current_customer()
    orders = _customer_orders(cust["customer_id"])
    delivered = sum(1 for o in orders if o["order_status"] == "delivered")
    in_transit = sum(1 for o in orders if o["order_status"] in ("paid", "shipped"))
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM reviews WHERE customer_id=%s", (cust["customer_id"],))
    reviews = cur.fetchone()[0]
    cur.close()
    conn.close()
    stats = [(len(orders), "Orders placed"), (in_transit, "On the way"), (delivered, "Delivered"),
             (len(wishlist_ids()), "In wishlist")]
    return render_template("account/dashboard.html", customer=cust, orders=orders[:4], stats=stats,
                           reviews=reviews, active="dashboard")


@app.route("/account/orders")
@login_required
def account_orders():
    return render_template("account/orders.html", orders=_customer_orders(current_customer()["customer_id"]),
                           active="orders")


@app.route("/account/orders/<code>")
@login_required
def account_order_detail(code):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT order_id FROM orders WHERE order_code=%s AND customer_id=%s",
                (code, current_customer()["customer_id"]))
    row = cur.fetchone()
    cur.close()
    conn.close()
    if not row:
        abort(404)
    order = order_service.load_order(row[0])
    return render_template("account/order_detail.html", order=order, steps=timeline_for(order), active="orders",
                           fmt=lambda v: pricing.format_money(v, order["currency"]))


@app.route("/account/addresses", methods=["GET", "POST"])
@login_required
def account_addresses():
    cust = current_customer()
    error = None
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        if request.method == "POST":
            f = request.form
            try:
                phone = order_service.normalize_phone(f.get("dial_code") or "+91", f.get("phone"))
                fields = [(f.get(k) or "").strip() for k in ("name", "line1", "city", "state", "postal_code")]
                if not all(fields[i] for i in (0, 1, 2, 4)):
                    raise order_service.OrderError("Please fill in name, address, city and PIN code.")
                cur.execute("SELECT COUNT(*) AS n FROM addresses WHERE customer_id=%s", (cust["customer_id"],))
                first = cur.fetchone()["n"] == 0
                cur.execute(
                    "INSERT INTO addresses (customer_id, label, name, phone_e164, line1, city, state, postal_code, is_default) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (cust["customer_id"], (f.get("label") or "Home")[:30], fields[0][:100], phone, fields[1][:500],
                     fields[2][:100], fields[3][:100], fields[4][:20], int(first)))
                conn.commit()
                flash("Address saved.", "success")
                return redirect(url_for("account_addresses"))
            except order_service.OrderError as e:
                error = str(e)
        cur.execute("SELECT * FROM addresses WHERE customer_id=%s ORDER BY is_default DESC, address_id DESC",
                    (cust["customer_id"],))
        addresses = cur.fetchall()
    finally:
        cur.close()
        conn.close()
    return render_template("account/addresses.html", addresses=addresses, error=error, form=request.form,
                           active="addresses", countries=pricing.COUNTRIES)


@app.post("/account/addresses/<int:address_id>/<action>")
@login_required
def account_address_action(address_id, action):
    cid = current_customer()["customer_id"]
    conn = get_db()
    cur = conn.cursor()
    if action == "delete":
        cur.execute("DELETE FROM addresses WHERE address_id=%s AND customer_id=%s", (address_id, cid))
    elif action == "default":
        cur.execute("UPDATE addresses SET is_default=(address_id=%s) WHERE customer_id=%s", (address_id, cid))
    conn.commit()
    cur.close()
    conn.close()
    return redirect(url_for("account_addresses"))


@app.route("/account/wishlist")
@login_required
def account_wishlist():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT product_id FROM wishlist WHERE customer_id=%s ORDER BY created_at DESC",
                (current_customer()["customer_id"],))
    ids = [r[0] for r in cur.fetchall()]
    cur.close()
    conn.close()
    return render_template("account/wishlist.html", products=catalog.products_by_ids(ids), active="wishlist")


@app.post("/wishlist/toggle/<int:product_id>")
def wishlist_toggle(product_id):
    cust = current_customer()
    if not cust:
        flash("Sign in to save products to your wishlist.", "info")
        return redirect(url_for("login", next=_back()))
    conn = get_db()
    cur = conn.cursor()
    if product_id in wishlist_ids():
        cur.execute("DELETE FROM wishlist WHERE customer_id=%s AND product_id=%s", (cust["customer_id"], product_id))
        flash("Removed from your wishlist.", "info")
    else:
        cur.execute("INSERT IGNORE INTO wishlist (customer_id, product_id) VALUES (%s, %s)",
                    (cust["customer_id"], product_id))
        flash("Saved to your wishlist.", "success")
    conn.commit()
    cur.close()
    conn.close()
    return redirect(_back(url_for("account_wishlist")))


@app.route("/account/profile", methods=["GET", "POST"])
@login_required
def account_profile():
    cust = current_customer()
    error = None
    if request.method == "POST":
        f = request.form
        name = (f.get("name") or "").strip()[:100]
        phone = (f.get("phone") or "").strip()
        conn = get_db()
        cur = conn.cursor()
        try:
            phone_e164 = order_service.normalize_phone(f.get("dial_code") or "+91", phone) if phone else None
            if len(name) < 2:
                raise order_service.OrderError("Please enter your name.")
            cur.execute("UPDATE customers SET name=%s, phone_e164=%s, phone=%s WHERE customer_id=%s",
                        (name, phone_e164, (phone_e164 or "").lstrip("+") or None, cust["customer_id"]))
            new_pw = f.get("new_password") or ""
            if new_pw:
                if cust.get("password") and not check_password_hash(cust["password"], f.get("current_password") or ""):
                    raise order_service.OrderError("Your current password is not correct.")
                if len(new_pw) < 8:
                    raise order_service.OrderError("Use at least 8 characters for the new password.")
                cur.execute("UPDATE customers SET password=%s WHERE customer_id=%s",
                            (generate_password_hash(new_pw), cust["customer_id"]))
            conn.commit()
            _sign_in_customer(cust["email"])               # stay signed in here after a new password
            flash("Profile updated.", "success")
            return redirect(url_for("account_profile"))
        except order_service.OrderError as e:
            conn.rollback()
            error = str(e)
        finally:
            cur.close()
            conn.close()
    return render_template("account/profile.html", customer=cust, error=error, active="profile")


@app.route("/add_review", methods=["POST"])
def add_review():
    cust = current_customer()
    if not cust:
        return redirect(url_for("login", next=_back()))
    product_id = _int(request.form.get("product_id"))
    rating = _int(request.form.get("rating"))
    comment = (request.form.get("comment") or "").strip()[:2000]
    if not product_id or rating not in range(1, 6):
        flash("Please choose a star rating.", "error")
        return redirect(_back(url_for("products_page")))
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""INSERT INTO reviews (customer_id, product_id, rating, comment)
                      SELECT %s, p.product_id, %s, %s FROM products p WHERE p.product_id=%s AND NOT EXISTS
                      (SELECT 1 FROM reviews r WHERE r.customer_id=%s AND r.product_id=%s)""",
                   (cust["customer_id"], rating, comment, product_id, cust["customer_id"], product_id))
    added = cursor.rowcount == 1
    conn.commit()
    cursor.close()
    conn.close()
    if added:
        flash("Thank you for your review.", "success")
    else:
        flash("You have already reviewed this product. Thank you!", "info")
    return redirect(_back(url_for("products_page")) + "#reviews")


# =====================================================================
# Admin
# =====================================================================
def admin_credentials_ok(username, password):
    """Admin check: ignores spaces around what was typed and the case of the username."""
    if not config.ADMIN_PASSWORD:
        return False
    user_ok = _same((username or "").strip().lower(), config.ADMIN_USERNAME.strip().lower())
    pass_ok = _same((password or "").strip(), config.ADMIN_PASSWORD.strip())
    return user_ok and pass_ok


@app.route("/admin", methods=["GET", "POST"])
def admin_login():
    if session.get("admin"):
        return redirect(url_for("admin_dashboard"))
    error = None
    if request.method == "POST":
        if not config.ADMIN_PASSWORD:
            error = "Admin login is disabled: set ADMIN_PASSWORD in .env."
        elif rate_limited(f"admin:{request.remote_addr}", 10, 300):
            error = "Too many attempts. Please wait a few minutes."
        elif admin_credentials_ok(request.form.get("username"), request.form.get("password")):
            _sign_in_admin()
            return redirect(url_for("admin_dashboard"))
        else:
            error = "Invalid username or password"
    return render_template("admin/login.html", error=error)


def _query(sql, params=(), one=False):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute(sql, params)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return (rows[0] if rows else None) if one else rows


PAID = "('paid','shipped','delivered')"


@app.route("/admin/dashboard")
def admin_dashboard():
    require_admin()
    today = date.today()
    start = today - timedelta(days=29)
    kpi_now = _query(f"""SELECT COALESCE(SUM(total),0) revenue, COUNT(*) orders FROM orders
                        WHERE order_status IN {PAID} AND currency='INR' AND created_at >= %s""", (start,), one=True)
    kpi_prev = _query(f"""SELECT COALESCE(SUM(total),0) revenue, COUNT(*) orders FROM orders
                         WHERE order_status IN {PAID} AND currency='INR' AND created_at >= %s AND created_at < %s""",
                      (start - timedelta(days=30), start), one=True)
    pending = _query("SELECT COUNT(*) n, COALESCE(SUM(total),0) amount FROM orders WHERE order_status='pending_payment'",
                     one=True)
    to_ship = _query("SELECT COUNT(*) n FROM orders WHERE order_status='paid'", one=True)["n"]
    customers = _query("SELECT COUNT(*) n FROM customers", one=True)["n"]

    def change(now, prev):
        now, prev = float(now or 0), float(prev or 0)
        return None if prev == 0 else round((now - prev) / prev * 100)

    revenue = float(kpi_now["revenue"])
    kpis = [
        {"label": "Revenue, last 30 days", "value": revenue, "money": True, "icon": "bi-currency-rupee",
         "change": change(revenue, kpi_prev["revenue"])},
        {"label": "Paid orders, last 30 days", "value": kpi_now["orders"], "icon": "bi-bag-check",
         "change": change(kpi_now["orders"], kpi_prev["orders"])},
        {"label": "Average order value", "value": round(revenue / kpi_now["orders"]) if kpi_now["orders"] else 0,
         "money": True, "icon": "bi-graph-up-arrow", "change": None},
        {"label": "Awaiting payment", "value": pending["n"], "icon": "bi-hourglass-split", "change": None,
         "note": pricing.format_money(pending["amount"], "INR")},
    ]

    daily = {r["d"]: float(r["revenue"]) for r in _query(
        f"""SELECT DATE(created_at) d, SUM(total) revenue FROM orders
            WHERE order_status IN {PAID} AND currency='INR' AND created_at >= %s GROUP BY DATE(created_at)""", (start,))}
    days = [start + timedelta(days=i) for i in range(30)]
    by_status = _query("SELECT order_status s, COUNT(*) n FROM orders GROUP BY order_status ORDER BY n DESC")
    by_category = _query(f"""SELECT COALESCE(c.name, 'Other') name, SUM(oi.quantity * oi.price_per_unit) amount
                            FROM order_items oi JOIN orders o ON o.order_id = oi.order_id
                            LEFT JOIN products p ON p.product_id = oi.product_id
                            LEFT JOIN categories c ON c.category_id = p.category_id
                            WHERE o.order_status IN {PAID} AND o.currency='INR' GROUP BY name ORDER BY amount DESC""")
    by_method = _query(f"""SELECT COALESCE(payment_method,'other') m, COUNT(*) n FROM orders
                          WHERE order_status IN {PAID} GROUP BY m ORDER BY n DESC""")
    method_labels = {"upi": "UPI", "phonepe": "UPI (PhonePe)", "cash": "Cash", "bank": "Bank transfer"}
    charts = {
        "revenue": {"labels": [d.strftime("%d %b") for d in days], "values": [daily.get(d, 0) for d in days]},
        "status": {"labels": [status_label(r["s"]) for r in by_status], "values": [r["n"] for r in by_status]},
        "category": {"labels": [r["name"] for r in by_category], "values": [float(r["amount"]) for r in by_category]},
        "method": {"labels": [method_labels.get(r["m"], r["m"].title()) for r in by_method],
                   "values": [r["n"] for r in by_method]},
    }
    recent = _query("""SELECT order_id, order_code, customer_name, total, currency, order_status, created_at
                       FROM orders ORDER BY order_id DESC LIMIT 8""")
    low_stock = _query("SELECT product_id, product_name, stock, slug FROM products WHERE COALESCE(is_active,1)=1 "
                       "AND stock <= 10 ORDER BY stock LIMIT 6")
    return render_template("admin/dashboard.html", kpis=kpis, charts=charts, recent=recent, low_stock=low_stock,
                           to_ship=to_ship, customers=customers, active="dashboard", demo=_demo_counts())


def _admin_order_rows(status=""):
    where, params = "", ()
    if status in STATUS_LABELS:
        where, params = "WHERE o.order_status=%s", (status,)
    rows = _query(f"""
        SELECT o.*, c.name AS account_name, c.phone AS legacy_phone, c.address AS legacy_address,
               GROUP_CONCAT(CONCAT(COALESCE(oi.product_name, p.product_name), ' x', oi.quantity)
                            ORDER BY oi.order_item_id SEPARATOR ', ') AS items,
               (SELECT COUNT(*) FROM messages m WHERE m.order_id = o.order_id AND m.read_by_store = 0) AS unread_msgs,
               (SELECT COUNT(*) FROM messages m WHERE m.order_id = o.order_id AND m.sender = 'customer') AS customer_msgs
        FROM orders o
        LEFT JOIN customers c ON o.customer_id = c.customer_id
        LEFT JOIN order_items oi ON oi.order_id = o.order_id
        LEFT JOIN products p ON p.product_id = oi.product_id
        {where}
        GROUP BY o.order_id
        ORDER BY o.order_id DESC
        LIMIT 200""", params)
    for r in rows:
        r["total_fmt"] = pricing.format_money(r.get("total") or 0, r.get("currency") or "INR")
    return rows


def _admin_order_counts():
    return {r["order_status"]: r["n"] for r in _query("SELECT order_status, COUNT(*) n FROM orders GROUP BY order_status")}


@app.route("/admin/orders")
def admin_orders():
    require_admin()
    status = request.args.get("status", "")
    rows = _admin_order_rows(status)
    return render_template("admin/orders.html", orders=rows, status=status, counts=_admin_order_counts(),
                           statuses=STATUS_LABELS, active="orders",
                           react_data={"orders": [_order_json(r) for r in (_admin_order_rows() if status else rows)],
                                       "status": status,
                                       "counts": _admin_order_counts(), "statuses": STATUS_LABELS,
                                       "tones": STATUS_TONE})


ORDER_ACTIONS = ("mark_paid", "mark_shipped", "mark_delivered", "cancel")


def _order_action(order_id, action, data):
    """Run one admin action on an order. Returns (changed, message, flash category)."""
    if action == "mark_paid":
        method = data.get("method", "upi")
        if method not in ("upi", "bank"):
            method = "upi"
        ref = (data.get("ref") or "").strip()[:255] or None
        changed = order_service.mark_paid(order_id, method, ref)
        msg = "Marked paid. The customer sees it in their order messages." if changed else "That order was not awaiting payment."
    elif action == "mark_shipped":
        courier = (data.get("courier") or "").strip()[:100]
        tracking_url = (data.get("tracking_url") or "").strip()[:500]
        if tracking_url and not tracking_url.startswith(("https://", "http://")):
            return False, "The tracking link must start with https://", "error"
        changed = order_service.mark_shipped(order_id, courier, tracking_url or None)
        msg = "Marked shipped. Tracking posted in the customer's order messages." if changed else "Only paid orders can be shipped."
    elif action == "mark_delivered":
        changed = order_service.mark_delivered(order_id)
        msg = "Marked delivered." if changed else "Only shipped orders can be marked delivered."
    else:
        changed = order_service.cancel_order(order_id, "Cancelled by the store")
        msg = "Order cancelled and stock restored." if changed else "Only unpaid orders can be cancelled here."
    return changed, msg, "success" if changed else "info"


def _order_form_route(order_id, action):
    require_admin()
    _, msg, cat = _order_action(order_id, action, request.form)
    flash(msg, cat)
    return redirect(request.referrer or url_for("admin_orders"))


@app.post("/admin/orders/<int:order_id>/mark_paid")
def admin_mark_paid(order_id):
    return _order_form_route(order_id, "mark_paid")


@app.post("/admin/orders/<int:order_id>/mark_shipped")
def admin_mark_shipped(order_id):
    return _order_form_route(order_id, "mark_shipped")


@app.post("/admin/orders/<int:order_id>/mark_delivered")
def admin_mark_delivered(order_id):
    return _order_form_route(order_id, "mark_delivered")


@app.post("/admin/orders/<int:order_id>/cancel")
def admin_cancel(order_id):
    return _order_form_route(order_id, "cancel")


def _update_product(pid, data):
    """Save price / stock / live / page colour for one product. Returns an error message or None."""
    stock = _int(data.get("stock"))
    if stock is None or stock < 0 or stock > 100000:
        return "Stock must be a whole number, 0 or more."
    price = data.get("price")
    try:
        price = Decimal(str(price)) if price not in (None, "") else None
    except InvalidOperation:
        return "Price must be a number."
    if price is not None and (not price.is_finite() or price < 0 or price > 1000000):
        return "Price looks wrong."
    color = str(data.get("flavour_color") or "").strip()
    color = color if re.fullmatch(r"#[0-9A-Fa-f]{6}", color) else None
    active = data.get("is_active")
    active = 1 if active in (True, 1, "1", "on", "true") else 0
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""UPDATE products SET stock=%s, price=COALESCE(%s, price), is_active=%s,
                   flavour_color=COALESCE(%s, flavour_color) WHERE product_id=%s""",
                (stock, price, active, color, pid))
    conn.commit()
    cur.close()
    conn.close()
    return None


def _admin_product_rows():
    products = catalog.list_products(per_page=500, sort="newest")["items"]
    hidden = _query(catalog.BASE_SELECT + " WHERE COALESCE(p.is_active,1)=0")
    sold = {r["product_id"]: int(r["n"]) for r in _query(
        f"""SELECT oi.product_id, SUM(oi.quantity) n FROM order_items oi JOIN orders o ON o.order_id=oi.order_id
            WHERE o.order_status IN {PAID} GROUP BY oi.product_id""")}
    return products + [catalog._decorate(h) for h in hidden], sold


@app.route("/admin/products", methods=["GET", "POST"])
def admin_products():
    require_admin()
    if request.method == "POST":
        pid = _int(request.form.get("product_id"))
        if pid:
            err = _update_product(pid, request.form)
            flash(err or "Product updated.", "error" if err else "success")
        return redirect(url_for("admin_products"))
    products, sold = _admin_product_rows()
    return render_template("admin/products.html", products=products, sold=sold, active="products",
                           react_data={"products": [_product_admin_json(p, sold) for p in products]})


def _admin_user_rows():
    users = _query(f"""SELECT c.customer_id, c.name, c.email, c.phone_e164, c.phone, c.created_at,
                             (c.password IS NOT NULL) AS has_account,
                             COUNT(o.order_id) AS orders,
                             COALESCE(SUM(CASE WHEN o.order_status IN {PAID} THEN o.total END), 0) AS spent
                      FROM customers c LEFT JOIN orders o ON o.customer_id = c.customer_id
                      GROUP BY c.customer_id ORDER BY c.customer_id DESC LIMIT 500""")
    return users


@app.route("/admin/users")
def admin_users():
    require_admin()
    users = _admin_user_rows()
    subscribers = _query("SELECT COUNT(*) n FROM newsletter", one=True)["n"]
    return render_template("admin/users.html", users=users, subscribers=subscribers, active="users",
                           react_data={"users": [_user_json(u) for u in users], "subscribers": subscribers})


# =====================================================================
# JSON API for the React cart and admin screens (static/react/)
# Same session, same CSRF token (sent in the X-CSRF-Token header).
# =====================================================================
def _money_str(amount, currency="INR"):
    return pricing.format_money(Decimal(str(amount or 0)), currency or "INR")


def _cart_json():
    lines, total = _cart_view()
    shipping = Decimal(0) if total >= config.FREE_SHIPPING_ABOVE_INR else config.DOMESTIC_SHIPPING_INR
    if not lines:
        shipping = Decimal(0)
    to_free = max(Decimal(0), config.FREE_SHIPPING_ABOVE_INR - total)
    return {
        "lines": [{
            "index": ln["index"],
            "product_id": ln["product"]["product_id"],
            "name": ln["product"]["name"],
            "url": url_for("product_detail", slug=ln["product"]["slug"]),
            "image": image_url(ln["product"].get("image")),
            "price": _money_str(ln["product"]["price"]),
            "in_stock": bool(ln["product"].get("in_stock")),
            "qty": ln["qty"],
            "line_total": _money_str(ln["line_total"]),
        } for ln in lines],
        "count": sum(ln["qty"] for ln in lines),
        "subtotal": _money_str(total),
        "shipping": "Free" if shipping == 0 else _money_str(shipping),
        "free_shipping": shipping == 0 and bool(lines),
        "to_free": _money_str(to_free) if to_free > 0 else None,
        "free_progress": min(100, round(float(total) / float(config.FREE_SHIPPING_ABOVE_INR) * 100))
        if config.FREE_SHIPPING_ABOVE_INR else 100,
        "total": _money_str(total + shipping),
        "checkout_url": url_for("checkout_page"),
        "shop_url": url_for("products_page"),
    }


def _json_dict():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _api_post():
    """Every API write needs JSON plus the session's CSRF token."""
    if not request.is_json:
        abort(415)
    check_csrf()
    return _json_dict()


@app.get("/api/cart")
def api_cart():
    return jsonify(_cart_json())


@app.post("/api/cart/update")
def api_cart_update():
    data = _api_post()
    pid, qty = _int(data.get("product_id")), _int(data.get("qty"), 1)
    cart = cart_items()
    idx = next((n for n, i in enumerate(cart) if i["product_id"] == pid), -1)   # by product: safe while rows move
    if 0 <= idx < len(cart):
        if qty <= 0:
            cart.pop(idx)
        else:
            cart[idx]["qty"] = min(qty, 50)
        session["cart"] = cart
        session.modified = True
    return jsonify(_cart_json())


@app.post("/api/cart/add")
def api_cart_add():
    """Used by 'Undo' after a remove: puts the item back where it was."""
    data = _api_post()
    pid = _int(data.get("product_id"))
    if pid is None or not catalog.products_by_ids([pid]):
        abort(400)
    qty = max(1, min(_int(data.get("qty"), 1), 50))
    cart = cart_items()
    if any(i["product_id"] == pid for i in cart):
        _cart_add(pid, qty)
    else:
        at = _int(data.get("at"), len(cart))
        cart.insert(max(0, min(at, len(cart))), {"product_id": pid, "qty": qty})
        session["cart"] = cart
        session.modified = True
    return jsonify(_cart_json())


# ------------------------------------------------------------------ admin
def _api_admin():
    if not session.get("admin"):
        response = jsonify(error="Please sign in as admin again.")
        response.status_code = 401
        abort(response)


def _iso(value):
    return value.isoformat() if value else None


def _order_json(r):
    return {
        "id": r["order_id"],
        "code": r.get("order_code"),
        "created": _iso(r.get("created_at")),
        "created_label": dt_filter(r.get("created_at"), "%d %b %Y, %H:%M"),
        "express": r.get("delivery_option") == "express",
        "customer": r.get("customer_name") or r.get("account_name") or "",
        "phone": r.get("phone_e164") or r.get("legacy_phone") or "",
        "address": r.get("shipping_address") or r.get("legacy_address") or "",
        "items": r.get("items") or "",
        "unread": int(r.get("unread_msgs") or 0),
        "customer_msgs": int(r.get("customer_msgs") or 0),
        "total": r.get("total_fmt") or _money_str(r.get("total"), r.get("currency")),
        "method": (r.get("payment_method") or "").upper(),
        "status": r.get("order_status"),
        "ref": r.get("customer_payment_ref") or "",
        "upi_id": r.get("customer_upi_id") or "",
        "track_url": r.get("tracking_url") or "",
    }


def _product_admin_json(p, sold):
    return {
        "id": p["product_id"],
        "name": p["name"],
        "url": url_for("product_detail", slug=p["slug"]),
        "category": p.get("category_name") or "",
        "image": image_url(p.get("image")),
        "price": str(p["price"]),
        "stock": int(p["stock"] or 0),
        "is_active": p.get("is_active") is None or bool(p.get("is_active")),
        "flavour_color": p.get("flavour_color") or "#C8811A",
        "sold": int(sold.get(p["product_id"], 0)),
        "rating": round(float(p["avg_rating"]), 1) if p.get("review_count") else None,
    }


def _user_json(u):
    return {
        "id": u["customer_id"],
        "name": u.get("name") or "",
        "email": u.get("email") or "",
        "phone": u.get("phone_e164") or u.get("phone") or "",
        "account": bool(u.get("has_account")),
        "orders": int(u.get("orders") or 0),
        "spent": float(u.get("spent") or 0),
        "spent_label": _money_str(u.get("spent")),
        "joined": _iso(u.get("created_at")),
        "joined_label": dt_filter(u.get("created_at")),
    }


@app.get("/api/admin/orders")
def api_admin_orders():
    _api_admin()
    rows = _admin_order_rows(request.args.get("status", ""))
    return jsonify(orders=[_order_json(r) for r in rows], counts=_admin_order_counts())


@app.post("/api/admin/orders/<int:order_id>/<action>")
def api_admin_order_action(order_id, action):
    _api_admin()
    data = _api_post()
    if action not in ORDER_ACTIONS:
        abort(404)
    changed, msg, cat = _order_action(order_id, action, data)
    row = next((r for r in _admin_order_rows() if r["order_id"] == order_id), None)
    return jsonify(ok=changed, message=msg, tone=cat, order=_order_json(row) if row else None,
                   counts=_admin_order_counts())


@app.post("/api/admin/products/<int:product_id>")
def api_admin_product_save(product_id):
    _api_admin()
    data = _api_post()
    if not _query("SELECT product_id FROM products WHERE product_id=%s", (product_id,), one=True):
        return jsonify(ok=False, message="Product not found."), 404
    err = _update_product(product_id, data)
    if err:
        return jsonify(ok=False, message=err), 400
    products, sold = _admin_product_rows()
    p = next((x for x in products if x["product_id"] == product_id), None)
    return jsonify(ok=True, message="Saved.", product=_product_admin_json(p, sold) if p else None)


@app.get("/api/admin/customers")
def api_admin_customers():
    _api_admin()
    return jsonify(users=[_user_json(u) for u in _admin_user_rows()])


# ------------------------------------------------------------------ order messages (customer + shop)
def _msg_json(m):
    return {"id": m["id"], "sender": m["sender"], "body": m["body"], "auto": bool(m["is_auto"]),
            "seen": bool(m.get("read_by_customer")),
            "at": _iso(m["created_at"]), "at_label": dt_filter(m["created_at"], "%d %b, %H:%M")}


def _customer_thread_json(order):
    return {"order_code": order["order_code"], "store_name": config.STORE_NAME,
            "api": url_for("api_track_messages", token=order["pay_token"]),
            "push_api": url_for("api_track_push", token=order["pay_token"]),
            "push_key": config.VAPID_PUBLIC_KEY if notify.push_enabled() else None,
            "messages": [_msg_json(m) for m in chat.thread(order["order_id"], "customer")]}


@app.route("/api/track/<token>/messages", methods=["GET", "POST"])
def api_track_messages(token):
    order = order_service.load_order(pay_token=token)
    if not order:
        abort(404)
    if request.method == "POST":
        data = _api_post()
        body = str(data.get("body") or "").strip()
        if not body:
            return jsonify(ok=False, message="Please type a message."), 400
        if rate_limited(f"msg:{token}:{request.remote_addr}", 12, 600):
            return jsonify(ok=False, message="Too many messages. Please wait a few minutes."), 429
        chat.post(order["order_id"], "customer", body)
    return jsonify(ok=True, messages=[_msg_json(m) for m in chat.thread(order["order_id"], "customer")])


@app.post("/api/track/<token>/push")
def api_track_push(token):
    """The customer's browser asks to be notified about this order's updates."""
    order = order_service.load_order(pay_token=token)
    if not order:
        abort(404)
    data = _api_post()
    if not notify.push_enabled():
        return jsonify(ok=False, message="Notifications are not set up yet."), 400
    if rate_limited(f"push:{token}:{request.remote_addr}", 10, 600):
        return jsonify(ok=False, message="Please try again in a few minutes."), 429
    if not notify.save_subscription(order["order_id"], data.get("subscription")):
        return jsonify(ok=False, message="This browser could not turn on notifications."), 400
    return jsonify(ok=True, message="Notifications are on for this order.")


def _admin_thread_json(order_id):
    order = order_service.load_order(order_id)
    if not order:
        return None
    return {
        "order": {"id": order["order_id"], "code": order["order_code"], "customer": order["customer_name"],
                  "phone": order["phone_e164"] or "", "status": order["order_status"],
                  "total": order["total_fmt"], "items": order_service.items_text(order["items"]),
                  "address": order["shipping_address"] or "",
                  "track_url": url_for("track", token=order["pay_token"]),
                  "ref": order.get("customer_payment_ref") or "", "upi_id": order.get("customer_upi_id") or "",
                  "currency": order["currency"], "push": notify.has_subscription(order_id),
                  "email": bool(_query("SELECT email FROM customers WHERE customer_id=%s AND email<>''",
                                       (order.get("customer_id"),), one=True))},
        "messages": [_msg_json(m) for m in chat.thread(order_id, "store")],
    }


def _inbox_json():
    return [{"order_id": t["order_id"], "code": t["order_code"], "customer": t["customer_name"] or "",
             "phone": t["phone_e164"] or "", "status": t["order_status"], "unread": int(t["unread"] or 0),
             "customer_msgs": int(t["customer_msgs"] or 0), "last_body": t["last_body"],
             "last_sender": t["last_sender"], "last_at": _iso(t["last_at"]),
             "last_label": dt_filter(t["last_at"], "%d %b, %H:%M")} for t in chat.inbox()]


@app.route("/admin/messages")
def admin_messages():
    require_admin()
    open_id = _int(request.args.get("order"))
    return render_template("admin/messages.html", active="messages",
                           react_data={"threads": _inbox_json(), "open": open_id,
                                       "statuses": STATUS_LABELS, "tones": STATUS_TONE})


@app.get("/api/admin/messages")
def api_admin_inbox():
    _api_admin()
    return jsonify(threads=_inbox_json(), unread=chat.unread_for_store())


@app.route("/api/admin/messages/<int:order_id>", methods=["GET", "POST"])
def api_admin_thread(order_id):
    _api_admin()
    if request.method == "POST":
        data = _api_post()
        body = str(data.get("body") or "").strip()
        if not body:
            return jsonify(ok=False, message="Please type a message."), 400
        if not order_service.load_order(order_id):
            abort(404)
        chat.post(order_id, "store", body)
    thread = _admin_thread_json(order_id)
    if not thread:
        abort(404)
    return jsonify(ok=True, unread=chat.unread_for_store(), **thread)


# ------------------------------------------------------------------ payments: paid / unpaid / not seen
def _sms_link(phone, text):
    from urllib.parse import quote
    return f"sms:{phone}?body={quote(text)}" if phone else None


def _reminder_text(o):
    return (f"Reminder: your order {o['order_code']} for {o['total_fmt']} is waiting for payment. "
            "Tap Pay now on this page to pay by UPI. Already paid? Type your UPI reference (UTR) on the "
            "payment page or reply here, and we will confirm it.")


def _payments_to_check():
    """Unpaid orders where the customer says they paid (for the side-nav badge)."""
    try:
        return _query("""SELECT COUNT(*) n FROM orders WHERE order_status='pending_payment'
                         AND customer_payment_ref IS NOT NULL AND customer_payment_ref <> ''""", one=True)["n"]
    except Exception:
        return 0


@app.route("/admin/payments")
def admin_payments():
    require_admin()
    tab = request.args.get("tab", "unpaid")
    unpaid = _query("""SELECT o.*, c.email,
                              (SELECT COUNT(*) FROM messages m WHERE m.order_id=o.order_id AND m.sender='store'
                                AND m.read_by_customer=0) AS unseen,
                              TIMESTAMPDIFF(HOUR, o.created_at, NOW()) AS age_h
                       FROM orders o LEFT JOIN customers c ON c.customer_id = o.customer_id
                       WHERE o.order_status='pending_payment'
                       ORDER BY (o.customer_payment_ref IS NULL OR o.customer_payment_ref='') , o.order_id DESC
                       LIMIT 300""")
    paid = _query(f"""SELECT o.* FROM orders o WHERE o.order_status IN {PAID}
                      ORDER BY COALESCE(o.paid_at, o.created_at) DESC LIMIT 150""")
    unseen = chat.unseen_by_customers()
    for r in unpaid + paid + unseen:
        r["total_fmt"] = pricing.format_money(r.get("total") or 0, r.get("currency") or "INR")
    for r in unpaid:
        r["link"] = notify.order_link(r)
        r["sms"] = _sms_link(r.get("phone_e164"), _reminder_text(r) + " " + r["link"])
    for r in unseen:
        r["link"] = notify.order_link(r)
        r["sms"] = _sms_link(r.get("phone_e164"), f"{config.STORE_NAME}: there is an update on your order "
                                                  f"{r['order_code']}. See it here: {r['link']}")
    totals = {"unpaid": sum((r["total"] or 0) for r in unpaid if r["currency"] == "INR"),
              "claimed": sum(1 for r in unpaid if r.get("customer_payment_ref"))}
    return render_template("admin/payments.html", tab=tab if tab in ("unpaid", "paid", "unseen") else "unpaid",
                           unpaid=unpaid, paid=paid, unseen=unseen, totals=totals, active="payments",
                           push_on=notify.push_enabled(), email_on=notify.email_enabled())


@app.post("/admin/orders/<int:order_id>/remind")
def admin_remind(order_id):
    require_admin()
    order = order_service.load_order(order_id)
    if not order or order["order_status"] != "pending_payment":
        flash("Only unpaid orders get a payment reminder.", "info")
    else:
        _send_reminder(order)
        flash(f"Reminder posted on {order['order_code']}'s order page" + _reach_note(order_id) + ".", "success")
    return redirect(request.referrer or url_for("admin_payments"))


def _send_reminder(order):
    chat.post(order["order_id"], "store", _reminder_text(order), auto=True)
    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE orders SET reminded_at=NOW() WHERE order_id=%s", (order["order_id"],))
    conn.commit()
    cur.close()
    conn.close()


def _reach_note(order_id):
    ways = []
    if notify.push_enabled() and notify.has_subscription(order_id):
        ways.append("phone notification")
    if notify.email_enabled() and _query("""SELECT c.email FROM orders o JOIN customers c ON c.customer_id=o.customer_id
                                            WHERE o.order_id=%s AND c.email IS NOT NULL AND c.email<>''""",
                                         (order_id,), one=True):
        ways.append("email")
    return " and sent by " + " + ".join(ways) if ways else " (they have no notifications on: use Text or Call)"


@app.post("/admin/payments/remind-all")
def admin_remind_all():
    require_admin()
    rows = _query("""SELECT order_id FROM orders WHERE order_status='pending_payment'
                     AND created_at < NOW() - INTERVAL 1 DAY
                     AND (customer_payment_ref IS NULL OR customer_payment_ref = '')
                     AND (reminded_at IS NULL OR reminded_at < NOW() - INTERVAL 1 DAY)""")
    for r in rows:
        _send_reminder(order_service.load_order(r["order_id"]))
    flash(f"Reminders posted on {len(rows)} unpaid order{'' if len(rows) == 1 else 's'}." if rows
          else "No unpaid orders need a reminder right now (older than a day, not reminded today).",
          "success" if rows else "info")
    return redirect(url_for("admin_payments"))


@app.post("/admin/orders/<int:order_id>/notify")
def admin_notify_again(order_id):
    """Send the latest unseen update again by phone notification / email."""
    require_admin()
    last = _query("""SELECT body FROM messages WHERE order_id=%s AND sender='store' AND read_by_customer=0
                     ORDER BY id DESC LIMIT 1""", (order_id,), one=True)
    if not last:
        flash("The customer has already seen every update.", "info")
    elif not (notify.push_enabled() or notify.email_enabled()):
        flash("Phone notifications and email are not set up, so use Text or Call.", "info")
    else:
        notify.customer(order_id, last["body"])
        flash("Sent again" + _reach_note(order_id) + ".", "success")
    return redirect(request.referrer or url_for("admin_payments", tab="unseen"))


# ------------------------------------------------------------------ reviews
def _reviewable_items(order):
    """Products of a delivered order the customer hasn't reviewed from this order yet."""
    if order["order_status"] != "delivered" or not order.get("customer_id"):
        return []
    done = {r["product_id"] for r in _query("SELECT product_id FROM reviews WHERE order_id=%s", (order["order_id"],))}
    seen, items = set(), []
    for it in order["items"]:
        if it["product_id"] and it["product_id"] not in done and it["product_id"] not in seen:
            seen.add(it["product_id"])
            items.append({"product_id": it["product_id"], "name": it["product_name"]})
    return items


@app.post("/track/<token>/review")
def track_review(token):
    order = _order_or_404(token)
    pid = _int(request.form.get("product_id"))
    rating = _int(request.form.get("rating"))
    comment = re.sub(r"\s+", " ", request.form.get("comment") or "").strip()[:2000]
    allowed = {i["product_id"] for i in _reviewable_items(order)}
    if pid not in allowed:
        flash("This item has already been reviewed, or the order is not delivered yet.", "info")
    elif rating not in range(1, 6):
        flash("Please choose a star rating.", "error")
    else:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("INSERT INTO reviews (customer_id, product_id, rating, comment, order_id) VALUES (%s, %s, %s, %s, %s)",
                    (order["customer_id"], pid, rating, comment, order["order_id"]))
        conn.commit()
        cur.close()
        conn.close()
        flash("Thank you for your review!", "success")
    return redirect(url_for("track", token=token) + "#review")


@app.get("/reviews")
def reviews_page():
    page = max(1, _int(request.args.get("page"), 1) or 1)
    product = (request.args.get("product") or "").strip()[:255] or None
    stars = _int(request.args.get("stars"))
    data = catalog.all_reviews(product, stars, page)
    return render_template("reviews.html", r=data, product=product, stars=stars,
                           my_products=catalog.list_products(per_page=200)["items"] if current_customer() else [])


@app.route("/admin/reviews")
def admin_reviews():
    require_admin()
    show = request.args.get("show", "all")
    where = {"hidden": "WHERE COALESCE(r.is_hidden,0)=1", "low": "WHERE r.rating <= 2"}.get(show, "")
    rows = _query(f"""SELECT r.review_id, r.rating, r.comment, r.review_date, COALESCE(r.is_hidden,0) is_hidden,
                             (r.order_id IS NOT NULL) verified, c.name, c.email, p.product_name, COALESCE(p.slug, p.product_id) AS slug
                      FROM reviews r LEFT JOIN customers c ON c.customer_id = r.customer_id
                      LEFT JOIN products p ON p.product_id = r.product_id
                      {where} ORDER BY r.review_id DESC LIMIT 500""")
    counts = _query("""SELECT COUNT(*) total, COALESCE(SUM(COALESCE(is_hidden,0)=1),0) hidden,
                              COALESCE(SUM(rating<=2),0) low FROM reviews""", one=True)
    return render_template("admin/reviews.html", reviews=rows, show=show, counts=counts, active="reviews")


@app.post("/admin/reviews/<int:review_id>/<action>")
def admin_review_action(review_id, action):
    require_admin()
    conn = get_db()
    cur = conn.cursor()
    if action == "hide":
        cur.execute("UPDATE reviews SET is_hidden=1 WHERE review_id=%s", (review_id,))
        msg = "Review hidden from the shop."
    elif action == "show":
        cur.execute("UPDATE reviews SET is_hidden=0 WHERE review_id=%s", (review_id,))
        msg = "Review is visible again."
    elif action == "delete":
        cur.execute("DELETE FROM reviews WHERE review_id=%s", (review_id,))
        msg = "Review deleted."
    else:
        cur.close()
        conn.close()
        abort(404)
    conn.commit()
    cur.close()
    conn.close()
    flash(msg, "success")
    return redirect(request.referrer or url_for("admin_reviews"))


# ------------------------------------------------------------------ demo data
def _demo_counts():
    import seed_demo
    try:
        return seed_demo.demo_counts()
    except Exception:
        return None


@app.post("/admin/remove-demo")
def admin_remove_demo():
    require_admin()
    import seed_demo
    seed_demo.remove_demo()
    flash("Demo customers, orders and reviews removed. Your products are kept.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    session.pop("admin_key", None)
    return redirect(url_for("admin_login"))


# =====================================================================
# Legal pages + errors
# =====================================================================
LEGAL_PAGES = {"privacy": "Privacy Policy", "terms": "Terms of Service",
               "refund-policy": "Refund & Cancellation Policy", "shipping-policy": "Shipping Policy"}


@app.route("/<any(privacy, terms, 'refund-policy', 'shipping-policy'):page>")
def legal(page):
    return render_template(f"legal/{page.replace('-', '_')}.html", title=LEGAL_PAGES[page])


@app.errorhandler(404)
def not_found(_e):
    return render_template("404.html"), 404


@app.errorhandler(500)
def server_error(e):
    """Friendly error page. The full traceback is printed in the server window / host logs."""
    original = getattr(e, "original_exception", None) or e
    hint = None
    errno = getattr(original, "errno", None)
    if errno in (1146, 1054):  # table / column missing
        hint = "The database is out of date. Close the store and start it again with START_SADHANA.bat (or run: python migrate.py)."
    elif errno in (1045, 2003, 2005, 1049):  # bad password / can't connect / unknown database
        hint = "The store cannot reach MySQL. Check that MySQL is running and that DB_HOST, DB_USER, DB_PASSWORD and DB_NAME in .env are right."
    log.error("500 on %s: %r", request.path, original)
    if config.HTTPS and not session.get("admin"):
        hint = None                                    # online, only the owner sees technical help
    try:
        return render_template("500.html", hint=hint), 500
    except Exception:  # the page itself needs the database for the header (cart, categories)
        return (f"<h1>Something went wrong</h1><p>{hint or 'See the server window for the error details.'}</p>", 500)


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=config.PORT)
