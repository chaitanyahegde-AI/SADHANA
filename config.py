"""Central configuration. Every secret comes from the environment (or a local
.env file that is NOT committed). Nothing in here is ever sent to the browser.
"""
import os
from decimal import Decimal

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:  # python-dotenv is optional in production
    pass


def _bool(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


# ---------------------------------------------------------------- Flask / site
SECRET_KEY = os.environ.get("FLASK_SECRET_KEY", "dev-only-change-me")
# Public https URL of the site, used to build "Pay Now" / tracking links.
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "http://localhost:5000").rstrip("/")
STORE_NAME = os.environ.get("STORE_NAME", "Sadhana Honey")
PORT = int(os.environ.get("PORT", "5000"))

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")  # empty = admin login disabled

# ---------------------------------------------------------------- MySQL
DB_HOST = os.environ.get("DB_HOST", "localhost")
DB_PORT = int(os.environ.get("DB_PORT", "3306"))
DB_USER = os.environ.get("DB_USER", "root")
DB_PASSWORD = os.environ.get("DB_PASSWORD", "")
DB_NAME = os.environ.get("DB_NAME", "honey_business")

# ---------------------------------------------------------------- WhatsApp Cloud API
WA_TOKEN = os.environ.get("WA_TOKEN", "")
WA_PHONE_ID = os.environ.get("WA_PHONE_ID", "")
OWNER_NUMBER = os.environ.get("OWNER_NUMBER", "")          # E.164, e.g. +919876543210
WA_VERIFY_TOKEN = os.environ.get("WA_VERIFY_TOKEN", "")    # any random string you choose
WA_APP_SECRET = os.environ.get("WA_APP_SECRET", "")        # Meta app secret, for webhook signatures
WA_API_VERSION = os.environ.get("WA_API_VERSION", "v21.0")
WA_GRAPH_URL = os.environ.get("WA_GRAPH_URL", "https://graph.facebook.com").rstrip("/")
WA_DEFAULT_LANG = os.environ.get("WA_DEFAULT_LANG", "en")
# Languages you have approved translations for (Phase 3). Others fall back to default.
WA_TEMPLATE_LANGS = [x.strip() for x in os.environ.get("WA_TEMPLATE_LANGS", "en").split(",") if x.strip()]
# With no token configured, messages are logged instead of sent (handy for local dev).
WA_DRY_RUN = _bool("WA_DRY_RUN", default=not (WA_TOKEN and WA_PHONE_ID))

# ---------------------------------------------------------------- Payments
# India: UPI. Money goes straight to this UPI ID; you confirm it in the admin page.
UPI_VPA = os.environ.get("UPI_VPA", "")                      # e.g. sadhanahoney@okhdfcbank
UPI_PAYEE_NAME = os.environ.get("UPI_PAYEE_NAME", STORE_NAME)

# International: "stripe" or "paypal" (Stripe is invite-only for Indian businesses).
INTL_PROVIDER = os.environ.get("INTL_PROVIDER", "stripe").lower()
STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
PAYPAL_CLIENT_ID = os.environ.get("PAYPAL_CLIENT_ID", "")
PAYPAL_SECRET = os.environ.get("PAYPAL_SECRET", "")
PAYPAL_API_BASE = os.environ.get("PAYPAL_API_BASE", "https://api-m.sandbox.paypal.com").rstrip("/")

# ---------------------------------------------------------------- Pricing (Phase 3)
BASE_CURRENCY = "INR"                    # products.price is stored in INR
HOME_COUNTRY = "IN"
DOMESTIC_SHIPPING_INR = Decimal(os.environ.get("DOMESTIC_SHIPPING_INR", "150"))
FREE_SHIPPING_ABOVE_INR = Decimal(os.environ.get("FREE_SHIPPING_ABOVE_INR", "1499"))   # standard delivery free above this
EXPRESS_SHIPPING_INR = Decimal(os.environ.get("EXPRESS_SHIPPING_INR", "250"))
DOMESTIC_GST_RATE = Decimal(os.environ.get("DOMESTIC_GST_RATE", "0.05"))
# Currencies a customer can see/pay in. Rates live in the exchange_rates table.
SUPPORTED_CURRENCIES = [x.strip().upper() for x in
                        os.environ.get("SUPPORTED_CURRENCIES", "INR,USD,EUR,GBP,AED,SGD,AUD,CAD").split(",")]
INTL_FALLBACK_CURRENCY = "USD"
# Set to 0 to accept orders only from India.
INTERNATIONAL_ENABLED = _bool("INTERNATIONAL_ENABLED", True)

# Abuse protection for POST /checkout (each order costs a WhatsApp message).
CHECKOUT_RATE_LIMIT = int(os.environ.get("CHECKOUT_RATE_LIMIT", "5"))       # orders ...
CHECKOUT_RATE_WINDOW = int(os.environ.get("CHECKOUT_RATE_WINDOW", "600"))   # ... per N seconds per IP
