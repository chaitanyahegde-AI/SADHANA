"""Payment providers. No Razorpay.

India        -> UPI intent link + QR (money lands directly in your UPI ID;
                you confirm it on the admin page, which posts the receipt in the order's messages).
International -> Stripe Checkout (confirmed by /webhook/stripe) or
                PayPal Orders v2 (confirmed when we capture on return), chosen by INTL_PROVIDER.
"""
import logging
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
