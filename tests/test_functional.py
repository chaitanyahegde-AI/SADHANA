"""Functional tests: whole features, used the way a customer or the shop owner uses them.
They cover what test_e2e.py does not. Same separate test database (sadhana_test), nothing goes online.

    TEST_SADHANA.bat runs these together with the other tests.

The TC numbers match the test case sheet. "known bug" tests describe the CORRECT behaviour of
something that is broken today; when you fix it, pytest reports XPASS(strict): delete the marker then.
"""
import os
import sys
import threading

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# Choose the test database BEFORE anything reads the settings, so the real shop is never used.
os.environ["DB_NAME"] = os.environ.get("TEST_DB_NAME", "sadhana_test")
os.environ["DB_PASSWORD"] = os.environ.get("TEST_DB_PASSWORD", os.environ.get("DB_PASSWORD", ""))
pytest.importorskip("messages", reason="these tests need the latest Sadhana version: run git pull first")

from test_e2e import (H, _pp_order, admin_login, app_client, auto_with, config, database, db_exec,  # noqa: E402,F401
                      db_one, fake_api, order_payload, phonepe_on, place)

import notify  # noqa: E402

PASSWORD = "honey-pass-1"


def known_bug(reason):
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason="known bug: " + reason)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Whatever your .env says: no emails, no phone notifications, no real PhonePe."""
    for name in ("SMTP_HOST", "VAPID_PUBLIC_KEY", "VAPID_PRIVATE_KEY", "PHONEPE_CLIENT_ID", "PHONEPE_CLIENT_SECRET"):
        monkeypatch.setattr(config, name, "")
    monkeypatch.setattr(notify, "ASYNC", False)


@pytest.fixture()
def shop(offline, app_client):  # noqa: F811
    """A visitor's browser, with known products, prices and stock."""
    import app as app_module
    db_exec("UPDATE products SET price=499, stock=500, is_active=1 WHERE product_id=1")
    db_exec("UPDATE products SET price=299, stock=500, is_active=1 WHERE product_id=2")
    app_module.app.config["PROPAGATE_EXCEPTIONS"] = False      # a crash shows the 500 page, as on the real site
    with app_client.session_transaction() as s:
        s["csrf"] = "csrf-ok"
    yield app_client
    app_module.app.config["PROPAGATE_EXCEPTIONS"] = None


def post(client, url, follow=False, **data):
    return client.post(url, data={"csrf": "csrf-ok", **data}, follow_redirects=follow)


def signup(client, name, **changes):
    return post(client, "/signup", **{"username": name, "password": PASSWORD, "first_name": name.title(),
                                      "last_name": "T", "email": f"{name}@mail.test", **changes})


def login(client, name, password=PASSWORD):
    return post(client, "/login", username=name, password=password)


def order_of(data):
    return db_one("SELECT * FROM orders WHERE order_code=%s", (data["order_id"],))


def stock(pid=1):
    return db_one("SELECT stock FROM products WHERE product_id=%s", (pid,))["stock"]


# =============================================================== account
def test_tc01_signup_logout_login(shop):
    assert signup(shop, "tara").headers["Location"] == "/dashboard"
    assert db_one("SELECT password p FROM customers WHERE username='tara'")["p"] != PASSWORD    # stored hashed
    shop.get("/logout")
    assert "/login" in shop.get("/dashboard").headers["Location"]
    assert login(shop, "tara").headers["Location"] == "/dashboard"                               # by username
    shop.get("/logout")
    assert login(shop, "TARA@mail.test").headers["Location"] == "/dashboard"                     # by email, any case


def test_tc02_wrong_password(shop):
    signup(shop, "uma")
    shop.get("/logout")
    assert "don&#39;t match" in login(shop, "uma", "wrong-password").text
    assert "don&#39;t match" in login(shop, "nobody").text                                       # same message
    assert shop.get("/dashboard").status_code == 302


@pytest.mark.parametrize("changes, message", [
    ({"password": "short"}, "at least 8"), ({"email": "not-an-email"}, "valid email"),
    ({"first_name": ""}, "fill in all"), ({"username": "vani"}, "already registered"),
    ({"email": "vani@mail.test"}, "already registered")])
