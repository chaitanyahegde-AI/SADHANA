"""Server-side pricing: the ONLY place order totals are computed.

The browser sends product ids + quantities; prices always come from the DB.
products.price is in INR. For international orders the amount is converted
with the exchange_rates table and stored on the order in the customer's currency.
"""
import math
from decimal import Decimal, ROUND_HALF_UP

import config

TWO_PLACES = Decimal("0.01")

SYMBOLS = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£", "AUD": "A$", "CAD": "C$",
           "SGD": "S$", "AED": "AED "}

EUROZONE = {"AT", "BE", "CY", "DE", "EE", "ES", "FI", "FR", "GR", "HR", "IE", "IT", "LT",
            "LU", "LV", "MT", "NL", "PT", "SI", "SK"}
COUNTRY_CURRENCY = {"IN": "INR", "US": "USD", "GB": "GBP", "AE": "AED", "SG": "SGD",
                    "AU": "AUD", "CA": "CAD", **{c: "EUR" for c in EUROZONE}}

# Shown in the checkout country dropdown (ISO code, name, dial code).
COUNTRIES = [
    ("IN", "India", "+91"), ("AE", "United Arab Emirates", "+971"), ("US", "United States", "+1"),
    ("GB", "United Kingdom", "+44"), ("CA", "Canada", "+1"), ("AU", "Australia", "+61"),
    ("SG", "Singapore", "+65"), ("SA", "Saudi Arabia", "+966"), ("QA", "Qatar", "+974"),
    ("KW", "Kuwait", "+965"), ("OM", "Oman", "+968"), ("BH", "Bahrain", "+973"),
    ("DE", "Germany", "+49"), ("FR", "France", "+33"), ("NL", "Netherlands", "+31"),
    ("IE", "Ireland", "+353"), ("MY", "Malaysia", "+60"),
    # Not listed on purpose: New Zealand (honey imports from India are prohibited).
    # Check every new country's food-import rules before adding it here.
]

MAX_LINES = 30
MAX_QTY = 50


class QuoteError(ValueError):
    pass


def money(value):
    return Decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def indian_digits(n):
    """1234567 -> '12,34,567' (lakh/crore grouping)."""
    s = str(abs(int(n)))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups + [tail])
    return ("-" if n < 0 else "") + s


def format_money(amount, currency):
    amount = money(amount)
    if currency == "INR":
        rupees = int(amount)
        paise = int((amount - rupees) * 100)
        return f"₹{indian_digits(rupees)}" + (f".{paise:02d}" if paise else "")
    symbol = SYMBOLS.get(currency, currency + " ")
    return f"{symbol}{amount:,.2f}"


def get_rate(cur, currency):
    if currency == config.BASE_CURRENCY:
        return Decimal(1)
    cur.execute("SELECT rate_per_inr FROM exchange_rates WHERE currency=%s", (currency,))
    row = cur.fetchone()
    if not row:
        raise QuoteError(f"No exchange rate configured for {currency}")
    return Decimal(row[0] if not isinstance(row, dict) else row["rate_per_inr"])


def currency_for_country(country, preferred=None):
    """India always pays in INR (UPI). Elsewhere: the currency the shopper picked,
    else the country's own currency if we support it, else USD."""
    if country == config.HOME_COUNTRY:
        return "INR"
    supported = set(config.SUPPORTED_CURRENCIES) - {"INR"}
    if preferred in supported:
        return preferred
    local = COUNTRY_CURRENCY.get(country)
    return local if local in supported else config.INTL_FALLBACK_CURRENCY


def display_currency_for_country(country):
    local = COUNTRY_CURRENCY.get(country or "", config.INTL_FALLBACK_CURRENCY)
    return local if local in config.SUPPORTED_CURRENCIES else config.INTL_FALLBACK_CURRENCY


DELIVERY_OPTIONS = {
    # option: (label, eta days)
    "standard": ("Standard delivery", "3-6"),
    "express": ("Express delivery", "1-3"),
}


def shipping_fee_inr(cur, country, weight_grams, subtotal_inr=Decimal(0), delivery="standard"):
    """Returns (fee_in_inr, eta_text). Raises QuoteError if we don't ship there."""
    if country == config.HOME_COUNTRY:
        if delivery == "express":
            return config.EXPRESS_SHIPPING_INR, DELIVERY_OPTIONS["express"][1]
        free = subtotal_inr >= config.FREE_SHIPPING_ABOVE_INR
        return (Decimal(0) if free else config.DOMESTIC_SHIPPING_INR), DELIVERY_OPTIONS["standard"][1]
    if not config.INTERNATIONAL_ENABLED:
        raise QuoteError("Sorry, we currently ship only within India.")
    cur.execute(
        "SELECT country_code, base_fee_inr, per_500g_inr, eta_days, enabled FROM shipping_rates "
        "WHERE country_code IN (%s, '*') ORDER BY country_code = '*'", (country,))
    row = cur.fetchone()
    cur.fetchall()
    if isinstance(row, dict):
        row = (row["country_code"], row["base_fee_inr"], row["per_500g_inr"], row["eta_days"], row["enabled"])
    if not row or not row[4]:
        raise QuoteError("Sorry, we don't ship to this country yet.")
    extra_blocks = max(0, math.ceil(weight_grams / 500) - 1)
    return Decimal(row[1]) + Decimal(row[2]) * extra_blocks, row[3]


