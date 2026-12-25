"""Payment providers. No Razorpay.

India        -> PhonePe Payment Gateway when PHONEPE_* is set: UPI / cards, confirmed automatically
                (webhook + status check). Always also: UPI intent link + QR to your UPI ID, which
                you confirm on the admin page (the backup when PhonePe isn't set up).
No card-only or international provider for now: the shop sells within India.
"""
import hashlib
import hmac
import logging
import re
import threading
import time
from decimal import Decimal
from urllib.parse import quote, urlencode

import requests

import config

log = logging.getLogger("sadhana.payments")


class PaymentError(RuntimeError):
    pass


def to_minor_units(amount):
    """All supported currencies have 2 decimal places."""
    return int((Decimal(amount) * 100).to_integral_value())


# ------------------------------------------------------------------ UPI (India)
def upi_link(order):
    if not config.UPI_VPA:
        raise PaymentError("UPI_VPA is not configured")
    params = {
        "pa": config.UPI_VPA,
        "pn": config.UPI_PAYEE_NAME,
        "am": f"{Decimal(order['total']):.2f}",
        "cu": "INR",
        "tn": f"Order {order['order_code']}",
        "tr": order["order_code"],
    }
    return "upi://pay?" + urlencode(params, quote_via=quote)


def upi_qr_svg(link):
    try:
        import qrcode
        import qrcode.image.svg
    except ImportError:
        return None
    img = qrcode.make(link, image_factory=qrcode.image.svg.SvgPathImage, box_size=8)
    return img.to_string(encoding="unicode")


# ------------------------------------------------------------------ PhonePe Payment Gateway (Standard Checkout v2)
_pp_token = {"value": None, "refresh_at": 0}
_pp_lock = threading.Lock()


def phonepe_enabled():
    return bool(config.PHONEPE_CLIENT_ID and config.PHONEPE_CLIENT_SECRET)


def _phonepe_auth():
    """'O-Bearer <token>', cached until half its lifetime has passed (as PhonePe's own SDK does)."""
    with _pp_lock:
        if _pp_token["value"] and time.time() < _pp_token["refresh_at"]:
            return _pp_token["value"]
        resp = requests.post(f"{config.PHONEPE_OAUTH_BASE}/v1/oauth/token", timeout=15,
                             headers={"Accept": "application/json"},
                             data={"client_id": config.PHONEPE_CLIENT_ID,
                                   "client_secret": config.PHONEPE_CLIENT_SECRET,
                                   "client_version": str(config.PHONEPE_CLIENT_VERSION),
                                   "grant_type": "client_credentials"})
        if not resp.ok:
            raise PaymentError(f"PhonePe login failed: HTTP {resp.status_code} {resp.text[:200]}")
        d = resp.json()
        now = int(time.time())
        issued, expires = int(d.get("issued_at") or now), int(d.get("expires_at") or now + 600)
        _pp_token["value"] = f"{d.get('token_type') or 'O-Bearer'} {d['access_token']}"
        _pp_token["refresh_at"] = issued + (expires - issued) // 2
        return _pp_token["value"]


def _phonepe_headers():
    return {"Content-Type": "application/json", "Authorization": _phonepe_auth()}


def phonepe_merchant_order_id(order):
    """Unique per attempt (PhonePe needs a new id for each try); starts with our order code."""
    return f"{order['order_code']}-{int(time.time())}"[:63]


def order_code_from_merchant_id(merchant_order_id):
    m = re.match(r"^([A-Za-z0-9]+)-\d+$", merchant_order_id or "")
    return m.group(1) if m else None


def phonepe_checkout_url(order, merchant_order_id, redirect_url):
    """Create a PhonePe checkout and return the page to send the customer to."""
    body = {
        "merchantOrderId": merchant_order_id,
        "amount": to_minor_units(order["total"]),          # paise
        "expireAfter": 1200,                                # seconds
        "metaInfo": {"udf1": order["order_code"]},
        "paymentFlow": {"type": "PG_CHECKOUT",
                        "message": f"{config.STORE_NAME} order {order['order_code']}",
                        "merchantUrls": {"redirectUrl": redirect_url}},
    }
    resp = requests.post(f"{config.PHONEPE_API_BASE}/checkout/v2/pay", json=body, timeout=20,
                         headers=_phonepe_headers())
    if not resp.ok:
        raise PaymentError(f"PhonePe pay failed: HTTP {resp.status_code} {resp.text[:300]}")
    url = resp.json().get("redirectUrl")
    if not url:
        raise PaymentError("PhonePe returned no checkout page")
    return url


def phonepe_status(merchant_order_id):
    """{'state': COMPLETED|FAILED|PENDING, 'amount': paise, 'txn': id, 'utr': ..., 'vpa': ...}"""
    resp = requests.get(f"{config.PHONEPE_API_BASE}/checkout/v2/order/{quote(merchant_order_id, safe='')}/status",
                        params={"details": "false"}, timeout=20, headers=_phonepe_headers())
    if not resp.ok:
        raise PaymentError(f"PhonePe status failed: HTTP {resp.status_code} {resp.text[:300]}")
    d = resp.json()
    done = [p for p in d.get("paymentDetails") or [] if p.get("state") == "COMPLETED"]
    last = (done or d.get("paymentDetails") or [{}])[-1]
    rail = last.get("rail") or {}
    return {"state": d.get("state"), "amount": d.get("amount"), "txn": last.get("transactionId"),
            "mode": last.get("paymentMode"), "utr": rail.get("utr"), "vpa": rail.get("vpa")}


def phonepe_webhook_ok(authorization):
    """PhonePe sends Authorization: SHA256(username:password) as hex."""
    if not (config.PHONEPE_WEBHOOK_USER and config.PHONEPE_WEBHOOK_PASSWORD):
        return False
    want = hashlib.sha256(f"{config.PHONEPE_WEBHOOK_USER}:{config.PHONEPE_WEBHOOK_PASSWORD}".encode()).hexdigest()
    got = (authorization or "").strip()
    if got.lower().startswith("sha256 "):
        got = got[7:].strip()
    return hmac.compare_digest(got.lower(), want)
