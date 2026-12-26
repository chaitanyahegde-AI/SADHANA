"""End-to-end tests against a real MySQL/MariaDB database and a local fake of the
PhonePe API. Nothing is sent to the internet.

    TEST_DB_PASSWORD=... pytest -q tests/

WARNING: uses (and wipes) the database named in TEST_DB_NAME (default sadhana_test).
"""
import hashlib
import hmac
import json
import os
import re
import sys
import threading
import time
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import mysql.connector
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ["DB_NAME"] = os.environ.get("TEST_DB_NAME", "sadhana_test")
os.environ["DB_PASSWORD"] = os.environ.get("TEST_DB_PASSWORD", os.environ.get("DB_PASSWORD", ""))
os.environ.setdefault("DB_USER", "root")

import config  # noqa: E402

if config.DB_NAME in ("honey_business", "sadhana_store", ""):
    raise SystemExit("Refusing to run tests on the real shop database")
import migrate  # noqa: E402


# ---------------------------------------------------------------- fake PhonePe API
class FakeAPI(BaseHTTPRequestHandler):
    requests = []          # every JSON body received
    phonepe = {"state": "COMPLETED", "amount": None, "token_calls": 0, "pays": []}

    def log_message(self, *a):
        pass

    def _json(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if self.path == "/v1/oauth/token":                         # PhonePe auth (form-encoded)
            from urllib.parse import parse_qs
            form = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
            if form.get("grant_type") != "client_credentials" or form.get("client_secret") != "pp-secret":
                return self._json(401, {"message": "bad credentials"})
            FakeAPI.phonepe["token_calls"] += 1
            now = int(time.time())
            return self._json(200, {"access_token": "pp-access", "token_type": "O-Bearer",
                                    "issued_at": now, "expires_at": now + 3600})
        if self.path == "/checkout/v2/pay":                        # PhonePe create payment
            if self.headers.get("Authorization") != "O-Bearer pp-access":
                return self._json(401, {"message": "no token"})
            body = json.loads(raw)
            FakeAPI.phonepe["pays"].append(body)
            return self._json(200, {"orderId": "OMO1", "state": "PENDING", "expireAt": 0,
                                    "redirectUrl": "https://mercury.phonepe.test/checkout?o=" + body["merchantOrderId"]})
        return self._json(404, {"error": "unknown path"})

    def do_GET(self):
        if self.path.startswith("/checkout/v2/order/") and "/status" in self.path:   # PhonePe order status
            if self.headers.get("Authorization") != "O-Bearer pp-access":
                return self._json(401, {"message": "no token"})
            mid = self.path.split("/checkout/v2/order/")[1].split("/status")[0]
            pp = FakeAPI.phonepe
            return self._json(200, {"orderId": "OMO1", "merchantOrderId": mid, "state": pp["state"],
                                    "amount": pp["amount"], "expireAt": 0, "paymentDetails": [
                                        {"transactionId": "OM-TXN-9", "paymentMode": "UPI_INTENT", "state": pp["state"],
                                         "amount": pp["amount"], "timestamp": 0,
                                         "rail": {"type": "UPI", "utr": "623456789012", "vpa": "Meena@YBL"}}]})
        return self._json(404, {"error": "unknown path"})


@pytest.fixture(scope="session")
def fake_api():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeAPI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(scope="session")
def database():
    conn = mysql.connector.connect(**config.db_connect_args(with_database=False))
    cur = conn.cursor()
    cur.execute(f"DROP DATABASE IF EXISTS `{config.DB_NAME}`")
    cur.close()
    conn.close()
    migrate.main()  # fresh install path: schema.sql + seeds
    conn = mysql.connector.connect(**config.db_connect_args())
    cur = conn.cursor()
    cur.execute("INSERT INTO products (product_id, product_name, price, weight_grams) VALUES "
                "(1, 'Wild Forest Honey 500g', 499.00, 650), (2, 'Ondu Hejje Honey 250g', 299.00, 350)")
    conn.commit()
    cur.close()
    conn.close()


@pytest.fixture()
def app_client(fake_api, database, monkeypatch):
    monkeypatch.setattr(config, "UPI_VPA", "sadhana@okhdfcbank")
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "admin-pw")
    monkeypatch.setattr(config, "CHECKOUT_RATE_LIMIT", 1000)
    FakeAPI.requests.clear()
    db_exec("UPDATE products SET stock = 500 WHERE stock < 50")     # earlier tests use stock up
    import app as app_module
    app_module._rate_hits.clear()                                      # each test starts with fresh rate limits
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as client:
        yield client


def db_exec(sql, params=()):
    conn = mysql.connector.connect(**config.db_connect_args())
    cur = conn.cursor()
    cur.execute(sql, params)
    conn.commit()
    cur.close()
    conn.close()


def db_one(sql, params=()):
    conn = mysql.connector.connect(**config.db_connect_args())
    cur = conn.cursor(dictionary=True)
    cur.execute(sql, params)
    row = cur.fetchone()
    cur.fetchall()
    cur.close()
    conn.close()
    return row


def order_payload(**overrides):
    customer = {"name": "Asha Rao", "dial_code": "+91", "phone": "98450 12345", "email": "",
                "address": "12 MG Road, Indiranagar", "city": "Bengaluru", "state": "Karnataka",
                "postal_code": "560038", "country": "IN", "lang": "en"}
    customer.update(overrides.pop("customer", {}))
    body = {"customer": customer, "items": [{"product_id": 1, "qty": 2}, {"product_id": 2, "qty": 1}],
            # A malicious client total that must be ignored:
            "total": 1, "price": 1}
    body.update(overrides)
    return body


H = {"X-CSRF-Token": "csrf-ok"}


def msgs(order_id):
    """The order's message thread, oldest first."""
    conn = mysql.connector.connect(**config.db_connect_args())
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM messages WHERE order_id=%s ORDER BY id", (order_id,))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def auto_with(order_id, text):
    return [m for m in msgs(order_id) if m["is_auto"] and text in m["body"]]


def place(client, **overrides):
    res = client.post("/checkout", json=order_payload(**overrides))
    return res, res.get_json()