def normalise_items(items):
    if not isinstance(items, list) or not items:
        raise QuoteError("Your cart is empty.")
    merged = {}
    for it in items:
        try:
            pid = int(it.get("product_id"))
            qty = int(it.get("qty", it.get("quantity", 1)))
        except (TypeError, ValueError, AttributeError, OverflowError):
            raise QuoteError("Invalid cart item.")
        if qty < 1 or qty > MAX_QTY:
            raise QuoteError(f"Quantity must be between 1 and {MAX_QTY}.")
        merged[pid] = merged.get(pid, 0) + qty
    if len(merged) > MAX_LINES:
        raise QuoteError("Too many different items in one order.")
    if any(q > MAX_QTY for q in merged.values()):
        raise QuoteError(f"Quantity must be between 1 and {MAX_QTY}.")
    return merged


def quote(cur, items, country="IN", preferred_currency=None, delivery="standard"):
    """cur: a plain (tuple) cursor. Returns a dict with lines and totals in the order currency."""
    country = str(country or config.HOME_COUNTRY).upper()
    preferred_currency, delivery = str(preferred_currency or "") or None, str(delivery or "standard")
    merged = normalise_items(items)

    placeholders = ",".join(["%s"] * len(merged))
    cur.execute(
        f"SELECT product_id, product_name, price, COALESCE(weight_grams, 500), COALESCE(stock, 100) "
        f"FROM products WHERE product_id IN ({placeholders}) AND COALESCE(is_active, 1) = 1", tuple(merged))
    rows = {r[0]: r for r in cur.fetchall()}
    missing = [pid for pid in merged if pid not in rows]
    if missing:
        raise QuoteError("Some items in your cart are no longer available.")
    for pid, qty in merged.items():
        name, stock = rows[pid][1], int(rows[pid][4])
        if stock <= 0:
            raise QuoteError(f"{name} is out of stock. Please remove it from your cart.")
        if qty > stock:
            raise QuoteError(f"Only {stock} left of {name}. Please reduce the quantity.")
    delivery = delivery if delivery in DELIVERY_OPTIONS and country == config.HOME_COUNTRY else "standard"

    currency = currency_for_country(country, preferred_currency)
    rate = get_rate(cur, currency)

    lines, subtotal, weight, subtotal_inr = [], Decimal(0), 0, Decimal(0)
    for pid, qty in merged.items():
        _, name, price_inr, grams, _stock = rows[pid]
        subtotal_inr += Decimal(price_inr) * qty
        unit = money(Decimal(price_inr) * rate)
        line_total = unit * qty
        subtotal += line_total
        weight += int(grams) * qty
        lines.append({"product_id": pid, "name": name, "qty": qty,
                      "unit_price": unit, "line_total": line_total})

    ship_inr, eta = shipping_fee_inr(cur, country, weight, subtotal_inr, delivery)
    shipping = money(ship_inr * rate)
    # Domestic: GST. Exports are zero-rated (ship under LUT); destination duties are the buyer's.
    tax = money(subtotal * config.DOMESTIC_GST_RATE) if country == config.HOME_COUNTRY else Decimal("0.00")
    total = subtotal + shipping + tax

    return {
        "country": country, "currency": currency, "fx_rate": rate, "delivery": delivery,
        "lines": lines, "weight_grams": weight, "eta_days": eta,
        "subtotal": money(subtotal), "shipping": shipping, "tax": tax, "total": money(total),
    }


def quote_to_json(q):
    fmt = lambda v: format_money(v, q["currency"])  # noqa: E731
    return {
        "currency": q["currency"], "country": q["country"], "eta_days": q["eta_days"],
        "delivery": q["delivery"], "free_shipping_above": format_money(config.FREE_SHIPPING_ABOVE_INR, "INR"),
        "shipping_is_free": q["shipping"] == 0,
        "lines": [{"product_id": ln["product_id"], "name": ln["name"], "qty": ln["qty"],
                   "unit_price": fmt(ln["unit_price"]), "line_total": fmt(ln["line_total"])}
                  for ln in q["lines"]],
        "subtotal": fmt(q["subtotal"]), "shipping": fmt(q["shipping"]),
        "tax": fmt(q["tax"]), "total": fmt(q["total"]),
    }