def test_tc03_signup_mistakes(shop, changes, message):
    if not db_one("SELECT 1 FROM customers WHERE username='vani'"):
        signup(shop, "vani")
        shop.get("/logout")
    assert message in signup(shop, "newperson", **changes).text
    assert not db_one("SELECT 1 FROM customers WHERE username='newperson'")


def test_tc04_too_many_login_attempts(shop):
    for _ in range(10):
        login(shop, "nobody", "bad-guess")
    assert "Too many attempts" in login(shop, "nobody", "bad-guess").text


def test_tc05_profile_and_password_change(shop):
    signup(shop, "wasim")
    assert "not correct" in post(shop, "/account/profile", name="Wasim", current_password="nope",
                                 new_password="brand-new-1").text
    post(shop, "/account/profile", name="Wasim Khan", phone="98450 55555", current_password=PASSWORD,
         new_password="brand-new-1")
    row = db_one("SELECT name, phone_e164 FROM customers WHERE username='wasim'")
    assert row == {"name": "Wasim Khan", "phone_e164": "+919845055555"}
    shop.get("/logout")
    assert login(shop, "wasim").status_code == 200                                               # old one refused
    assert login(shop, "wasim", "brand-new-1").status_code == 302


def test_tc06_addresses(shop):
    signup(shop, "xavier")
    base = {"name": "Xavier", "phone": "98450 12345", "city": "Sirsi", "state": "Karnataka", "postal_code": "581401"}
    post(shop, "/account/addresses", line1="1 First Road", **base)
    post(shop, "/account/addresses", line1="2 Second Road", **base)
    assert "Please fill in" in post(shop, "/account/addresses", line1="", **base).text
    first = db_one("SELECT * FROM addresses WHERE line1='1 First Road'")
    second = db_one("SELECT * FROM addresses WHERE line1='2 Second Road'")
    assert first["is_default"] == 1 and second["is_default"] == 0
    post(shop, f"/account/addresses/{second['address_id']}/default")
    assert db_one("SELECT is_default d FROM addresses WHERE address_id=%s", (first["address_id"],))["d"] == 0
    post(shop, f"/account/addresses/{first['address_id']}/delete")
    assert "1 First Road" not in shop.get("/account/addresses").text

    shop.get("/logout")
    signup(shop, "yusuf")                                                                       # someone else
    post(shop, f"/account/addresses/{second['address_id']}/delete")
    assert db_one("SELECT 1 FROM addresses WHERE address_id=%s", (second["address_id"],))


def test_tc07_wishlist(shop):
    assert "/login" in post(shop, "/wishlist/toggle/1").headers["Location"]
    signup(shop, "zoya")
    post(shop, "/wishlist/toggle/1")
    assert "Wild Forest Honey 500g" in shop.get("/account/wishlist").text
    post(shop, "/wishlist/toggle/1")
    assert not db_one("SELECT 1 FROM wishlist WHERE product_id=1")


def test_tc08_customer_sees_only_own_orders(shop):
    signup(shop, "anil")
    _, data = place(shop, customer={"phone": "98450 11111"})
    assert data["order_id"] in shop.get("/account/orders").text
    assert shop.get(f"/account/orders/{data['order_id']}").status_code == 200
    shop.get("/logout")
    signup(shop, "bala")
    assert shop.get(f"/account/orders/{data['order_id']}").status_code == 404


# =============================================================== shopping
def test_tc09_search_filter_sort(shop):
    page = shop.get("/products?view=grid&q=Ondu").text
    assert "Ondu Hejje Honey 250g" in page and "Wild Forest Honey 500g" not in page
    page = shop.get("/products?view=grid&min=400").text
    assert "Wild Forest Honey 500g" in page and "Ondu Hejje Honey 250g" not in page
    page = shop.get("/products?view=grid&sort=price_asc").text
    assert page.index("Ondu Hejje Honey 250g") < page.index("Wild Forest Honey 500g")
    assert shop.get("/products?q=' OR 1=1 --&min=abc&page=-5&sort=junk").status_code == 200