# =============================================================== PHASE 1
def test_phase1_checkout_saves_order_with_server_total_and_posts_first_message(app_client):
    res, data = place(app_client)
    assert res.status_code == 201, data
    assert re.fullmatch(r"SAD\d{4,}", data["order_id"])

    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    # 2*499 + 299 = 1297; +150 shipping; +5% GST 64.85 => 1511.85 (client's "total": 1 ignored)
    assert order["subtotal"] == Decimal("1297.00")
    assert order["total"] == Decimal("1511.85")
    assert order["order_status"] == "pending_payment"
    assert order["phone_e164"] == "+919845012345"
    assert order["currency"] == "INR"
    assert db_one("SELECT COUNT(*) n FROM order_items WHERE order_id=%s", (order["order_id"],))["n"] == 2

    assert "whatsapp_sent" not in data
    [first] = msgs(order["order_id"])
    assert first["sender"] == "store" and first["is_auto"] and first["read_by_store"] and not first["read_by_customer"]
    assert data["order_id"] in first["body"] and "₹1,511.85" in first["body"]
    assert "Wild Forest Honey 500g x2, Ondu Hejje Honey 250g x1" in first["body"] and "Pay now" in first["body"]


@pytest.mark.parametrize("override, message", [
    ({"customer": {"phone": "12"}}, "phone"),
    ({"customer": {"name": ""}}, "name"),
    ({"customer": {"address": ""}}, "address"),
    ({"items": []}, "empty"),
    ({"items": [{"product_id": 999, "qty": 1}]}, "no longer available"),
    ({"items": [{"product_id": 1, "qty": 0}]}, "Quantity"),
    ({"items": [{"product_id": 1, "qty": 500}]}, "Quantity"),
])
def test_phase1_validation(app_client, override, message):
    res, data = place(app_client, **override)
    assert res.status_code == 400 and message.lower() in data["error"].lower()


def test_phase1_rejects_non_json_and_rate_limits(app_client, monkeypatch):
    with app_client.session_transaction() as s:
        s["csrf"] = "csrf-ok"
    assert app_client.post("/checkout", data={"a": "b", "csrf": "csrf-ok"}).status_code == 415
    import app as app_module
    app_module._rate_hits.clear()
    monkeypatch.setattr(config, "CHECKOUT_RATE_LIMIT", 2)
    codes = [place(app_client)[0].status_code for _ in range(3)]
    assert codes == [201, 201, 429]
    app_module._rate_hits.clear()


def test_phase1_checkout_page_renders(app_client):
    with app_client.session_transaction() as s:
        s["cart"] = [{"product_id": 1, "qty": 2}]
    html = app_client.get("/checkout").get_data(as_text=True)
    assert "whatsapp" not in html.lower() and "Phone number" in html
    assert "razorpay" not in html.lower()


# =============================================================== PHASE 2
def test_phase2_order_page_messages_both_ways(app_client):
    _, data = place(app_client)
    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    token, oid = order["pay_token"], order["order_id"]
    html = app_client.get(f"/track/{token}").get_data(as_text=True)
    assert 'data-react="chat"' in html and data["order_id"] in html and "Messages" in html
    assert msgs(oid)[0]["read_by_customer"] == 1          # opening the page marks updates read

    with app_client.session_transaction() as s:
        s["csrf"] = "csrf-ok"
    api = f"/api/track/{token}/messages"
    assert app_client.post(api, json={"body": "Hi"}).status_code == 400                  # no CSRF token
    assert app_client.post(api, json={"body": "  "}, headers=H).status_code == 400
    assert app_client.get("/api/track/not-a-token/messages").status_code == 404
    res = app_client.post(api, json={"body": "Can you deliver on Saturday?"}, headers=H).get_json()
    assert res["ok"] and res["messages"][-1]["sender"] == "customer"
    assert msgs(oid)[-1]["read_by_store"] == 0

    admin_login(app_client)
    inbox = app_client.get("/api/admin/messages").get_json()
    t = next(t for t in inbox["threads"] if t["order_id"] == oid)
    assert t["unread"] == 1 and t["last_body"] == "Can you deliver on Saturday?" and inbox["unread"] >= 1
    assert "nav-count" in app_client.get("/admin/orders").get_data(as_text=True)          # badge in the side nav
    thread = app_client.get(f"/api/admin/messages/{oid}").get_json()
    assert thread["order"]["code"] == data["order_id"] and len(thread["messages"]) == 2
    assert msgs(oid)[-1]["read_by_store"] == 1
    assert app_client.post(f"/api/admin/messages/{oid}", json={"body": "Yes, Saturday works."}).status_code == 400
    res = app_client.post(f"/api/admin/messages/{oid}", json={"body": "Yes, Saturday works."}, headers=H).get_json()
    assert res["messages"][-1]["body"] == "Yes, Saturday works."
    assert app_client.get(api).get_json()["messages"][-1]["sender"] == "store"
    assert "Yes, Saturday works." in app_client.get("/admin/messages").get_data(as_text=True)

    with app_client.session_transaction() as s:
        s.pop("admin")
    assert app_client.get("/api/admin/messages").status_code == 401
    assert app_client.post(f"/api/admin/messages/{oid}", json={"body": "x"}, headers=H).status_code == 401


def test_phase2_upi_pay_page(app_client):
    _, data = place(app_client)
    token = data["pay_url"].rsplit("/", 1)[1]
    html = app_client.get(f"/pay/{token}").get_data(as_text=True)
    assert "upi://pay?pa=sadhana%40okhdfcbank" in html.replace("&amp;", "&")
    assert "am=1511.85" in html and "cu=INR" in html and "<svg" in html
    assert app_client.get("/pay/not-a-real-token").status_code == 404
    with app_client.session_transaction() as sess:
        sess["csrf"] = "csrf-ok"
    assert app_client.post(f"/pay/{token}/utr", data={"utr": "412345678901"}).status_code == 400  # no CSRF token
    app_client.post(f"/pay/{token}/utr", data={"utr": "412345678901", "csrf": "csrf-ok"})
    assert db_one("SELECT customer_payment_ref r FROM orders WHERE pay_token=%s", (token,))["r"] == "412345678901"
    oid = db_one("SELECT order_id FROM orders WHERE pay_token=%s", (token,))["order_id"]
    assert "412345678901" in msgs(oid)[-1]["body"] and msgs(oid)[-1]["sender"] == "customer"


def admin_login(client):
    with client.session_transaction() as s:
        s["csrf"] = "csrf-ok"
    client.post("/admin", data={"username": "admin", "password": "admin-pw", "csrf": "csrf-ok"})


