"""Unit tests: one small function at a time. No database, no internet, runs in about a second.

    python -m pytest -q tests/test_unit.py

Tests marked "known bug" describe the CORRECT behaviour of something that is broken today.
They show as "xfailed". When you fix the bug, pytest reports XPASS(strict): delete the marker then.
"""
import hashlib
import os
import sys
from datetime import date, datetime
from decimal import Decimal

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["DB_NAME"] = os.environ.get("TEST_DB_NAME", "sadhana_test")   # never the real shop

pytest.importorskip("messages", reason="these tests need the latest Sadhana version: run git pull first")

import app as shop  # noqa: E402
import catalog  # noqa: E402
import config  # noqa: E402
import messages  # noqa: E402
import notify  # noqa: E402
import orders  # noqa: E402
import payments  # noqa: E402
import pricing  # noqa: E402

D = Decimal


def known_bug(reason, raises=AssertionError):
    return pytest.mark.xfail(strict=True, raises=raises, reason="known bug: " + reason)


@pytest.fixture(autouse=True)
def fixed_settings(monkeypatch):
    """Same settings on every computer, and any database use is an error."""
    for name, value in {"DOMESTIC_SHIPPING_INR": D(150), "FREE_SHIPPING_ABOVE_INR": D(1499),
                        "EXPRESS_SHIPPING_INR": D(250), "DOMESTIC_GST_RATE": D("0.05"),
                        "INTERNATIONAL_ENABLED": False, "UPI_VPA": "sadhana@okhdfcbank",
                        "UPI_PAYEE_NAME": "Sadhana Honey", "ADMIN_USERNAME": "admin",
                        "ADMIN_PASSWORD": "admin-pw"}.items():
        monkeypatch.setattr(config, name, value)

    def no_db():
        raise RuntimeError("a unit test tried to use the database")
    for module in (shop, catalog, messages, notify, orders):
        monkeypatch.setattr(module, "get_db", no_db)


class FakeCursor:
    """Stands in for MySQL in pricing.quote(): answers with the product rows it was given."""

    def __init__(self, *products):
        self.products = products

    def execute(self, sql, params=()):
        assert "FROM products" in sql

    def fetchall(self):
        return list(self.products)


HONEY = (1, "Wild Honey", D("499.00"), 650, 10)      # id, name, price, grams, stock
KOKUM = (2, "Kokum Syrup", D("249.50"), 950, 3)


def quote(*items, products=(HONEY, KOKUM), **kw):
    wanted = {pid for pid, _ in items}
    cur = FakeCursor(*[p for p in products if p[0] in wanted])
    return pricing.quote(cur, [{"product_id": p, "qty": q} for p, q in items], **kw)


# =============================================================== money
@pytest.mark.parametrize("value, expected", [("10.005", "10.01"), ("10.004", "10.00"), ("7", "7.00")])
def test_money_rounds_half_up(value, expected):
    assert str(pricing.money(value)) == expected


@pytest.mark.parametrize("n, expected", [
    (0, "0"), (999, "999"), (1000, "1,000"), (99999, "99,999"), (100000, "1,00,000"), (12345678, "1,23,45,678")])
def test_indian_digit_grouping(n, expected):
    assert pricing.indian_digits(n) == expected


@pytest.mark.parametrize("amount, currency, expected", [
    ("499", "INR", "₹499"), ("1511.85", "INR", "₹1,511.85"), ("100000", "INR", "₹1,00,000"),
    ("1234.5", "USD", "$1,234.50")])
def test_format_money(amount, currency, expected):
    assert pricing.format_money(amount, currency) == expected


# =============================================================== cart rules
def test_same_product_twice_is_merged():
    assert pricing.normalise_items([{"product_id": 1, "qty": 2}, {"product_id": "1", "qty": "3"}]) == {1: 5}


@pytest.mark.parametrize("items, message", [
    ([], "empty"), (None, "empty"), ("abc", "empty"),
    ([{"product_id": 1, "qty": 0}], "Quantity"), ([{"product_id": 1, "qty": -1}], "Quantity"),
    ([{"product_id": 1, "qty": 51}], "Quantity"),
    ([{"product_id": 1, "qty": 30}, {"product_id": 1, "qty": 30}], "Quantity"),
    ([{"product_id": "x", "qty": 1}], "Invalid"), (["x"], "Invalid"),
    ([{"product_id": n, "qty": 1} for n in range(31)], "Too many")])
def test_bad_cart_is_refused(items, message):
    with pytest.raises(pricing.QuoteError, match=message):
        pricing.normalise_items(items)