def test_tc10_cart_add_update_remove(shop):
    post(shop, "/cart/add", product_id=1, qty=2)
    post(shop, "/cart/add", product_id=1, qty=1)
    cart = shop.get("/api/cart").get_json()
    assert cart["count"] == 3 and cart["subtotal"] == "₹1,497" and cart["shipping"] == "₹150"
    post(shop, "/cart/update", index=0, qty=4)
    cart = shop.get("/api/cart").get_json()
    assert cart["subtotal"] == "₹1,996" and cart["free_shipping"] is True
    shop.get("/remove_from_cart/0")
    assert shop.get("/api/cart").get_json()["lines"] == []
    assert shop.get("/checkout").headers["Location"] == "/cart"                                  # nothing to buy


def test_tc11_cart_is_empty_after_order(shop):
    post(shop, "/cart/add", product_id=1, qty=1)
    place(shop)
    assert shop.get("/api/cart").get_json()["count"] == 0


def test_tc12_hidden_product_cannot_be_opened_or_bought(shop):
    db_exec("UPDATE products SET is_active=0 WHERE product_id=2")
    assert shop.get("/product/2").status_code == 404
    res, data = place(shop, items=[{"product_id": 2, "qty": 1}])
    assert res.status_code == 400 and "no longer available" in data["error"]


def test_tc13_stock_goes_down_and_cancel_restores_it(shop):
    before = stock()
    _, data = place(shop, items=[{"product_id": 1, "qty": 3}])
    assert stock() == before - 3
    oid = order_of(data)["order_id"]
    admin_login(shop)
    post(shop, f"/admin/orders/{oid}/cancel")
    post(shop, f"/admin/orders/{oid}/cancel")                                                    # double click
    assert stock() == before and order_of(data)["order_status"] == "cancelled"
    assert len(auto_with(oid, "was cancelled")) == 1


def test_tc14_cannot_order_more_than_stock(shop):
    db_exec("UPDATE products SET stock=2 WHERE product_id=1")
    res, data = place(shop, items=[{"product_id": 1, "qty": 3}])
    assert res.status_code == 400 and "Only 2 left" in data["error"] and stock() == 2


def test_tc15_express_delivery(shop):
    _, data = place(shop, items=[{"product_id": 1, "qty": 1}], delivery="express")
    order = order_of(data)
    assert order["delivery_option"] == "express" and str(order["total"]) == "773.95"             # 499 + 250 + 24.95


def test_tc16_pin_code_check(shop):
    assert shop.get("/api/delivery-estimate?pincode=560038").get_json()["zone"] == "Karnataka"
    assert shop.get("/api/delivery-estimate?pincode=12").get_json()["ok"] is False


def test_tc17_newsletter(shop):
    for _ in range(2):
        post(shop, "/newsletter", email="Fan@Mail.test")
    post(shop, "/newsletter", email="nonsense")
    assert db_one("SELECT COUNT(*) n FROM newsletter WHERE email='fan@mail.test'")["n"] == 1
    assert not db_one("SELECT 1 FROM newsletter WHERE email='nonsense'")


# =============================================================== shop owner
def test_tc18_order_steps_cannot_be_skipped(shop):
    _, data = place(shop)
    oid = order_of(data)["order_id"]
    admin_login(shop)
    post(shop, f"/admin/orders/{oid}/mark_delivered")
    assert order_of(data)["order_status"] == "pending_payment"
    post(shop, f"/admin/orders/{oid}/mark_paid", method="upi")
    post(shop, f"/admin/orders/{oid}/cancel")                                                    # paid: no cancel
    assert order_of(data)["order_status"] == "paid"
    post(shop, f"/admin/orders/{oid}/mark_shipped", courier="DTDC")
    post(shop, f"/admin/orders/{oid}/mark_delivered")
    assert order_of(data)["order_status"] == "delivered" and order_of(data)["delivered_at"]


def test_tc19_admin_pages_are_closed_to_customers(shop):
    signup(shop, "chetan")
    for page in ("dashboard", "orders", "products", "users", "messages", "payments", "reviews"):
        assert shop.get(f"/admin/{page}").headers["Location"] == "/admin", page
    post(shop, "/admin/products", product_id=1, price="1", stock=1, is_active=1)
    assert str(db_one("SELECT price FROM products WHERE product_id=1")["price"]) == "499.00"