def test_phase2_admin_mark_paid_is_idempotent(app_client):
    _, data = place(app_client)
    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    url = f"/admin/orders/{order['order_id']}/mark_paid"

    assert app_client.post(url, data={"method": "upi"}).status_code == 400  # no token at all
    with app_client.session_transaction() as s:
        s["csrf"] = "csrf-ok"
    assert app_client.post(url, data={"method": "upi", "csrf": "csrf-ok"}).status_code == 302  # not logged in -> login
    assert db_one("SELECT order_status s FROM orders WHERE order_id=%s", (order["order_id"],))["s"] == "pending_payment"

    admin_login(app_client)
    assert app_client.post(url, data={"method": "upi", "csrf": "wrong"}).status_code == 400
    app_client.post(url, data={"method": "upi", "ref": "UTR123", "csrf": "csrf-ok"})
    app_client.post(url, data={"method": "upi", "ref": "UTR123", "csrf": "csrf-ok"})  # double click

    paid = db_one("SELECT * FROM orders WHERE order_id=%s", (order["order_id"],))
    assert paid["order_status"] == "paid" and paid["payment_ref"] == "UTR123" and paid["paid_at"]
    assert db_one("SELECT COUNT(*) n FROM payments WHERE order_id=%s", (order["order_id"],))["n"] == 1
    [receipt] = auto_with(order["order_id"], "received")   # double click -> still one receipt
    assert "₹1,511.85" in receipt["body"] and "UPI" in receipt["body"]

    page = app_client.get("/admin/orders").get_data(as_text=True)
    assert data["order_id"] in page and "Mark shipped" in page


def test_phase2_mark_shipped_sends_tracking(app_client):
    _, data = place(app_client)
    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    admin_login(app_client)
    oid = order["order_id"]
    app_client.post(f"/admin/orders/{oid}/mark_shipped",
                    data={"courier": "DHL", "tracking_url": "https://dhl.test/123", "csrf": "csrf-ok"})
    assert not auto_with(oid, "shipped")  # must be paid first
    app_client.post(f"/admin/orders/{oid}/mark_paid", data={"method": "upi", "csrf": "csrf-ok"})
    app_client.post(f"/admin/orders/{oid}/mark_shipped",
                    data={"courier": "DHL", "tracking_url": "https://dhl.test/123", "csrf": "csrf-ok"})
    [msg] = auto_with(oid, "has shipped")
    assert "DHL" in msg["body"] and "https://dhl.test/123" in msg["body"]
    app_client.post(f"/admin/orders/{oid}/mark_delivered", data={"csrf": "csrf-ok"})
    assert auto_with(oid, "is delivered")
    res = app_client.get(f"/track/{order['pay_token']}")
    html = res.get_data(as_text=True)
    assert res.status_code == 200 and 'href="https://dhl.test/123"' in html and "Shipped" in html


def test_whatsapp_is_gone(app_client):
    assert app_client.get("/webhook/whatsapp?hub.mode=subscribe").status_code == 404
    for url in ["/", "/checkout", "/privacy", "/refund-policy"]:
        assert "whatsapp" not in app_client.get(url).get_data(as_text=True).lower(), url


# =============================================================== PHASE 3
def test_phase3_quotes_by_country(app_client, monkeypatch):
    monkeypatch.setattr(config, "INTERNATIONAL_ENABLED", True)
    def quote(country, currency=None):
        return app_client.post("/checkout/quote", json={
            "items": [{"product_id": 1, "qty": 1}], "country": country, "currency": currency}).get_json()

    india = quote("IN", "USD")["quote"]          # India always INR, whatever the shopper picked
    assert india["currency"] == "INR" and india["total"] == "₹673.95"   # 499 + 150 + 24.95
    uk = quote("GB")["quote"]
    assert uk["currency"] == "GBP" and uk["tax"] == "£0.00"
    # 650 g -> base 1900 + one extra 500 g block 600 = 2500 INR shipping, at 0.0085
    assert uk["shipping"] == "£21.25"
    assert quote("JP")["quote"]["currency"] == "USD"   # not in dropdown, but '*' zone + USD fallback
    assert quote("FR")["quote"]["currency"] == "EUR"


def test_phase3_international_off_by_default(app_client, monkeypatch):
    src = open(os.path.join(os.path.dirname(config.__file__), "config.py"), encoding="utf-8").read()
    assert '_bool("INTERNATIONAL_ENABLED", False)' in src               # India only for now
    example = open(os.path.join(os.path.dirname(config.__file__), ".env.example"), encoding="utf-8").read()
    assert "INTERNATIONAL_ENABLED=0" in example and "STRIPE" not in example
    monkeypatch.setattr(config, "INTERNATIONAL_ENABLED", False)
    res, data = place(app_client, customer={"country": "US", "dial_code": "+1", "phone": "(415) 555-2671"})
    assert res.status_code == 400 and "only within India" in data["error"]
    with app_client.session_transaction() as sess:
        sess["cart"] = [{"product_id": 1, "qty": 1}]
    html = app_client.get("/checkout").get_data(as_text=True)
    assert 'value="US"' not in html and 'value="IN"' in html


def test_stripe_and_paypal_are_gone(app_client):
    assert app_client.post("/webhook/stripe", data=b"{}").status_code == 404
    import payments
    assert not hasattr(payments, "stripe_checkout_url") and not hasattr(config, "STRIPE_SECRET_KEY")
    assert not hasattr(payments, "paypal_checkout_url") and not hasattr(config, "PAYPAL_CLIENT_ID")
    _, data = place(app_client)
    token = data["pay_url"].rsplit("/", 1)[1]
    html = app_client.get(f"/pay/{token}").get_data(as_text=True)
    assert "Pay by card" not in html and "PayPal" not in html
    with app_client.session_transaction() as sess:
        sess["csrf"] = "csrf-ok"
    assert app_client.post(f"/pay/{token}/start", data={"csrf": "csrf-ok"}).status_code == 404
    assert app_client.get(f"/pay/{token}/paypal/return?token=X").status_code == 404


def test_old_env_is_tidied_once(tmp_path, monkeypatch):
    import setup_sadhana
    env = tmp_path / ".env"
    env.write_text("DB_NAME=x\n# --- International payments: stripe | paypal\nINTL_PROVIDER=stripe\n"
                   "STRIPE_SECRET_KEY=sk_live_abc\nSTRIPE_WEBHOOK_SECRET=whsec\nPAYPAL_CLIENT_ID=\nPAYPAL_SECRET=\n"
                   "INTERNATIONAL_ENABLED=1\n", encoding="utf-8")
    monkeypatch.setattr(setup_sadhana, "ENV_PATH", str(env))
    setup_sadhana.drop_stripe_settings()
    text = env.read_text(encoding="utf-8")
    assert "STRIPE" not in text and "INTL_PROVIDER" not in text and "INTERNATIONAL_ENABLED=0" in text
    assert "DB_NAME=x" in text and "PAYPAL" not in text
    env.write_text(text.replace("INTERNATIONAL_ENABLED=0", "INTERNATIONAL_ENABLED=1"), encoding="utf-8")
    setup_sadhana.drop_stripe_settings()                               # owner turned it back on: left alone
    assert "INTERNATIONAL_ENABLED=1" in env.read_text(encoding="utf-8")