def test_quote_adds_shipping_and_gst():
    q = quote((1, 1))
    assert (q["subtotal"], q["shipping"], q["tax"], q["total"]) == (D("499.00"), D(150), D("24.95"), D("673.95"))
    assert q["currency"] == "INR" and q["weight_grams"] == 650


def test_quote_with_two_products():
    q = quote((1, 1), (2, 2))
    assert q["subtotal"] == D("998.00") and q["total"] == D("1197.90")     # 998 + 150 + 49.90


@pytest.mark.parametrize("price, shipping", [("1498.99", D(150)), ("1499.00", D(0)), ("1499.01", D(0))])
def test_free_shipping_starts_exactly_at_the_limit(price, shipping):
    assert quote((9, 1), products=[(9, "Pack", D(price), 500, 5)])["shipping"] == shipping


def test_express_is_never_free_and_unknown_option_means_standard():
    pack = [(9, "Pack", D("3000"), 500, 5)]
    assert quote((9, 1), products=pack, delivery="express")["shipping"] == D(250)
    assert quote((9, 1), products=pack, delivery="teleport")["delivery"] == "standard"


def test_stock_limits():
    assert quote((2, 3))["lines"][0]["qty"] == 3                             # the last three can be bought
    with pytest.raises(pricing.QuoteError, match="Only 3 left"):
        quote((2, 4))
    with pytest.raises(pricing.QuoteError, match="out of stock"):
        quote((3, 1), products=[(3, "Comb", D(649), 500, 0)])
    with pytest.raises(pricing.QuoteError, match="no longer available"):
        quote((77, 1))


def test_india_always_pays_in_rupees_and_foreign_orders_are_off():
    assert pricing.currency_for_country("IN", "USD") == "INR"
    with pytest.raises(pricing.QuoteError, match="only within India"):
        pricing.shipping_fee_inr(None, "US", 500)


# =============================================================== customer details
@pytest.mark.parametrize("dial, number", [
    ("+91", "98450 12345"), ("+91", "098450-12345"), ("", "+91 98450 12345"), ("+1", "+919845012345")])
def test_phone_formats_become_one(dial, number):
    assert orders.normalize_phone(dial, number) == "+919845012345"


@pytest.mark.parametrize("number", ["", None, "12", "abcdefghij", "0000000000", "98450123456789"])
def test_bad_phone_is_refused(number):
    with pytest.raises(orders.OrderError, match="valid phone"):
        orders.normalize_phone("+91", number)


GOOD = {"name": " Asha   Rao ", "dial_code": "+91", "phone": "9845012345", "email": "asha@gmail.com",
        "address": "12 MG Road", "city": "Bengaluru", "state": "Karnataka", "postal_code": "560038", "country": "in"}


def test_customer_details_are_cleaned():
    c = orders.validate_customer(GOOD)
    assert c["name"] == "Asha Rao" and c["country"] == "IN"
    assert c["full_address"] == "12 MG Road, Bengaluru, Karnataka 560038, India"
    assert orders.validate_customer({**GOOD, "email": ""})["email"] is None


@pytest.mark.parametrize("field, value, message", [
    ("name", "A", "name"), ("email", "asha@", "email"), ("address", "12", "address"),
    ("city", "", "city"), ("postal_code", "5", "PIN"), ("country", "ZZ", "country")])
def test_bad_customer_details_are_refused(field, value, message):
    with pytest.raises(orders.OrderError, match=message):
        orders.validate_customer({**GOOD, field: value})


def test_items_text():
    assert orders.items_text([{"product_name": "Honey", "quantity": 2}, {"product_name": "Kokum", "quantity": 1}]) \
        == "Honey x2, Kokum x1"


# =============================================================== payments
ORDER = {"order_code": "SAD1042", "total": D("1511.85")}


def test_upi_link(monkeypatch):
    link = payments.upi_link(ORDER)
    assert link.startswith("upi://pay?") and "pa=sadhana%40okhdfcbank" in link
    assert "am=1511.85" in link and "cu=INR" in link and "tr=SAD1042" in link and "pn=Sadhana%20Honey" in link
    monkeypatch.setattr(config, "UPI_VPA", "")
    with pytest.raises(payments.PaymentError):
        payments.upi_link(ORDER)


def test_rupees_to_paise():
    assert payments.to_minor_units("1511.85") == 151185 and payments.to_minor_units(D("0.29")) == 29


def test_phonepe_order_ids():
    mid = payments.phonepe_merchant_order_id(ORDER)
    assert payments.order_code_from_merchant_id(mid) == "SAD1042"
    for bad in ("SAD1042", "", None, "SAD-1042-x"):
        assert payments.order_code_from_merchant_id(bad) is None


