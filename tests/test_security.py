"""Security tests: each one is a way in that must stay closed. Same separate test database as the others."""
import os
import subprocess
import sys

import pytest

from test_functional import (H, PASSWORD, admin_login, app_client, config, database, db_exec, db_one,  # noqa: F401
                             fake_api, login, offline, order_of, place, post, shop, signup)

import notify
import orders


def google(monkeypatch, shop, email, verified=True):  # noqa: F811
    """Come back from Google signed in with this email."""
    import app as app_module
    monkeypatch.setattr(app_module.oauth.google, "authorize_access_token",
                        lambda: {"userinfo": {"email": email, "email_verified": verified, "name": "Real Owner"}})
    return shop.get("/authorize/google")


# =============================================================== accounts
def test_guest_order_never_joins_a_strangers_account(shop):
    """A stranger puts somebody's phone number on their profile, then waits for that person to order."""
    signup(shop, "lurker")
    post(shop, "/account/profile", name="Lurker", phone="98450 77777")
    shop.get("/logout")
    for email in ("", "lurker@mail.test"):
        _, data = place(shop, customer={"name": "Victim", "phone": "98450 77777", "email": email})
        login(shop, "lurker")
        assert data["order_id"] not in shop.get("/account/orders").text
        shop.get("/logout")
    assert order_of(data)["contact_email"] == "lurker@mail.test"       # updates still reach the typed address
    assert db_one("SELECT name FROM customers WHERE username='lurker'")["name"] == "Lurker"


def test_guest_orders_with_the_same_phone_stay_apart_by_email(shop, monkeypatch):
    place(shop, customer={"phone": "98450 88888", "email": "trap@mail.test"})
    _, data = place(shop, customer={"phone": "98450 88888", "email": ""})
    google(monkeypatch, shop, "trap@mail.test")
    assert data["order_id"] not in shop.get("/account/orders").text


def test_google_must_confirm_the_email_and_drops_a_strangers_password(shop, monkeypatch):
    signup(shop, "squatter", email="owner@mail.test")                  # signed up with someone else's email
    stranger = shop.get_cookie("session").value
    shop.get("/logout")
    assert "/login" in google(monkeypatch, shop, "owner@mail.test", verified=False).headers["Location"]
    assert "/dashboard" in google(monkeypatch, shop, "owner@mail.test").headers["Location"]
    assert shop.get("/dashboard").status_code == 200
    shop.get("/logout")
    assert login(shop, "squatter").status_code == 200                  # the stranger's password is refused
    shop.set_cookie("session", stranger)
    assert shop.get("/dashboard").status_code == 302                   # and so is their old session


def test_new_password_signs_out_other_devices(shop):
    signup(shop, "devika")
    old = shop.get_cookie("session").value
    post(shop, "/account/profile", name="Devika", current_password=PASSWORD, new_password="another-pass-1")
    assert shop.get("/dashboard").status_code == 200                   # this device stays signed in
    shop.set_cookie("session", old)
    assert shop.get("/dashboard").status_code == 302


def test_username_cannot_look_like_an_email(shop):
    assert "without spaces or @" in signup(shop, "someone@else.test", email="mine@mail.test").text


def test_new_admin_password_ends_old_admin_sessions(shop, monkeypatch):
    admin_login(shop)
    assert shop.get("/admin/orders").status_code == 200
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "changed-pw")
    assert shop.get("/admin/orders").status_code == 302


# =============================================================== requests from other websites
@pytest.mark.parametrize("target", ["https://evil.test/", "//evil.test", "/\\evil.test", "/\t/evil.test"])
def test_no_redirect_to_other_sites(shop, target):
    signup(shop, "nila") if not db_one("SELECT 1 FROM customers WHERE username='nila'") else None
    shop.get("/logout")
    r = shop.post("/login", query_string={"next": target}, data={"csrf": "csrf-ok", "username": "nila", "password": PASSWORD})
    assert r.headers["Location"] == "/dashboard"
    r = post(shop, "/cart/add", product_id=1, qty=1, next=target)
    assert r.headers["Location"] == "/cart"


def test_forms_need_the_token_even_in_a_new_session(app_client):  # noqa: F811
    assert app_client.post("/cart/add", data={"product_id": 1}).status_code == 400
    assert app_client.post("/api/cart/update", json={"product_id": 1, "qty": 1}).status_code == 400


def test_other_sites_cannot_trigger_click_links(shop):
    post(shop, "/cart/add", product_id=1, qty=1)
    for url in ("/remove_from_cart/0", "/buy_now/2/1", "/logout"):
        assert shop.get(url, headers={"Sec-Fetch-Site": "cross-site"}).headers["Location"] == "/"
    assert shop.get("/api/cart").get_json()["count"] == 1


# =============================================================== browser and server
def test_security_headers(shop):
    res = shop.get("/")
    csp = res.headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in csp and "script-src 'self';" in csp        # no inline scripts
    assert res.headers["X-Content-Type-Options"] == "nosniff" and res.headers["X-Frame-Options"] == "DENY"
    _, data = place(shop)
    page = shop.get(f"/track/{order_of(data)['pay_token']}")
    assert page.headers["Cache-Control"] == "no-store" and "noindex" in page.headers["X-Robots-Tag"]
    cookie = next(c for c in shop.get("/cart").headers.getlist("Set-Cookie") + page.headers.getlist("Set-Cookie")
                  + shop.get("/logout").headers.getlist("Set-Cookie") + post(shop, "/cart/add", product_id=1).headers.getlist("Set-Cookie"))
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie


@pytest.mark.parametrize("url", ["https://169.254.169.254/latest", "https://localhost/x", "https://fcm.googleapis.com.evil.test/x",
                                 "https://fcm.googleapis.com:8443/x", "https://a@fcm.googleapis.com/x", "http://fcm.googleapis.com/x"])
def test_server_only_calls_real_notification_services(url):
    assert not notify.push_host_ok(url)


def test_real_notification_services_are_accepted():
    for host in ("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com", "sin.notify.windows.com"):
        assert notify.push_host_ok(f"https://{host}/abc")


@pytest.mark.parametrize("url, body", [
    ("/checkout", [1]), ("/checkout", {"customer": [1], "items": {}}), ("/checkout/quote", {"items": [{"product_id": 1e999}]}),
    ("/checkout/quote", {"items": [{"product_id": 1, "qty": 1}], "country": 5, "delivery": [1]}),
    ("/api/cart/update", [1]), ("/api/cart/add", "x")])
def test_odd_json_is_refused_politely(shop, url, body):
    assert shop.post(url, json=body, headers=H).status_code < 500


def test_huge_requests_are_refused(shop):
    assert shop.post("/checkout", data=b"x" * 400_000, content_type="application/json").status_code in (400, 413)


def test_shop_will_not_go_online_with_the_default_key():
    env = {**os.environ, "PUBLIC_BASE_URL": "https://shop.test", "FLASK_SECRET_KEY": "dev-only-change-me"}
    run = subprocess.run([sys.executable, "-c", "import config"], env=env, capture_output=True, text=True,
                         cwd=os.path.dirname(os.path.abspath(orders.__file__)))
    assert run.returncode != 0 and "FLASK_SECRET_KEY" in run.stderr