def test_phase3_prices_and_legal_pages(app_client):
    html = app_client.get("/products").get_data(as_text=True)
    assert "₹499" in html
    for page in ("/privacy", "/terms", "/refund-policy", "/shipping-policy"):
        assert app_client.get(page).status_code == 200
    assert app_client.get("/admin/orders").status_code == 302


def test_all_pages_render(app_client):
    """Smoke test: every public, account and admin page renders without errors."""
    _, data = place(app_client)
    token = data["pay_url"].rsplit("/", 1)[1]
    slug = db_one("SELECT COALESCE(slug, product_id) s FROM products LIMIT 1")["s"]
    for url in ["/", "/products", "/products?sort=price_desc&stock=1&rating=4", "/products?q=honey",
                f"/product/{slug}", "/about", "/our-story", "/offline", "/sw.js", "/static/manifest.webmanifest", "/reviews", "/reviews?stars=5", "/products?view=grid", "/products?category=wild-honey", "/cart", "/login", "/signup", "/admin",
                data["success_url"], f"/pay/{token}", f"/track/{token}"]:
        assert app_client.get(url).status_code == 200, url
    assert app_client.get("/does-not-exist").status_code == 404
    with app_client.session_transaction() as sess:
        sess["csrf"] = "csrf-ok"
    res = app_client.post("/signup", data={"username": "smoke", "password": "longpassword1", "first_name": "Ravi",
                                           "last_name": "Kumar", "email": "ravi.smoke@example.com", "csrf": "csrf-ok"})
    assert res.status_code == 302
    for url in ["/dashboard", "/account/orders", "/account/addresses", "/account/wishlist", "/account/profile"]:
        assert app_client.get(url).status_code == 200, url
    admin_login(app_client)
    for url in ["/admin/dashboard", "/admin/orders", "/admin/orders?status=paid", "/admin/products", "/admin/users",
                "/admin/messages", "/admin/reviews", "/admin/reviews?show=hidden",
                "/admin/payments", "/admin/payments?tab=paid", "/admin/payments?tab=unseen"]:
        assert app_client.get(url).status_code == 200, url


def test_admin_can_sign_in_anywhere(app_client):
    """Owner typing the admin login on the customer Sign in page, with a capital and spaces, still gets in."""
    import config
    with app_client.session_transaction() as sess:
        sess["csrf"] = "csrf-ok"
    res = app_client.post("/login", data={"username": " Admin ", "password": config.ADMIN_PASSWORD + " ", "csrf": "csrf-ok"})
    assert res.status_code == 302 and "/admin" in res.headers["Location"]
    with app_client.session_transaction() as sess:
        sess.clear()
        sess["csrf"] = "csrf-ok"
    res = app_client.post("/admin", data={"username": "ADMIN", "password": config.ADMIN_PASSWORD, "csrf": "csrf-ok"})
    assert res.status_code == 302
    with app_client.session_transaction() as sess:
        sess.clear()
        sess["csrf"] = "csrf-ok"
    res = app_client.post("/admin", data={"username": "admin", "password": "wrong", "csrf": "csrf-ok"})
    assert b"Invalid username or password" in res.data


# =============================================================== React cart + admin API


def test_react_cart_api(app_client):
    with app_client.session_transaction() as s:
        s["csrf"] = "csrf-ok"
        s["cart"] = [{"product_id": 1, "qty": 1}, {"product_id": 2, "qty": 3}]
    cart = app_client.get("/api/cart").get_json()
    assert [ln["product_id"] for ln in cart["lines"]] == [1, 2] and cart["count"] == 4
    assert cart["subtotal"].startswith("₹") and cart["total"].startswith("₹")

    # writes need JSON + the CSRF token
    assert app_client.post("/api/cart/update", json={"product_id": 2, "qty": 5}).status_code == 400
    assert app_client.post("/api/cart/update", data={"product_id": 2, "qty": 5}, headers=H).status_code == 415

    cart = app_client.post("/api/cart/update", json={"product_id": 2, "qty": 99}, headers=H).get_json()
    assert cart["lines"][1]["qty"] == 50                       # capped
    cart = app_client.post("/api/cart/update", json={"product_id": 1, "qty": 0}, headers=H).get_json()
    assert [ln["product_id"] for ln in cart["lines"]] == [2]   # removed
    cart = app_client.post("/api/cart/add", json={"product_id": 1, "qty": 1, "at": 0}, headers=H).get_json()
    assert [ln["product_id"] for ln in cart["lines"]] == [1, 2]  # undo puts it back in place
    assert app_client.post("/api/cart/add", json={"product_id": 999999}, headers=H).status_code == 400

    page = app_client.get("/cart").get_data(as_text=True)
    assert 'data-react="cart"' in page and "data-react-data" in page and "react/sadhana-react.js" in page


def test_react_admin_api(app_client):
    _, data = place(app_client)
    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    with app_client.session_transaction() as s:
        s["csrf"] = "csrf-ok"
    assert app_client.get("/api/admin/orders").status_code == 401
    assert app_client.post(f"/api/admin/orders/{order['order_id']}/mark_paid", json={}, headers=H).status_code == 401
    assert app_client.get("/api/admin/customers").status_code == 401

    admin_login(app_client)
    listing = app_client.get("/api/admin/orders").get_json()
    assert any(o["code"] == data["order_id"] for o in listing["orders"]) and listing["counts"]["pending_payment"] >= 1

    url = f"/api/admin/orders/{order['order_id']}"
    assert app_client.post(url + "/mark_paid", json={}).status_code == 400            # no CSRF token
    assert app_client.post(url + "/explode", json={}, headers=H).status_code == 404
    res = app_client.post(url + "/mark_paid", json={"method": "upi", "ref": "UTR9"}, headers=H).get_json()
    assert res["ok"] and res["order"]["status"] == "paid"
    res = app_client.post(url + "/mark_paid", json={"method": "upi"}, headers=H).get_json()
    assert not res["ok"]                                                                 # double click is harmless
    res = app_client.post(url + "/mark_shipped", json={"courier": "DTDC", "tracking_url": "ftp://x"}, headers=H).get_json()
    assert not res["ok"] and res["tone"] == "error"
    res = app_client.post(url + "/mark_shipped", json={"courier": "DTDC", "tracking_url": "https://t.example/1"},
                          headers=H).get_json()
    assert res["ok"] and res["order"]["status"] == "shipped"

    res = app_client.post("/api/admin/products/1", json={"price": "321.50", "stock": 7, "is_active": True,
                                                          "flavour_color": "#AA5500"}, headers=H)
    p = res.get_json()["product"]
    assert p["price"] == "321.50" and p["stock"] == 7 and p["flavour_color"].upper() == "#AA5500"
    assert app_client.post("/api/admin/products/1", json={"stock": -1}, headers=H).status_code == 400
    assert app_client.post("/api/admin/products/999999", json={"stock": 1}, headers=H).status_code == 404

    users = app_client.get("/api/admin/customers").get_json()["users"]
    assert any(u["name"] == "Asha Rao" for u in users)
    for url, screen in [("/admin/orders", "orders"), ("/admin/products", "products"), ("/admin/users", "customers")]:
        assert f'data-react="{screen}"' in app_client.get(url).get_data(as_text=True)