def test_phonepe_webhook_password(monkeypatch):
    monkeypatch.setattr(config, "PHONEPE_WEBHOOK_USER", "u")
    monkeypatch.setattr(config, "PHONEPE_WEBHOOK_PASSWORD", "p")
    good = hashlib.sha256(b"u:p").hexdigest()
    assert payments.phonepe_webhook_ok(good) and payments.phonepe_webhook_ok("SHA256 " + good.upper())
    assert not payments.phonepe_webhook_ok("") and not payments.phonepe_webhook_ok(None)
    monkeypatch.setattr(config, "PHONEPE_WEBHOOK_USER", "")
    assert not payments.phonepe_webhook_ok(good)                             # not set up: refuse everything


@pytest.mark.parametrize("upi_id, ok", [
    ("ravi@okaxis", True), ("ravi.k-1@ybl", True), ("9845012345@paytm", True),
    ("ravi", False), ("ravi@", False), ("@ybl", False), ("ra vi@ybl", False), ("ravi@gmail.com", False)])
def test_upi_id_format(upi_id, ok):
    assert bool(shop.UPI_ID_RE.match(upi_id)) is ok


# =============================================================== delivery dates by PIN code
MONDAY = date(2026, 12, 21)


@pytest.mark.parametrize("pin, zone", [("560038", "Karnataka"), ("600020", "South India"), ("682016", "South India"),
                                       ("110001", "Rest of India"), ("795001", "North-East")])
def test_delivery_zone(pin, zone):
    assert catalog.delivery_estimate(pin, MONDAY)["zone"] == zone


@pytest.mark.parametrize("pin", ["", None, "56003", "5600388", "012345", "56003a"])
def test_bad_pin(pin):
    assert catalog.delivery_estimate(pin, MONDAY)["ok"] is False


def test_sundays_are_skipped():
    friday = date(2026, 12, 25)                                              # +2 working days = Mon 28, +3 = Tue 29
    e = catalog.delivery_estimate("560038", friday)
    assert e["from"] == "Mon, 28 Dec" and e["to"] == "Tue, 29 Dec"


def test_assam_is_north_east():
    assert catalog.delivery_estimate("781001", MONDAY)["zone"] == "North-East"


# =============================================================== product cards
def product(**kw):
    return catalog._decorate({"product_id": 7, "product_name": "Betta Honey, 500 ml", "price": "400", **kw})


def test_product_discount_and_defaults():
    p = product(mrp="500")
    assert p["discount_pct"] == 20 and p["size_label"] == "500ml" and p["slug"] == "7"
    assert product(mrp="300")["mrp"] is None                                 # old price below the new one: not shown
    assert product()["image"] == "products/7.jpg"


@pytest.mark.parametrize("stock, in_stock, low", [(0, False, False), (1, True, True), (10, True, True), (11, True, False)])
def test_stock_flags(stock, in_stock, low):
    p = product(stock=stock)
    assert (p["in_stock"], p["low_stock"]) == (in_stock, low)


# =============================================================== app helpers
def test_template_filters():
    assert shop.inr_filter(None) == "₹0" and shop.inr_filter("junk") == "₹0"
    assert shop.status_label("pending_payment") == "Pending payment"
    assert shop.dt_filter(datetime(2026, 12, 5)) == "5 Dec 2026" and shop.dt_filter(None) == ""


def test_rate_limit_resets_after_the_window(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(shop.time, "time", lambda: now[0])
    shop._rate_hits.pop("unit", None)
    assert [shop.rate_limited("unit", 2, 60) for _ in range(3)] == [False, False, True]
    now[0] += 61
    assert shop.rate_limited("unit", 2, 60) is False


@pytest.mark.parametrize("target", [None, "", "https://evil.com", "//evil.com"])
def test_login_never_redirects_to_another_site(target):
    with shop.app.test_request_context():
        assert shop._safe_next(target) == "/dashboard"
        assert shop._safe_next("/account/orders") == "/account/orders"


def test_admin_password_check(monkeypatch):
    assert shop.admin_credentials_ok(" ADMIN ", "admin-pw")
    assert not shop.admin_credentials_ok("admin", "ADMIN-PW") and not shop.admin_credentials_ok(None, None)
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "")
    assert not shop.admin_credentials_ok("admin", "")                        # no password set: login is off


def test_empty_or_unknown_messages_are_not_saved():
    assert messages.post(1, "store", "   ") is None and messages.post(1, "hacker", "hi") is None
