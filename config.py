"""Central configuration. Every secret comes from the environment (or a local
.env file that is NOT committed). Nothing in here is ever sent to the browser.
"""
import os
import secrets
from decimal import Decimal

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:  # python-dotenv is optional in production
    pass


def _bool(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


# ---------------------------------------------------------------- Flask / site
# Public https URL of the site, used to build "Pay Now" / tracking links.
# Your site's address. On Render it is filled in automatically (RENDER_EXTERNAL_URL).
PUBLIC_BASE_URL = (os.environ.get("PUBLIC_BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL")
                   or "http://localhost:5000").rstrip("/")
HTTPS = PUBLIC_BASE_URL.startswith("https://")
# Behind a host's proxy (Render, nginx) the visitor's address comes in a header. Believe it only there:
# anywhere else, a visitor could write their own and dodge the limits on sign-in attempts.
BEHIND_PROXY = _bool("BEHIND_PROXY", bool(os.environ.get("RENDER")) or HTTPS)
# Signs the login cookie. Online it must be set; on your computer a random one is fine.
SECRET_KEY = os.environ.get("FLASK_SECRET_KEY", "")
if not SECRET_KEY or SECRET_KEY == "dev-only-change-me":
    if HTTPS:
        raise RuntimeError("Set FLASK_SECRET_KEY (a long random text) before putting the shop online.")
    SECRET_KEY = secrets.token_urlsafe(32)
STORE_NAME = os.environ.get("STORE_NAME", "Sadhana Honey")
PORT = int(os.environ.get("PORT", "5000"))

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")  # empty = admin login disabled

# ---------------------------------------------------------------- MySQL
DB_HOST = os.environ.get("DB_HOST", "localhost")
DB_PORT = int(os.environ.get("DB_PORT", "3306"))
DB_USER = os.environ.get("DB_USER", "root")
DB_PASSWORD = os.environ.get("DB_PASSWORD", "")
DB_NAME = os.environ.get("DB_NAME", "sadhana_store")
# Secure (TLS) database connection: needed for cloud databases such as TiDB Cloud. Turns on by
# itself for *.tidbcloud.com hosts. DB_SSL_CA: certificate bundle (default: the one shipped with Python).
DB_SSL = _bool("DB_SSL", DB_HOST.endswith(".tidbcloud.com"))
DB_SSL_CA = os.environ.get("DB_SSL_CA", "")


def db_connect_args(with_database=True):
    """Keyword arguments for mysql.connector.connect(), the same everywhere."""
    args = {"host": DB_HOST, "port": DB_PORT, "user": DB_USER, "password": DB_PASSWORD,
            "charset": "utf8mb4", "collation": "utf8mb4_unicode_ci", "connection_timeout": 15}
    if with_database:
        args["database"] = DB_NAME
    if DB_SSL:
        ca = DB_SSL_CA
        if not ca:
            import certifi
            ca = certifi.where()
        args.update(ssl_ca=ca, ssl_verify_cert=True, ssl_verify_identity=True)
    return args

# ---------------------------------------------------------------- Customer notifications
# Phone/browser notifications when you post an update or reply (START_SADHANA.bat creates the keys).
VAPID_PUBLIC_KEY = os.environ.get("VAPID_PUBLIC_KEY", "")
VAPID_PRIVATE_KEY = os.environ.get("VAPID_PRIVATE_KEY", "")
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", "mailto:orders@example.com")   # your email, as mailto:...
# Optional email copy of each update (customers who gave an email). Gmail: smtp.gmail.com, 587, an App Password.
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
SMTP_FROM = os.environ.get("SMTP_FROM", "")

# ---------------------------------------------------------------- Payments
# India: UPI. Money goes straight to this UPI ID; you confirm it in the admin page.
UPI_VPA = os.environ.get("UPI_VPA", "")                      # e.g. sadhanahoney@okhdfcbank
UPI_PAYEE_NAME = os.environ.get("UPI_PAYEE_NAME", STORE_NAME)

# PhonePe Payment Gateway (India, automatic UPI confirmation). From PhonePe Business > Developer settings.
PHONEPE_CLIENT_ID = os.environ.get("PHONEPE_CLIENT_ID", "")
PHONEPE_CLIENT_SECRET = os.environ.get("PHONEPE_CLIENT_SECRET", "")
PHONEPE_CLIENT_VERSION = os.environ.get("PHONEPE_CLIENT_VERSION", "1")
PHONEPE_ENV = os.environ.get("PHONEPE_ENV", "sandbox").lower()          # sandbox | production
# The username + password you choose when adding the webhook in the PhonePe dashboard.
PHONEPE_WEBHOOK_USER = os.environ.get("PHONEPE_WEBHOOK_USER", "")
PHONEPE_WEBHOOK_PASSWORD = os.environ.get("PHONEPE_WEBHOOK_PASSWORD", "")
_PP = {"production": ("https://api.phonepe.com/apis/pg", "https://api.phonepe.com/apis/identity-manager"),
       "sandbox": ("https://api-preprod.phonepe.com/apis/pg-sandbox", "https://api-preprod.phonepe.com/apis/pg-sandbox")}
PHONEPE_API_BASE = os.environ.get("PHONEPE_API_BASE", _PP.get(PHONEPE_ENV, _PP["sandbox"])[0]).rstrip("/")
PHONEPE_OAUTH_BASE = os.environ.get("PHONEPE_OAUTH_BASE", _PP.get(PHONEPE_ENV, _PP["sandbox"])[1]).rstrip("/")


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
INTERNATIONAL_ENABLED = _bool("INTERNATIONAL_ENABLED", False)   # India only for now

# Abuse protection for POST /checkout.
CHECKOUT_RATE_LIMIT = int(os.environ.get("CHECKOUT_RATE_LIMIT", "5"))       # orders ...
CHECKOUT_RATE_WINDOW = int(os.environ.get("CHECKOUT_RATE_WINDOW", "600"))   # ... per N seconds per IP