# =============================================================== reviews + demo data
def test_reviews_from_order_page_and_admin_moderation(app_client):
    _, data = place(app_client)
    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    token, oid = order["pay_token"], order["order_id"]
    with app_client.session_transaction() as s:
        s["csrf"] = "csrf-ok"
    form = {"product_id": 1, "rating": 5, "comment": "Thick, fragrant and honest.", "csrf": "csrf-ok"}
    app_client.post(f"/track/{token}/review", data=form)                         # not delivered yet
    assert db_one("SELECT COUNT(*) n FROM reviews WHERE order_id=%s", (oid,))["n"] == 0
    assert "How was it?" not in app_client.get(f"/track/{token}").get_data(as_text=True)

    admin_login(app_client)
    for step in ("mark_paid", "mark_shipped", "mark_delivered"):
        app_client.post(f"/admin/orders/{oid}/{step}", data={"method": "upi", "csrf": "csrf-ok"})
    page = app_client.get(f"/track/{token}").get_data(as_text=True)
    assert "How was it?" in page and "Wild Forest Honey 500g" in page

    assert app_client.post(f"/track/{token}/review", data={**form, "csrf": "bad"}).status_code == 400
    app_client.post(f"/track/{token}/review", data={**form, "product_id": 999})   # not in this order
    app_client.post(f"/track/{token}/review", data=form)
    app_client.post(f"/track/{token}/review", data=form)                          # twice -> still one
    rv = db_one("SELECT * FROM reviews WHERE order_id=%s", (oid,))
    assert rv["rating"] == 5 and rv["product_id"] == 1
    assert db_one("SELECT COUNT(*) n FROM reviews WHERE order_id=%s", (oid,))["n"] == 1

    public = app_client.get("/reviews").get_data(as_text=True)
    assert "Thick, fragrant and honest." in public and "Verified buyer" in public
    assert "Thick, fragrant and honest." in app_client.get("/admin/reviews").get_data(as_text=True)

    app_client.post(f"/admin/reviews/{rv['review_id']}/hide", data={"csrf": "csrf-ok"})
    assert "Thick, fragrant and honest." not in app_client.get("/reviews").get_data(as_text=True)
    app_client.post(f"/admin/reviews/{rv['review_id']}/show", data={"csrf": "csrf-ok"})
    assert "Thick, fragrant and honest." in app_client.get("/reviews").get_data(as_text=True)
    app_client.post(f"/admin/reviews/{rv['review_id']}/delete", data={"csrf": "csrf-ok"})
    assert db_one("SELECT COUNT(*) n FROM reviews WHERE review_id=%s", (rv["review_id"],))["n"] == 0


def test_sample_data_notice_and_removal(app_client):
    conn = mysql.connector.connect(**config.db_connect_args())
    cur = conn.cursor()
    cur.execute("INSERT INTO customers (name, email, phone_e164) VALUES ('Demo Person', 'demo.person@example.com', '+919800000009')")
    cid = cur.lastrowid
    cur.execute("INSERT INTO orders (customer_id, order_status, customer_name, total) VALUES (%s, 'paid', 'Demo Person', 10)", (cid,))
    demo_oid = cur.lastrowid
    cur.execute("INSERT INTO messages (order_id, sender, body) VALUES (%s, 'store', 'hello')", (demo_oid,))
    cur.execute("INSERT INTO reviews (customer_id, product_id, rating, comment) VALUES (%s, 1, 5, 'fake')", (cid,))
    conn.commit()
    cur.close()
    conn.close()
    _, data = place(app_client)                                       # a real order must survive

    admin_login(app_client)
    page = app_client.get("/admin/dashboard").get_data(as_text=True)
    assert "Sample data is still in your shop" in page
    assert app_client.post("/admin/remove-demo", data={"csrf": "bad"}).status_code == 400
    app_client.post("/admin/remove-demo", data={"csrf": "csrf-ok"})
    assert db_one("SELECT COUNT(*) n FROM customers WHERE email LIKE '%%@example.com'")["n"] == 0
    assert db_one("SELECT COUNT(*) n FROM orders WHERE order_id=%s", (demo_oid,))["n"] == 0
    assert db_one("SELECT COUNT(*) n FROM messages WHERE order_id=%s", (demo_oid,))["n"] == 0
    assert db_one("SELECT COUNT(*) n FROM orders WHERE order_code=%s", (data["order_id"],))["n"] == 1
    assert "Sample data is still in your shop" not in app_client.get("/admin/dashboard").get_data(as_text=True)


def test_start_opens_home_page():
    src = open(os.path.join(ROOT, "setup_sadhana.py"), encoding="utf-8").read()
    assert 'webbrowser.open(f"{url}/")' in src and "/products\")" not in src


