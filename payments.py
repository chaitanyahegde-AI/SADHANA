"""Payment providers. No Razorpay.

India        -> PhonePe Payment Gateway when PHONEPE_* is set: UPI / cards, confirmed automatically
                (webhook + status check). Always also: UPI intent link + QR to your UPI ID, which
                you confirm on the admin page (the backup when PhonePe isn't set up).
International -> Stripe Checkout (confirmed by /webhook/stripe) or
                PayPal Orders v2 (confirmed when we capture on return), chosen by INTL_PROVIDER.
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


# ------------------------------------------------------------------ Stripe
def stripe_checkout_url(order, success_url, cancel_url):
    if not config.STRIPE_SECRET_KEY:
        raise PaymentError("STRIPE_SECRET_KEY is not configured")
    import stripe
    stripe.api_key = config.STRIPE_SECRET_KEY
    metadata = {"order_id": str(order["order_id"]), "order_code": order["order_code"]}
    session = stripe.checkout.Session.create(
        mode="payment",
        line_items=[{
            "quantity": 1,
            "price_data": {
                "currency": order["currency"].lower(),
                "unit_amount": to_minor_units(order["total"]),
                "product_data": {"name": f"{config.STORE_NAME} order {order['order_code']}"},
            },
        }],
        client_reference_id=str(order["order_id"]),
        metadata=metadata,
        payment_intent_data={"metadata": metadata},
        success_url=success_url,
        cancel_url=cancel_url,
    )
    return session.id, session.url


# ------------------------------------------------------------------ PayPal
def _paypal_token():
    if not (config.PAYPAL_CLIENT_ID and config.PAYPAL_SECRET):
        raise PaymentError("PAYPAL_CLIENT_ID / PAYPAL_SECRET are not configured")
    resp = requests.post(f"{config.PAYPAL_API_BASE}/v1/oauth2/token",
                         auth=(config.PAYPAL_CLIENT_ID, config.PAYPAL_SECRET),
                         data={"grant_type": "client_credentials"}, timeout=15)
    if not resp.ok:
        raise PaymentError(f"PayPal auth failed: HTTP {resp.status_code}")
    return resp.json()["access_token"]


def paypal_checkout_url(order, return_url, cancel_url):
    token = _paypal_token()
    body = {
        "intent": "CAPTURE",
        "purchase_units": [{
            "reference_id": order["order_code"],
            "custom_id": str(order["order_id"]),
            "description": f"{config.STORE_NAME} order {order['order_code']}",
            "amount": {"currency_code": order["currency"], "value": f"{Decimal(order['total']):.2f}"},
        }],
        "payment_source": {"paypal": {"experience_context": {
            "brand_name": config.STORE_NAME, "user_action": "PAY_NOW",
            "shipping_preference": "NO_SHIPPING",
            "return_url": return_url, "cancel_url": cancel_url,
        }}},
    }
    resp = requests.post(f"{config.PAYPAL_API_BASE}/v2/checkout/orders", json=body, timeout=15,
                         headers={"Authorization": f"Bearer {token}"})
    if not resp.ok:
        raise PaymentError(f"PayPal create order failed: HTTP {resp.status_code} {resp.text[:300]}")
    data = resp.json()
    link = next((l["href"] for l in data.get("links", []) if l.get("rel") in ("payer-action", "approve")), None)
    if not link:
        raise PaymentError("PayPal returned no approval link")
    return data["id"], link


def paypal_capture(paypal_order_id):
    """Returns (capture_id, amount_str, currency) when COMPLETED, else raises PaymentError."""
    token = _paypal_token()
    resp = requests.post(f"{config.PAYPAL_API_BASE}/v2/checkout/orders/{paypal_order_id}/capture",
                         timeout=20, headers={"Authorization": f"Bearer {token}",
                                              "Content-Type": "application/json"})
    data = resp.json() if resp.content else {}
    if not resp.ok and not any(d.get("issue") == "ORDER_ALREADY_CAPTURED" for d in data.get("details", [])):
        raise PaymentError(f"PayPal capture failed: HTTP {resp.status_code} {resp.text[:300]}")
    if data.get("status") != "COMPLETED":
        raise PaymentError(f"PayPal order status is {data.get('status')}")
    capture = data["purchase_units"][0]["payments"]["captures"][0]
    return capture["id"], capture["amount"]["value"], capture["amount"]["currency_code"]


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
