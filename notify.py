"""Tell a customer there is something new on their order page.

* Browser / phone notifications (Web Push): the customer taps "Notify me" on their order page.
  Needs VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY in .env (START_SADHANA.bat creates them) and the
  site on https (or localhost).
* Email: if the customer gave an email and SMTP_* is filled in .env.

Sending happens in a background thread and never breaks the request; failures are only logged.
"""
import base64
import json
import logging
import smtplib
import threading
from email.message import EmailMessage
from urllib.parse import urlsplit

import config
from db import get_db

log = logging.getLogger("sadhana.notify")
ASYNC = True   # tests switch this off so they can check what was sent


def push_enabled():
    return bool(config.VAPID_PUBLIC_KEY and config.VAPID_PRIVATE_KEY)


def email_enabled():
    return bool(config.SMTP_HOST and config.SMTP_FROM)


# The browsers' own notification services. Our server calls this address, so nothing else is accepted.
PUSH_HOSTS = ("fcm.googleapis.com", "push.services.mozilla.com", "push.apple.com", "notify.windows.com")


def push_host_ok(endpoint):
    try:
        url = urlsplit(endpoint)
        host, port = (url.hostname or "").lower(), url.port
    except ValueError:
        return False
    return (url.scheme == "https" and port in (None, 443) and not url.username
            and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS))


def save_subscription(order_id, sub):
    """sub = the browser's PushSubscription JSON: {endpoint, keys: {p256dh, auth}}."""
    sub = sub if isinstance(sub, dict) else {}
    endpoint = str(sub.get("endpoint") or "")[:600]
    keys = sub.get("keys") if isinstance(sub.get("keys"), dict) else {}
    if not push_host_ok(endpoint) or not keys.get("p256dh") or not keys.get("auth"):
        return False
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM push_subscriptions WHERE order_id=%s AND endpoint=%s", (order_id, endpoint))
        cur.execute("INSERT INTO push_subscriptions (order_id, endpoint, p256dh, auth) VALUES (%s, %s, %s, %s)",
                    (order_id, endpoint, str(keys["p256dh"])[:200], str(keys["auth"])[:100]))
        conn.commit()
        return True
    finally:
        cur.close()
        conn.close()


def has_subscription(order_id):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("SELECT COUNT(*) FROM push_subscriptions WHERE order_id=%s", (order_id,))
        return cur.fetchone()[0] > 0
    finally:
        cur.close()
        conn.close()


def _order_contact(order_id):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("""SELECT o.order_id, o.order_code, o.pay_token, o.customer_name,
                              COALESCE(o.contact_email, c.email) AS email
                       FROM orders o LEFT JOIN customers c ON c.customer_id = o.customer_id
                       WHERE o.order_id=%s""", (order_id,))
        order = cur.fetchone()
        if order:
            cur.execute("SELECT id, endpoint, p256dh, auth FROM push_subscriptions WHERE order_id=%s", (order_id,))
            order["subs"] = cur.fetchall()
        return order
    finally:
        cur.close()
        conn.close()


def order_link(order):
    return f"{config.PUBLIC_BASE_URL.rstrip('/')}/track/{order['pay_token']}#messages"


def _send_push(order, title, body):
    if not push_enabled() or not order["subs"]:
        return 0
    from pywebpush import WebPushException, webpush
    payload = json.dumps({"title": title, "body": body[:180], "url": f"/track/{order['pay_token']}#messages",
                          "tag": f"order-{order['order_id']}"})
    sent, dead = 0, []
    for s in order["subs"]:
        try:
            webpush({"endpoint": s["endpoint"], "keys": {"p256dh": s["p256dh"], "auth": s["auth"]}}, payload,
                    vapid_private_key=config.VAPID_PRIVATE_KEY,
                    vapid_claims={"sub": config.VAPID_SUBJECT}, ttl=86400)
            sent += 1
        except WebPushException as e:
            status = getattr(e.response, "status_code", None)
            if status in (404, 410):           # the customer turned notifications off / uninstalled
                dead.append(s["id"])
            else:
                log.warning("push to order %s failed: %s", order["order_code"], e)
        except Exception:
            log.exception("push to order %s failed", order["order_code"])
    if dead:
        conn = get_db()
        cur = conn.cursor()
        cur.execute(f"DELETE FROM push_subscriptions WHERE id IN ({','.join(['%s'] * len(dead))})", dead)
        conn.commit()
        cur.close()
        conn.close()
    return sent


def _send_email(order, title, body):
    if not email_enabled() or not order.get("email"):
        return False
    msg = EmailMessage()
    msg["Subject"] = title
    msg["From"] = config.SMTP_FROM
    msg["To"] = order["email"]
    first = (order.get("customer_name") or "there").split(" ")[0]
    msg.set_content(f"Hi {first},\n\n{body}\n\nSee your order and reply here:\n{order_link(order)}\n\n"
                    f"{config.STORE_NAME}")
    try:
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as smtp:
            smtp.starttls()
            if config.SMTP_USER:
                smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
            smtp.send_message(msg)
        return True
    except Exception:
        log.exception("email to order %s failed", order["order_code"])
        return False


def _deliver(order_id, body):
    order = _order_contact(order_id)
    if not order:
        return {"push": 0, "email": False}
    title = f"{config.STORE_NAME}: update on order {order['order_code']}"
    return {"push": _send_push(order, title, body), "email": _send_email(order, title, body)}


def customer(order_id, body):
    """Notify the customer about a new message on their order. Returns the result when not async."""
    if not (push_enabled() or email_enabled()):
        return None
    if ASYNC:
        threading.Thread(target=_deliver, args=(order_id, body), daemon=True).start()
        return None
    return _deliver(order_id, body)


def new_vapid_keys():
    """(public, private) for .env, both base64url. Used by setup_sadhana.py."""
    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid01
    v = Vapid01()
    v.generate_keys()
    raw = v.private_key.private_numbers().private_value.to_bytes(32, "big")
    pub = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    return b64(pub), b64(raw)