def test_customer_upi_id_and_payments_screen(app_client):
    _, data = place(app_client)
    token = data["pay_url"].rsplit("/", 1)[1]
    oid = db_one("SELECT order_id FROM orders WHERE pay_token=%s", (token,))["order_id"]
    with app_client.session_transaction() as s:
        s["csrf"] = "csrf-ok"
    res = app_client.post(f"/pay/{token}/utr", data={"utr": "512345678901", "upi_id": "not a upi", "csrf": "csrf-ok"})
    assert "upi_invalid" in res.headers["Location"]
    assert db_one("SELECT customer_payment_ref r FROM orders WHERE order_id=%s", (oid,))["r"] is None
    app_client.post(f"/pay/{token}/utr", data={"utr": "512345678901", "upi_id": " Ravi.K@OKAXIS ", "csrf": "csrf-ok"})
    row = db_one("SELECT customer_payment_ref r, customer_upi_id u FROM orders WHERE order_id=%s", (oid,))
    assert row["r"] == "512345678901" and row["u"] == "ravi.k@okaxis"
    assert "ravi.k@okaxis" in msgs(oid)[-1]["body"]
    assert 'value="ravi.k@okaxis"' in app_client.get(f"/pay/{token}").get_data(as_text=True)

    admin_login(app_client)
    html = app_client.get("/admin/payments").get_data(as_text=True)
    assert data["order_id"] in html and "ravi.k@okaxis" in html and "512345678901" in html and "Says paid" in html
    assert re.search(r'Payments<span class="nav-count"[^>]*>\d+', html)           # side-nav badge: payments to check
    thread = app_client.get(f"/api/admin/messages/{oid}").get_json()
    assert thread["order"]["upi_id"] == "ravi.k@okaxis" and thread["order"]["ref"] == "512345678901"
    orders = app_client.get("/api/admin/orders").get_json()["orders"]
    assert next(o for o in orders if o["id"] == oid)["upi_id"] == "ravi.k@okaxis"

    # Mark paid (as from the inbox button) moves it to the Paid tab
    res = app_client.post(f"/api/admin/orders/{oid}/mark_paid", json={"method": "upi", "ref": "512345678901"}, headers=H)
    assert res.get_json()["ok"]
    unpaid = app_client.get("/admin/payments").get_data(as_text=True)
    paid = app_client.get("/admin/payments?tab=paid").get_data(as_text=True)
    assert data["order_id"] not in unpaid.split("<tbody>")[1] and data["order_id"] in paid and "ravi.k@okaxis" in paid


def test_reminders_and_not_seen_list(app_client):
    _, data = place(app_client)
    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    oid, token = order["order_id"], order["pay_token"]
    admin_login(app_client)
    unseen = app_client.get("/admin/payments?tab=unseen").get_data(as_text=True)
    assert data["order_id"] in unseen and "sms:" in unseen and f"/track/{token}" in unseen   # first update not opened yet

    res = app_client.post(f"/admin/orders/{oid}/remind", data={"csrf": "csrf-ok"})
    assert res.status_code == 302
    last = msgs(oid)[-1]
    assert last["sender"] == "store" and "waiting for payment" in last["body"] and last["read_by_customer"] == 0
    assert db_one("SELECT reminded_at FROM orders WHERE order_id=%s", (oid,))["reminded_at"] is not None
    assert app_client.get(f"/api/admin/messages/{oid}").get_json()["messages"][-1]["seen"] is False

    # remind-all only touches orders older than a day that were not reminded today
    db_exec("UPDATE orders SET created_at = NOW() - INTERVAL 3 DAY, reminded_at = NULL WHERE order_id=%s", (oid,))
    n_before = len(msgs(oid))
    app_client.post("/admin/payments/remind-all", data={"csrf": "csrf-ok"})
    assert len(msgs(oid)) == n_before + 1
    app_client.post("/admin/payments/remind-all", data={"csrf": "csrf-ok"})
    assert len(msgs(oid)) == n_before + 1                                   # not twice in one day

    app_client.get(f"/track/{token}")                                       # customer opens the order page
    assert app_client.get(f"/api/admin/messages/{oid}").get_json()["messages"][-1]["seen"] is True
    assert data["order_id"] not in app_client.get("/admin/payments?tab=unseen").get_data(as_text=True)
    assert app_client.post(f"/admin/orders/{oid}/remind", data={}).status_code == 400              # CSRF


def test_phone_notifications(app_client, monkeypatch):
    import notify
    public, private = notify.new_vapid_keys()
    monkeypatch.setattr(config, "VAPID_PUBLIC_KEY", public)
    monkeypatch.setattr(config, "VAPID_PRIVATE_KEY", private)
    monkeypatch.setattr(notify, "ASYNC", False)
    sent = []

    def fake_webpush(sub, payload, **kw):
        sent.append((sub["endpoint"], json.loads(payload), kw["vapid_claims"]))
    import pywebpush
    monkeypatch.setattr(pywebpush, "webpush", fake_webpush)

    _, data = place(app_client)
    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    oid, token = order["order_id"], order["pay_token"]
    html = app_client.get(f"/track/{token}").get_data(as_text=True)
    assert public in html                                                    # key for the Notify me button
    with app_client.session_transaction() as s:
        s["csrf"] = "csrf-ok"
    url = f"/api/track/{token}/push"
    good = {"subscription": {"endpoint": "https://fcm.googleapis.com/fcm/send/abc",
                             "keys": {"p256dh": "BPk3", "auth": "a1b2"}}}
    assert app_client.post(url, json=good).status_code == 400               # no CSRF
    assert app_client.post(url, json={"subscription": {"endpoint": "http://x"}}, headers=H).status_code == 400
    assert app_client.post(url, json=good, headers=H).get_json()["ok"]
    assert app_client.post(url, json=good, headers=H).get_json()["ok"]      # same phone again: stored once
    assert db_one("SELECT COUNT(*) n FROM push_subscriptions WHERE order_id=%s", (oid,))["n"] == 1

    admin_login(app_client)
    app_client.post(f"/api/admin/messages/{oid}", json={"body": "Packed and ready!"}, headers=H)
    assert sent and sent[-1][0] == good["subscription"]["endpoint"]
    assert sent[-1][1]["body"] == "Packed and ready!" and sent[-1][1]["url"] == f"/track/{token}#messages"
    n = len(sent)
    app_client.post(f"/api/track/{token}/messages", json={"body": "Thanks"}, headers=H)
    assert len(sent) == n                                                    # customer's own messages: no push
    assert app_client.get(f"/api/admin/messages/{oid}").get_json()["order"]["push"] is True
    res = app_client.post(f"/admin/orders/{oid}/notify", data={"csrf": "csrf-ok"}, follow_redirects=True)
    assert "already seen" in res.get_data(as_text=True)                      # customer replied = page was opened


def test_push_off_without_keys(app_client, monkeypatch):
    monkeypatch.setattr(config, "VAPID_PUBLIC_KEY", "")
    monkeypatch.setattr(config, "VAPID_PRIVATE_KEY", "")
    _, data = place(app_client)
    token = data["pay_url"].rsplit("/", 1)[1]
    with app_client.session_transaction() as s:
        s["csrf"] = "csrf-ok"
    res = app_client.post(f"/api/track/{token}/push", json={"subscription": {}}, headers=H)
    assert res.status_code == 400 and "not set up" in res.get_json()["message"]


