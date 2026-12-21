"""End-to-end tests against a real MySQL/MariaDB database and a local fake of the
Meta Graph API (and PayPal API). Nothing is sent to the internet.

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


# ---------------------------------------------------------------- fake Meta / PayPal API
class FakeAPI(BaseHTTPRequestHandler):
    requests = []          # every JSON body received
    mode = "ok"            # ok | http500 | template_missing_hi
    counter = 0
    paypal_amount = {}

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
        if self.path == "/v1/oauth2/token":                       # PayPal auth
            return self._json(200, {"access_token": "pp-token"})
        if self.path == "/v2/checkout/orders":                     # PayPal create
            body = json.loads(raw)
            FakeAPI.requests.append({"paypal_create": body})
            return self._json(201, {"id": "PPORDER1", "status": "PAYER_ACTION_REQUIRED",
                                    "links": [{"rel": "payer-action", "href": "https://paypal.test/approve"}]})
        if self.path.startswith("/v2/checkout/orders/") and self.path.endswith("/capture"):
            amt = FakeAPI.paypal_amount
            return self._json(201, {"id": "PPORDER1", "status": "COMPLETED", "purchase_units": [
                {"payments": {"captures": [{"id": "CAPTURE1", "amount": amt}]}}]})

        body = json.loads(raw)                                     # WhatsApp send
        body["_auth"] = self.headers.get("Authorization")
        body["_path"] = self.path
        FakeAPI.requests.append(body)
        if FakeAPI.mode == "http500":
            return self._json(500, {"error": {"message": "boom"}})
        if FakeAPI.mode == "template_missing_hi" and body["template"]["language"]["code"] == "hi":
            return self._json(404, {"error": {"code": 132001, "message": "Template name does not exist in the translation"}})
        FakeAPI.counter += 1
        return self._json(200, {"messaging_product": "whatsapp",
                                "contacts": [{"input": body["to"], "wa_id": body["to"]}],
                                "messages": [{"id": f"wamid.TEST{FakeAPI.counter}"}]})


@pytest.fixture(scope="session")
def fake_api():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeAPI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(scope="session")
def database():
    conn = mysql.connector.connect(host=config.DB_HOST, user=config.DB_USER, password=config.DB_PASSWORD)
    cur = conn.cursor()
    cur.execute(f"DROP DATABASE IF EXISTS `{config.DB_NAME}`")
    cur.close()
    conn.close()
    migrate.main()  # fresh install path: schema.sql + seeds
    conn = mysql.connector.connect(host=config.DB_HOST, user=config.DB_USER, password=config.DB_PASSWORD,
                                   database=config.DB_NAME)
    cur = conn.cursor()
    cur.execute("INSERT INTO products (product_id, product_name, price, weight_grams) VALUES "
                "(1, 'Wild Forest Honey 500g', 499.00, 650), (2, 'Ondu Hejje Honey 250g', 299.00, 350)")
    conn.commit()
    cur.close()
    conn.close()


@pytest.fixture()
def app_client(fake_api, database, monkeypatch):
    monkeypatch.setattr(config, "WA_DRY_RUN", False)
    monkeypatch.setattr(config, "WA_TOKEN", "test-token")
    monkeypatch.setattr(config, "WA_PHONE_ID", "1234567890")
    monkeypatch.setattr(config, "WA_GRAPH_URL", fake_api)
    monkeypatch.setattr(config, "OWNER_NUMBER", "+919900000001")
    monkeypatch.setattr(config, "WA_VERIFY_TOKEN", "verify-me")
    monkeypatch.setattr(config, "WA_APP_SECRET", "app-secret")
    monkeypatch.setattr(config, "UPI_VPA", "sadhana@okhdfcbank")
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "admin-pw")
    monkeypatch.setattr(config, "CHECKOUT_RATE_LIMIT", 1000)
    monkeypatch.setattr(config, "WA_TEMPLATE_LANGS", ["en"])
    FakeAPI.requests.clear()
    FakeAPI.mode = "ok"
    import app as app_module
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as client:
        yield client


def db_one(sql, params=()):
    conn = mysql.connector.connect(host=config.DB_HOST, user=config.DB_USER, password=config.DB_PASSWORD,
                                   database=config.DB_NAME)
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
                "postal_code": "560038", "country": "IN", "wa_consent": True, "lang": "en"}
    customer.update(overrides.pop("customer", {}))
    body = {"customer": customer, "items": [{"product_id": 1, "qty": 2}, {"product_id": 2, "qty": 1}],
            # A malicious client total that must be ignored:
            "total": 1, "price": 1}
    body.update(overrides)
    return body


def wa_sent(template):
    return [r for r in FakeAPI.requests if r.get("template", {}).get("name") == template]


def params_of(msg):
    return [p["text"] for p in msg["template"]["components"][0]["parameters"]]


def place(client, **overrides):
    res = client.post("/checkout", json=order_payload(**overrides))
    return res, res.get_json()


# =============================================================== PHASE 1
def test_phase1_checkout_saves_order_with_server_total_and_alerts_owner(app_client):
    res, data = place(app_client, customer={"wa_consent": False})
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

    [owner_msg] = wa_sent("new_order")
    assert owner_msg["to"] == "919900000001"
    assert owner_msg["_auth"] == "Bearer test-token"
    assert owner_msg["_path"] == "/v21.0/1234567890/messages"
    p = params_of(owner_msg)
    assert p[0] == data["order_id"] and p[1] == "Asha Rao" and p[2] == "+919845012345"
    assert p[3] == "Wild Forest Honey 500g x2, Ondu Hejje Honey 250g x1"
    assert p[4] == "₹1,511.85"
    assert "\n" not in p[5] and "Bengaluru" in p[5]
    assert not wa_sent("order_confirmation")  # no consent -> nothing to the customer

    log = db_one("SELECT * FROM whatsapp_messages WHERE order_id=%s", (order["order_id"],))
    assert log["status"] == "accepted" and log["wamid"].startswith("wamid.")


def test_phase1_order_is_saved_even_if_whatsapp_fails(app_client):
    FakeAPI.mode = "http500"
    res, data = place(app_client)
    assert res.status_code == 201
    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    assert order is not None
    err = db_one("SELECT * FROM whatsapp_messages WHERE order_id=%s AND template='new_order'", (order["order_id"],))
    assert err["status"] == "error" and "500" in err["error"]


def test_phase1_order_is_saved_if_whatsapp_unreachable(app_client, monkeypatch):
    monkeypatch.setattr(config, "WA_GRAPH_URL", "http://127.0.0.1:9")  # nothing listens there
    res, data = place(app_client)
    assert res.status_code == 201 and data["ok"]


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
    assert app_client.post("/checkout", data={"a": "b"}).status_code == 415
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
    assert "I agree to receive order updates on WhatsApp" in html
    assert "razorpay" not in html.lower()
    assert "WA_TOKEN" not in html and "test-token" not in html


# =============================================================== PHASE 2
def test_phase2_customer_gets_confirmation_with_pay_button(app_client):
    res, data = place(app_client)
    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    [msg] = wa_sent("order_confirmation")
    assert msg["to"] == "919845012345"
    assert params_of(msg) == ["Asha Rao", data["order_id"],
                              "Wild Forest Honey 500g x2, Ondu Hejje Honey 250g x1", "₹1,511.85"]
    button = msg["template"]["components"][1]
    assert button["sub_type"] == "url" and button["parameters"][0]["text"] == order["pay_token"]
    assert data["whatsapp_sent"] is True
    consent = db_one("SELECT * FROM whatsapp_consents WHERE phone_e164='+919845012345' ORDER BY id DESC")
    assert consent["consent"] == 1 and consent["source"] == "checkout"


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


def admin_login(client):
    with client.session_transaction() as s:
        s["csrf"] = "csrf-ok"
    client.post("/admin", data={"username": "admin", "password": "admin-pw", "csrf": "csrf-ok"})


def test_phase2_admin_mark_paid_is_idempotent(app_client):
    _, data = place(app_client)
    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    url = f"/admin/orders/{order['order_id']}/mark_paid"

    assert app_client.post(url, data={"method": "upi"}).status_code == 302  # not logged in -> login
    assert db_one("SELECT order_status s FROM orders WHERE order_id=%s", (order["order_id"],))["s"] == "pending_payment"

    admin_login(app_client)
    assert app_client.post(url, data={"method": "upi", "csrf": "wrong"}).status_code == 400
    app_client.post(url, data={"method": "upi", "ref": "UTR123", "csrf": "csrf-ok"})
    app_client.post(url, data={"method": "upi", "ref": "UTR123", "csrf": "csrf-ok"})  # double click

    paid = db_one("SELECT * FROM orders WHERE order_id=%s", (order["order_id"],))
    assert paid["order_status"] == "paid" and paid["payment_ref"] == "UTR123" and paid["paid_at"]
    assert db_one("SELECT COUNT(*) n FROM payments WHERE order_id=%s", (order["order_id"],))["n"] == 1
    assert len(wa_sent("payment_received")) == 1
    assert params_of(wa_sent("payment_received")[0]) == ["Asha Rao", "₹1,511.85", data["order_id"]]
    [owner] = wa_sent("owner_payment_alert")
    assert owner["to"] == "919900000001" and params_of(owner)[2] == "UPI"

    page = app_client.get("/admin/orders").get_data(as_text=True)
    assert data["order_id"] in page and "Mark shipped" in page


def test_phase2_mark_shipped_sends_tracking(app_client):
    _, data = place(app_client)
    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    admin_login(app_client)
    oid = order["order_id"]
    app_client.post(f"/admin/orders/{oid}/mark_shipped",
                    data={"courier": "DHL", "tracking_url": "https://dhl.test/123", "csrf": "csrf-ok"})
    assert not wa_sent("order_shipped")  # must be paid first
    app_client.post(f"/admin/orders/{oid}/mark_paid", data={"method": "upi", "csrf": "csrf-ok"})
    app_client.post(f"/admin/orders/{oid}/mark_shipped",
                    data={"courier": "DHL", "tracking_url": "https://dhl.test/123", "csrf": "csrf-ok"})
    [msg] = wa_sent("order_shipped")
    assert params_of(msg) == ["Asha Rao", data["order_id"], "DHL"]
    assert msg["template"]["components"][1]["parameters"][0]["text"] == order["pay_token"]
    res = app_client.get(f"/track/{order['pay_token']}")
    html = res.get_data(as_text=True)
    assert res.status_code == 200 and 'href="https://dhl.test/123"' in html and "Shipped" in html


def stripe_sig(payload, secret="whsec_test", ts=None):
    ts = ts or int(time.time())
    sig = hmac.new(secret.encode(), f"{ts}.{payload}".encode(), hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


def stripe_event(order, amount=None, currency=None):
    return json.dumps({"id": "evt_1", "type": "checkout.session.completed", "data": {"object": {
        "id": "cs_test_1", "object": "checkout.session", "payment_status": "paid",
        "amount_total": amount if amount is not None else int(order["total"] * 100),
        "currency": (currency or order["currency"]).lower(), "payment_intent": "pi_123",
        "client_reference_id": str(order["order_id"]),
        "metadata": {"order_id": str(order["order_id"]), "order_code": order["order_code"]}}}})


def test_phase2_stripe_webhook_marks_paid(app_client):
    _, data = place(app_client, customer={"country": "US", "dial_code": "+1", "phone": "(415) 555-2671",
                                          "postal_code": "94105", "city": "San Francisco"})
    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    assert order["currency"] == "USD"

    payload = stripe_event(order)
    assert app_client.post("/webhook/stripe", data=payload,
                           headers={"Stripe-Signature": stripe_sig(payload, "wrong")}).status_code == 400
    bad_amount = stripe_event(order, amount=1)
    app_client.post("/webhook/stripe", data=bad_amount, headers={"Stripe-Signature": stripe_sig(bad_amount)})
    assert db_one("SELECT order_status s FROM orders WHERE order_id=%s", (order["order_id"],))["s"] == "pending_payment"

    for _ in range(2):  # Stripe retries deliveries; must not double-notify
        res = app_client.post("/webhook/stripe", data=payload, headers={"Stripe-Signature": stripe_sig(payload)})
        assert res.status_code == 200
    paid = db_one("SELECT * FROM orders WHERE order_id=%s", (order["order_id"],))
    assert paid["order_status"] == "paid" and paid["payment_method"] == "stripe" and paid["payment_ref"] == "pi_123"
    assert len(wa_sent("payment_received")) == 1 and len(wa_sent("owner_payment_alert")) == 1
    assert params_of(wa_sent("payment_received")[0])[1].startswith("$")


def test_phase2_stripe_start_redirects(app_client, monkeypatch):
    _, data = place(app_client, customer={"country": "GB", "dial_code": "+44", "phone": "07400 123456",
                                          "postal_code": "SW1A 1AA", "city": "London"})
    token = data["pay_url"].rsplit("/", 1)[1]
    import payments
    captured = {}
    monkeypatch.setattr(payments, "stripe_checkout_url",
                        lambda order, s, c: captured.update(order=order, s=s) or ("cs_x", "https://checkout.stripe.test/x"))
    res = app_client.post(f"/pay/{token}/start")
    assert res.status_code == 303 and res.headers["Location"] == "https://checkout.stripe.test/x"
    assert captured["order"]["currency"] == "GBP" and captured["s"].endswith("?status=success")
    assert db_one("SELECT provider_session_id p FROM orders WHERE pay_token=%s", (token,))["p"] == "cs_x"


def test_phase2_paypal_flow(app_client, monkeypatch, fake_api):
    monkeypatch.setattr(config, "INTL_PROVIDER", "paypal")
    monkeypatch.setattr(config, "PAYPAL_CLIENT_ID", "id")
    monkeypatch.setattr(config, "PAYPAL_SECRET", "secret")
    monkeypatch.setattr(config, "PAYPAL_API_BASE", fake_api)
    _, data = place(app_client, customer={"country": "AE", "dial_code": "+971", "phone": "50 123 4567",
                                          "postal_code": "00000", "city": "Dubai"})
    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    assert order["currency"] == "AED"
    token = order["pay_token"]
    res = app_client.post(f"/pay/{token}/start")
    assert res.status_code == 303 and res.headers["Location"] == "https://paypal.test/approve"
    create = [r for r in FakeAPI.requests if "paypal_create" in r][-1]["paypal_create"]
    assert create["purchase_units"][0]["amount"] == {"currency_code": "AED", "value": f"{order['total']:.2f}"}

    FakeAPI.paypal_amount = {"currency_code": "AED", "value": f"{order['total']:.2f}"}
    res = app_client.get(f"/pay/{token}/paypal/return?token=PPORDER1")
    assert "status=success" in res.headers["Location"]
    paid = db_one("SELECT * FROM orders WHERE order_id=%s", (order["order_id"],))
    assert paid["order_status"] == "paid" and paid["payment_ref"] == "CAPTURE1"


def meta_sig(body):
    return "sha256=" + hmac.new(b"app-secret", body, hashlib.sha256).hexdigest()


def test_phase2_whatsapp_webhook_verify_status_and_stop(app_client):
    ok = app_client.get("/webhook/whatsapp?hub.mode=subscribe&hub.verify_token=verify-me&hub.challenge=12345")
    assert ok.status_code == 200 and ok.get_data(as_text=True) == "12345"
    assert app_client.get("/webhook/whatsapp?hub.mode=subscribe&hub.verify_token=nope&hub.challenge=1").status_code == 403

    _, data = place(app_client)
    wamid = wa_sent("order_confirmation")[-1] and \
        db_one("SELECT wamid FROM whatsapp_messages WHERE template='order_confirmation' ORDER BY id DESC")["wamid"]

    def post(payload):
        body = json.dumps(payload).encode()
        return app_client.post("/webhook/whatsapp", data=body, content_type="application/json",
                               headers={"X-Hub-Signature-256": meta_sig(body)})

    def statuses(*items):
        return {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [
            {"field": "messages", "value": {"messaging_product": "whatsapp", "statuses": list(items)}}]}]}

    assert post(statuses({"id": wamid, "status": "delivered", "recipient_id": "919845012345"})).status_code == 200
    assert post(statuses({"id": wamid, "status": "read"})).status_code == 200
    post(statuses({"id": wamid, "status": "delivered"}))  # late, out-of-order event must not downgrade
    assert db_one("SELECT status FROM whatsapp_messages WHERE wamid=%s", (wamid,))["status"] == "read"

    body = b'{"entry": []}'
    assert app_client.post("/webhook/whatsapp", data=body, content_type="application/json",
                           headers={"X-Hub-Signature-256": "sha256=bad"}).status_code == 403

    # Customer replies STOP -> opted out -> no more customer messages, owner still notified.
    post({"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "messages": [
            {"from": "919845012345", "id": "wamid.IN1", "type": "text", "text": {"body": "stop"}}]}}]}]})
    assert db_one("SELECT wa_opt_in FROM customers WHERE phone_e164='+919845012345'")["wa_opt_in"] == 0
    order = db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))
    before = len(wa_sent("payment_received"))
    admin_login(app_client)
    app_client.post(f"/admin/orders/{order['order_id']}/mark_paid", data={"method": "upi", "csrf": "csrf-ok"})
    assert len(wa_sent("payment_received")) == before
    assert wa_sent("owner_payment_alert")


# =============================================================== PHASE 3
def test_phase3_quotes_by_country(app_client):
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


def test_phase3_international_disabled(app_client, monkeypatch):
    monkeypatch.setattr(config, "INTERNATIONAL_ENABLED", False)
    res, data = place(app_client, customer={"country": "US", "dial_code": "+1", "phone": "(415) 555-2671"})
    assert res.status_code == 400 and "only within India" in data["error"]


def test_phase3_template_language_and_fallback(app_client, monkeypatch):
    monkeypatch.setattr(config, "WA_TEMPLATE_LANGS", ["en", "hi"])
    place(app_client, customer={"lang": "hi"})
    assert wa_sent("order_confirmation")[-1]["template"]["language"]["code"] == "hi"
    assert wa_sent("new_order")[-1]["template"]["language"]["code"] == "en"   # owner always default

    FakeAPI.requests.clear()
    FakeAPI.mode = "template_missing_hi"   # hi translation not approved yet -> retry in en
    place(app_client, customer={"lang": "hi"})
    langs = [m["template"]["language"]["code"] for m in wa_sent("order_confirmation")]
    assert langs == ["hi", "en"]


def test_phase3_prices_and_legal_pages(app_client):
    html = app_client.get("/products").get_data(as_text=True)
    assert "₹499" in html
    for page in ("/privacy", "/terms", "/refund-policy", "/shipping-policy"):
        assert app_client.get(page).status_code == 200
    assert app_client.get("/admin/orders").status_code == 302


def test_missing_owner_number_is_logged_not_silent(app_client, monkeypatch):
    monkeypatch.setattr(config, "OWNER_NUMBER", "")
    res, data = place(app_client)
    assert res.status_code == 201
    order = db_one("SELECT order_id FROM orders WHERE order_code=%s", (data["order_id"],))
    row = db_one("SELECT * FROM whatsapp_messages WHERE order_id=%s AND template='new_order'", (order["order_id"],))
    assert row["status"] == "error" and "OWNER_NUMBER" in row["error"]


def test_all_pages_render(app_client):
    """Smoke test: every public, account and admin page renders without errors."""
    _, data = place(app_client)
    token = data["pay_url"].rsplit("/", 1)[1]
    slug = db_one("SELECT COALESCE(slug, product_id) s FROM products LIMIT 1")["s"]
    for url in ["/", "/products", "/products?sort=price_desc&stock=1&rating=4", "/products?q=honey",
                f"/product/{slug}", "/about", "/offline", "/sw.js", "/static/manifest.webmanifest", "/products?view=grid", "/products?category=wild-honey", "/cart", "/login", "/signup", "/admin",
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
    for url in ["/admin/dashboard", "/admin/orders", "/admin/orders?status=paid", "/admin/products", "/admin/users"]:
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
H = {"X-CSRF-Token": "csrf-ok"}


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