def test_tc20_price_change_shows_in_shop(shop):
    admin_login(shop)
    post(shop, "/admin/products", product_id=1, price="555", stock=9, is_active=1)
    assert "₹555" in shop.get("/product/1").text
    shop.get("/admin/logout")
    assert shop.get("/admin/orders").status_code == 302


# =============================================================== fixed bugs (found 25 Dec 2026): keep them fixed
def test_bug1_signup_must_not_open_a_guests_orders(shop):
    _, data = place(shop, customer={"name": "Guest G", "email": "guest@mail.test", "phone": "98450 22222"})
    signup(shop, "stranger", email="guest@mail.test")                    # never proved the email is theirs
    assert data["order_id"] not in shop.get("/account/orders").text


def test_bug2_cancelled_order_must_not_say_paid(shop):
    _, data = place(shop)
    order = order_of(data)
    admin_login(shop)
    post(shop, f"/admin/orders/{order['order_id']}/cancel")
    assert "Payment received" not in shop.get(f"/pay/{order['pay_token']}").text


def test_bug3_payment_after_cancel_is_recorded(shop, phonepe_on):  # noqa: F811
    order = _pp_order(shop)
    oid = order["order_id"]
    post(shop, f"/pay/{order['pay_token']}/phonepe")
    admin_login(shop)
    post(shop, f"/admin/orders/{oid}/cancel")
    shop.get(f"/pay/{order['pay_token']}/phonepe/return")                 # customer had the PhonePe page open
    row = db_one("SELECT payment_ref, customer_payment_ref FROM orders WHERE order_id=%s", (oid,))
    assert row["payment_ref"] or row["customer_payment_ref"] or db_one("SELECT 1 FROM payments WHERE order_id=%s", (oid,))


def test_bug4_last_bottle_is_sold_once(shop, monkeypatch):
    import orders
    db_exec("UPDATE products SET stock=1 WHERE product_id=2")
    both_checked, real_find = threading.Barrier(2), orders._find_or_create_customer

    def wait_for_the_other(*args):                                       # both pass the stock check first
        try:
            both_checked.wait(timeout=3)
        except threading.BrokenBarrierError:
            pass                                                         # fixed code makes one of them wait
        return real_find(*args)
    monkeypatch.setattr(orders, "_find_or_create_customer", wait_for_the_other)
    sold = []

    def buy(phone):
        body = order_payload(customer={"phone": phone}, items=[{"product_id": 2, "qty": 1}])
        try:
            sold.append(orders.create_order(body)["order_code"])
        except Exception:                                                # refused: that is what we want for one
            pass
    threads = [threading.Thread(target=buy, args=(p,)) for p in ("98450 33331", "98450 33332")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(sold) == 1


@pytest.mark.parametrize("username, password", [("ಚೈತನ್ಯ", "whatever1"), ("someone", "pässword1")])
def test_bug5_sign_in_with_any_language(shop, username, password):
    assert login(shop, username, password).status_code == 200


def test_bug6_one_review_per_customer_and_product(shop):
    signup(shop, "spammer")
    for _ in range(3):
        post(shop, "/add_review", product_id=1, rating=5, comment="again")
    n = db_one("SELECT COUNT(*) n FROM reviews r JOIN customers c USING (customer_id) WHERE c.username='spammer'")["n"]
    db_exec("DELETE FROM reviews WHERE comment='again'")
    assert n == 1


@pytest.mark.parametrize("case", ["long username", "price NaN", "quote not an object"])
def test_bug7_bad_input_is_refused_politely(shop, case):
    if case == "long username":
        code = signup(shop, "u" * 150, email="long@mail.test").status_code
    elif case == "price NaN":
        admin_login(shop)
        code = shop.post("/api/admin/products/1", json={"price": "NaN", "stock": 5}, headers=H).status_code
    else:
        code = shop.post("/checkout/quote", json=[1]).status_code
    assert code < 500