@pytest.fixture()
def phonepe_on(app_client, fake_api, monkeypatch):
    import payments
    monkeypatch.setattr(config, "PHONEPE_CLIENT_ID", "pp-client")
    monkeypatch.setattr(config, "PHONEPE_CLIENT_SECRET", "pp-secret")
    monkeypatch.setattr(config, "PHONEPE_API_BASE", fake_api)
    monkeypatch.setattr(config, "PHONEPE_OAUTH_BASE", fake_api)
    monkeypatch.setattr(config, "PHONEPE_WEBHOOK_USER", "hookuser")
    monkeypatch.setattr(config, "PHONEPE_WEBHOOK_PASSWORD", "hookpass")
    payments._pp_token.update(value=None, refresh_at=0)
    FakeAPI.phonepe.update(state="COMPLETED", amount=None, token_calls=0, pays=[])
    with app_client.session_transaction() as s:
        s["csrf"] = "csrf-ok"
    return app_client


def _pp_order(client):
    _, data = place(client)
    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    FakeAPI.phonepe["amount"] = int(order["total"] * 100)
    return order


def test_phonepe_pays_and_confirms_automatically(phonepe_on):
    c = phonepe_on
    order = _pp_order(c)
    token, oid = order["pay_token"], order["order_id"]
    html = c.get(f"/pay/{token}").get_data(as_text=True)
    assert "Pay now" in html and "PhonePe Payment Gateway" in html and "Or pay to our UPI ID" in html  # QR kept as backup
    assert c.post(f"/pay/{token}/phonepe", data={}).status_code == 400                       # CSRF
    res = c.post(f"/pay/{token}/phonepe", data={"csrf": "csrf-ok"})
    assert res.status_code == 303 and res.headers["Location"].startswith("https://mercury.phonepe.test/checkout")
    body = FakeAPI.phonepe["pays"][-1]
    assert body["amount"] == int(order["total"] * 100) and body["paymentFlow"]["type"] == "PG_CHECKOUT"
    assert body["merchantOrderId"].startswith(order["order_code"] + "-")
    assert body["paymentFlow"]["merchantUrls"]["redirectUrl"].endswith(f"/pay/{token}/phonepe/return")
    assert db_one("SELECT provider_session_id s FROM orders WHERE order_id=%s", (oid,))["s"] == body["merchantOrderId"]

    res = c.get(f"/pay/{token}/phonepe/return")                         # customer comes back from PhonePe
    assert "status=success" in res.headers["Location"]
    row = db_one("SELECT * FROM orders WHERE order_id=%s", (oid,))
    assert row["order_status"] == "paid" and row["payment_method"] == "phonepe" and row["payment_ref"] == "OM-TXN-9"
    assert row["customer_payment_ref"] == "623456789012" and row["customer_upi_id"] == "meena@ybl"
    assert len(auto_with(oid, "received by UPI (PhonePe)")) == 1
    c.get(f"/pay/{token}/phonepe/return")                               # reload: no second receipt
    assert len(auto_with(oid, "received")) == 1
    assert FakeAPI.phonepe["token_calls"] == 1                         # token is cached


def test_phonepe_pending_failed_and_wrong_amount(phonepe_on):
    c = phonepe_on
    order = _pp_order(c)
    token, oid = order["pay_token"], order["order_id"]
    c.post(f"/pay/{token}/phonepe", data={"csrf": "csrf-ok"})
    FakeAPI.phonepe["state"] = "PENDING"
    assert "status=pending" in c.get(f"/pay/{token}/phonepe/return").headers["Location"]
    html = c.get(f"/pay/{token}?status=pending").get_data(as_text=True)
    assert "still confirming" in html and 'http-equiv="refresh"' in html
    FakeAPI.phonepe["state"] = "FAILED"
    assert "phonepe_failed" in c.get(f"/pay/{token}/phonepe/return").headers["Location"]
    FakeAPI.phonepe.update(state="COMPLETED", amount=100)              # 1 rupee instead of the total
    c.get(f"/pay/{token}/phonepe/return")
    assert db_one("SELECT order_status s FROM orders WHERE order_id=%s", (oid,))["s"] == "pending_payment"
    FakeAPI.phonepe["amount"] = int(order["total"] * 100)              # the pay page itself re-checks
    c.get(f"/pay/{token}")
    assert db_one("SELECT order_status s FROM orders WHERE order_id=%s", (oid,))["s"] == "paid"


def test_phonepe_webhook(phonepe_on):
    import hashlib
    c = phonepe_on
    order = _pp_order(c)
    token, oid = order["pay_token"], order["order_id"]
    c.post(f"/pay/{token}/phonepe", data={"csrf": "csrf-ok"})
    mid = db_one("SELECT provider_session_id s FROM orders WHERE order_id=%s", (oid,))["s"]
    hook = {"event": "checkout.order.completed", "payload": {"merchantOrderId": mid, "state": "COMPLETED",
                                                              "amount": 1}}
    assert c.post("/webhook/phonepe", json=hook).status_code == 401
    assert c.post("/webhook/phonepe", json=hook, headers={"Authorization": "wrong"}).status_code == 401
    good = {"Authorization": hashlib.sha256(b"hookuser:hookpass").hexdigest()}
    FakeAPI.phonepe["state"] = "PENDING"                               # body says COMPLETED, PhonePe says not yet
    assert c.post("/webhook/phonepe", json=hook, headers=good).status_code == 200
    assert db_one("SELECT order_status s FROM orders WHERE order_id=%s", (oid,))["s"] == "pending_payment"
    FakeAPI.phonepe["state"] = "COMPLETED"
    assert c.post("/webhook/phonepe", json=hook, headers=good).status_code == 200
    assert db_one("SELECT order_status s FROM orders WHERE order_id=%s", (oid,))["s"] == "paid"
    assert c.post("/webhook/phonepe", json=hook, headers=good).status_code == 200      # retry: still one receipt
    assert len(auto_with(oid, "received")) == 1
    unknown = {"event": "checkout.order.completed", "payload": {"merchantOrderId": "NOPE-1"}}
    assert c.post("/webhook/phonepe", json=unknown, headers=good).status_code == 200


def test_phonepe_off_keeps_qr_flow(app_client):
    _, data = place(app_client)
    html = app_client.get(data["pay_url"].replace("http://localhost:5000", "")).get_data(as_text=True)
    assert "Open UPI app" in html and "PhonePe Payment Gateway" not in html
    token = data["pay_url"].rsplit("/", 1)[1]
    with app_client.session_transaction() as s:
        s["csrf"] = "csrf-ok"
    assert "phonepe" not in app_client.post(f"/pay/{token}/phonepe", data={"csrf": "csrf-ok"}).headers["Location"]


def test_cloud_database_settings(monkeypatch):
    monkeypatch.setattr(config, "DB_SSL", False)
    assert "ssl_ca" not in config.db_connect_args()                   # local MySQL: as before
    monkeypatch.setattr(config, "DB_SSL", True)
    monkeypatch.setattr(config, "DB_SSL_CA", "")
    args = config.db_connect_args(with_database=False)
    assert args["ssl_verify_cert"] and args["ssl_verify_identity"] and os.path.exists(args["ssl_ca"])
    assert "database" not in args
    import deploy_setup                                                # the Render deploy step imports cleanly
    assert callable(deploy_setup.main)
    text = open(os.path.join(os.path.dirname(config.__file__), "render.yaml"), encoding="utf-8").read()
    assert "python deploy_setup.py" in text and "startCommand: gunicorn app:app" in text
    blocks = {b.split("\n")[0].strip(): b for b in text.split("- key: ")[1:]}
    assert 'value: "true"' in blocks["DB_SSL"] and "generateValue: true" in blocks["FLASK_SECRET_KEY"]
    assert all("sync: false" in blocks[k] for k in ("DB_PASSWORD", "ADMIN_PASSWORD", "DB_HOST", "DB_USER"))


def test_our_story_page(app_client, monkeypatch, tmp_path):
    """Our Story: plain stills before the film exists, the scroll film once frames are built,
    real shop prices on the last scene, and Add to cart through the shop's own cart."""
    import json as _json
    import app as app_module
    # before any frames: no film markup, the four lines as plain stills, nav points here
    monkeypatch.setattr(app_module, "story_frames", lambda: {})
    html = app_client.get("/our-story").get_data(as_text=True)
    assert "story-stage" not in html and "gsap.min.js" not in html
    assert html.count('<figure class="story-still') == 5 and "It starts with one flower." in html
    assert 'href="/our-story"' in html and app_client.get("/about").status_code == 200
    # chosen sizes: price from the database, hidden products left out
    rows = [db_one("SELECT product_id, slug, price FROM products ORDER BY product_id LIMIT 1 OFFSET %s", (n,)) for n in (0, 1)]
    db_exec("UPDATE products SET is_active = 0 WHERE product_id = %s", (rows[1]["product_id"],))
    try:
        monkeypatch.setitem(app_module.content.STORY, "product_slugs", [rows[0]["slug"], rows[1]["slug"]])
        html = app_client.get("/our-story").get_data(as_text=True)
        assert f'name="product_id" value="{rows[0]["product_id"]}"' in html
        assert f'value="{rows[1]["product_id"]}"' not in html
        assert app_module.money_filter(rows[0]["price"]) in html
    finally:
        db_exec("UPDATE products SET is_active = 1 WHERE product_id = %s", (rows[1]["product_id"],))
    # once frames are built: the pinned film, frame 1 preloaded, scripts served from the site
    frames = {"desktop": {"count": 150, "w": 1280, "h": 720, "stills": 5},
              "mobile": {"count": 150, "w": 720, "h": 1280, "stills": 5}, "rev": 3}
    monkeypatch.setattr(app_module, "story_frames", lambda: frames)
    html = app_client.get("/our-story").get_data(as_text=True)
    assert "story-stage" in html and "story-motion" in html and "prefers-reduced-motion" in html
    assert 'rel="preload" as="image"' in html and "story/desktop/f001.webp" in html and "story/mobile/f001.webp" in html
    assert 'data-base="/static/story/"' in html
    assert _json.loads(html.split("data-frames='")[1].split("'")[0])["rev"] == 3
    for js in ("vendor/story/gsap.min.js", "vendor/story/ScrollTrigger.min.js", "vendor/story/lenis.min.js", "js/story.js"):
        assert js in html and app_client.get("/static/" + js).status_code == 200
    # Add to cart from the film uses /cart/add and answers with the new count
    with app_client.session_transaction() as s:
        s["cart"] = []
    page = app_client.get("/our-story").get_data(as_text=True)
    csrf = page.split('name="csrf" value="')[1].split('"')[0]
    r = app_client.post("/cart/add", data={"csrf": csrf, "product_id": rows[0]["product_id"], "qty": 1},
                        headers={"X-Requested-With": "fetch"})
    assert r.status_code == 200 and r.get_json() == {"ok": True, "count": 1}
    # manifest reader: {} without a file
    monkeypatch.setattr(app_module.app, "static_folder", str(tmp_path))
    monkeypatch.undo()
    assert isinstance(app_module.story_frames(), dict)


def test_hejjenu_landing_page(app_client):
    """The Hejjenu page: price from the database, the shop's own cart, sold out and hidden handled."""
    import app as app_module
    slug = app_module.HEJJENU_SLUG
    db_exec("INSERT INTO products (product_name, slug, price, stock, details) VALUES "
            "('Hejjenu Wild Rock-Bee Honey, 500 ml', %s, 479, 80, 'Taste: Bold, smoky')", (slug,))
    row = db_one("SELECT product_id, price, stock FROM products WHERE slug=%s", (slug,))
    pid = row["product_id"]
    html = app_client.get("/hejjenu").get_data(as_text=True)
    assert app_module.inr_filter(row["price"]) in html and html.count('action="/cart/add"') == 3
    for claim in ("lab tested", "certified", "100%", "fssai", "whatsapp"):    # nothing we cannot back up
        assert claim not in html.lower(), claim
    csrf = html.split('name="csrf" value="')[1].split('"')[0]
    with app_client.session_transaction() as s:
        s["cart"] = []
    form = {"csrf": csrf, "product_id": pid, "qty": 2, "next": "/hejjenu#buy"}
    r = app_client.post("/cart/add", data=form, headers={"X-Requested-With": "fetch"})
    assert r.get_json() == {"ok": True, "count": 2}
    r = app_client.post("/cart/add", data=form)                              # without JavaScript
    assert r.status_code == 302 and r.headers["Location"].endswith("/hejjenu#buy")
    assert app_client.get("/api/cart").status_code == 200
    with app_client.session_transaction() as s:
        assert s["cart"] == [{"product_id": pid, "qty": 4}]
    try:
        db_exec("UPDATE products SET stock=0 WHERE product_id=%s", (pid,))
        html = app_client.get("/hejjenu").get_data(as_text=True)
        assert "Sold out for now" in html and "data-hj-bar" not in html
        db_exec("UPDATE products SET is_active=0 WHERE product_id=%s", (pid,))
        assert app_client.get("/hejjenu").status_code == 404
    finally:
        db_exec("DELETE FROM products WHERE product_id=%s", (pid,))
