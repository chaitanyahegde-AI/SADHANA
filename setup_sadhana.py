"""One-click setup + start (called by START_SADHANA.bat / start.sh).

First run : asks ONLY for your MySQL password, writes .env (everything else is
            generated), creates the database + tables, adds sample products,
            runs the full test suite, then starts the store in your browser.
Later runs: checks the database is up to date and starts the store.

    python setup_sadhana.py           setup (if needed) + start
    python setup_sadhana.py --test    run the test suite only
    python setup_sadhana.py --no-run  setup only, don't start the server
    python setup_sadhana.py --remove-demo  delete the demo customers/orders/reviews
    python setup_sadhana.py --reset-admin  make a new admin password and show it
    python setup_sadhana.py --phone        also open the shop to phones on the same Wi-Fi (for testing the app)
"""
import os
import re
import secrets
import subprocess
import sys
import threading
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(HERE, ".env")
TEST_DB = "sadhana_test"



def say(msg=""):
    print(msg, flush=True)


# ------------------------------------------------------------------ .env
def read_env():
    values = {}
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as fh:
            for line in fh:
                m = re.match(r"^\s*([A-Z0-9_]+)\s*=(.*)$", line)
                if m:
                    values[m.group(1)] = m.group(2).strip()
    return values


def set_env_value(key, value):
    with open(ENV_PATH, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    for i, line in enumerate(lines):
        if re.match(rf"^\s*{key}\s*=", line):
            lines[i] = f"{key}={value}"
            break
    else:
        lines.append(f"{key}={value}")
    with open(ENV_PATH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    os.environ[key] = value


NEW_DB = "sadhana_store"
OLD_DB = "honey_business"


def switch_to_new_db():
    """Move an existing .env from the old honey_business database to a fresh sadhana_store one.
    The old database is not changed or deleted."""
    with open(ENV_PATH, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    names = [ln.split("=", 1)[1].strip() for ln in lines if ln.startswith("DB_NAME=")]
    if names and names[0] != OLD_DB:
        return
    lines = [ln for ln in lines if not ln.startswith("DB_NAME=")]
    out, placed = [], False
    for ln in lines:
        out.append(ln)
        if ln.startswith("DB_PASSWORD=") and not placed:
            out.append(f"DB_NAME={NEW_DB}")
            placed = True
    if not placed:
        out.append(f"DB_NAME={NEW_DB}")
    with open(ENV_PATH, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")
    os.environ["DB_NAME"] = NEW_DB
    say(f"Using a fresh database '{NEW_DB}'. Your old '{OLD_DB}' database is kept untouched.")


def create_env():
    say("First-time setup")
    say("----------------")
    say("Type your MySQL password (the one you use for the 'root' user in MySQL Workbench).")
    say("Just press Enter if your MySQL root user has no password.")
    password = input("MySQL password: ").strip()

    generated = {
        "FLASK_SECRET_KEY": secrets.token_hex(32),
        "PUBLIC_BASE_URL": "http://localhost:5000",
        "ADMIN_PASSWORD": easy_password(),
        "DB_PASSWORD": password,
        # Filled in later by you (see the notes in .env); empty = safe defaults.
        "UPI_VPA": "",
    }
    with open(os.path.join(HERE, ".env.example"), encoding="utf-8") as fh:
        template = fh.read().splitlines()
    out = []
    for line in template:
        m = re.match(r"^([A-Z0-9_]+)=", line)
        if m and m.group(1) in generated:
            line = f"{m.group(1)}={generated[m.group(1)]}"
        out.append(line)
    with open(ENV_PATH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(out) + "\n")
    for k, v in generated.items():
        os.environ[k] = v
    say(f"Saved your settings to {ENV_PATH}")
    return generated["ADMIN_PASSWORD"]


def drop_stripe_settings():
    """One-time: Stripe was removed and international selling is off for now. Older .env files
    still have the Stripe lines and INTERNATIONAL_ENABLED=1; tidy them once."""
    with open(ENV_PATH, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    old = ("STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET", "INTL_PROVIDER", "PAYPAL_CLIENT_ID", "PAYPAL_SECRET",
           "PAYPAL_API_BASE")
    if not any(re.match(rf"^\s*{k}\s*=", ln) for ln in lines for k in old):
        return
    lines = [ln for ln in lines if not any(re.match(rf"^\s*{k}\s*=", ln) for k in old)
             and "International payments: stripe" not in ln and "PayPal for customers outside India" not in ln
             and "api-m.sandbox.paypal.com" not in ln]
    lines = ["INTERNATIONAL_ENABLED=0" if re.match(r"^\s*INTERNATIONAL_ENABLED\s*=", ln) else ln for ln in lines]
    with open(ENV_PATH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    os.environ["INTERNATIONAL_ENABLED"] = "0"
    say("  Stripe and PayPal removed; the shop sells within India only (UPI).")


def ensure_push_keys():
    """Create the phone/browser notification keys once (older .env files don't have them)."""
    env = read_env()
    if env.get("VAPID_PUBLIC_KEY") and env.get("VAPID_PRIVATE_KEY"):
        return
    try:
        from notify import new_vapid_keys
        public, private = new_vapid_keys()
    except Exception as e:  # packages not installed yet: try again next start
        say(f"  (Notification keys not created yet: {e})")
        return
    set_env_value("VAPID_PUBLIC_KEY", public)
    set_env_value("VAPID_PRIVATE_KEY", private)
    say("  Created the keys for customer notifications.")


def easy_password():
    """Like hkdw-7rmx-p3ta: easy to read and type (no l/1/I or o/0 look-alikes)."""
    abc = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(abc) for _ in range(4)) for _ in range(3))


def reset_admin():
    """Write a new admin username/password into .env and show it."""
    with open(ENV_PATH, encoding="utf-8-sig") as fh:
        lines = fh.read().splitlines()
    new = {"ADMIN_USERNAME": "admin", "ADMIN_PASSWORD": easy_password()}
    for key, value in new.items():
        for i, line in enumerate(lines):
            if re.match(rf"^\s*{key}\s*=", line):
                lines[i] = f"{key}={value}"
                break
        else:
            lines.append(f"{key}={value}")
    with open(ENV_PATH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    say("")
    say("=" * 60)
    say("  New admin login (also saved in .env):")
    say(f"     Username:  {new['ADMIN_USERNAME']}")
    say(f"     Password:  {new['ADMIN_PASSWORD']}")
    say("  Start the shop again with START_SADHANA.bat, then open /admin")
    say("=" * 60)


# ------------------------------------------------------------------ database
def connect_mysql():
    """Connect to the MySQL server (no database selected). Re-asks the password if wrong."""
    import mysql.connector
    from mysql.connector import errorcode

    while True:
        env = read_env()
        try:
            return mysql.connector.connect(
                host=env.get("DB_HOST") or "localhost", port=int(env.get("DB_PORT") or 3306),
                user=env.get("DB_USER") or "root", password=env.get("DB_PASSWORD", ""),
                connection_timeout=10)
        except mysql.connector.Error as e:
            if e.errno == errorcode.ER_ACCESS_DENIED_ERROR:
                say("")
                say("MySQL said the password is wrong.")
                set_env_value("DB_PASSWORD", input("Type your MySQL password again: ").strip())
                continue
            say("")
            say("Could not reach MySQL: " + str(e))
            say("Make sure MySQL Server is installed and running:")
            say("  Windows: press Win+R, type services.msc, find 'MySQL80' and click Start.")
            say("  (Download MySQL Community Server from dev.mysql.com if it isn't installed.)")
            sys.exit(1)


def seed_products(conn):
    """Fill an empty shop with starter categories and products (no fake customers or orders)."""
    import seed_demo
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM products")
    empty = not cur.fetchone()[0]
    cur.close()
    if not empty:
        return 0
    seed_demo.seed(conn)
    return 1


def setup_database():
    conn = connect_mysql()
    conn.close()

    # Import only now, so config/migrate see the final .env values.
    import config
    import migrate
    say(f"Setting up database '{config.DB_NAME}' ...")
    migrate.main()

    from db import get_db
    conn = get_db()
    added = seed_products(conn)
    conn.commit()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM products")
    products = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM orders")
    orders = cur.fetchone()[0]
    cur.close()
    conn.close()
    if added:
        say("Added demo products, reviews and orders so the pages look alive.")
        say("Before launch, remove them with:  START_SADHANA.bat --remove-demo")
    say(f"Database OK: {products} products, {orders} orders.")


# ------------------------------------------------------------------ tests
def run_tests():
    env = read_env()
    say("")
    say(f"Running the end-to-end tests (uses a separate '{TEST_DB}' database; your shop data is not touched) ...")
    child_env = dict(os.environ)
    child_env.update({"DB_NAME": TEST_DB, "TEST_DB_NAME": TEST_DB,
                      "TEST_DB_PASSWORD": env.get("DB_PASSWORD", ""),
                      "DB_USER": env.get("DB_USER") or "root",
                      "DB_HOST": env.get("DB_HOST") or "localhost"})
    result = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"],
                            cwd=HERE, env=child_env)
    if result.returncode == 0:
        say("All tests passed.")
    else:
        say("Some tests FAILED, see above.")
    return result.returncode == 0


# ------------------------------------------------------------------ start
def lan_ip():
    """This computer's address on the home Wi-Fi, e.g. 192.168.1.5."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))   # no data is sent; this only picks the Wi-Fi network card
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def start_server(phone=False):
    import config
    from app import app

    url = f"http://localhost:{config.PORT}"
    say("")
    say("=" * 60)
    say(f"  Sadhana Honey is running:  {url}/")
    say(f"  Admin page:                {url}/admin")
    if config.ADMIN_PASSWORD:
        say(f"  Admin username:            {config.ADMIN_USERNAME}")
        say(f"  Admin password:            {config.ADMIN_PASSWORD}")
    else:
        say("  Admin login is OFF: run  START_SADHANA.bat --reset-admin  to make a password.")
    say("  Customer messages:         Admin page > Messages")
    if not config.UPI_VPA:
        say("  UPI: set UPI_VPA in .env to show the UPI pay button / QR.")
    if config.PHONEPE_CLIENT_ID and config.PHONEPE_CLIENT_SECRET:
        say(f"  PhonePe gateway:           ON ({config.PHONEPE_ENV}) - UPI payments confirm themselves")
    else:
        say("  PhonePe gateway:           off (fill PHONEPE_* in .env for automatic UPI confirmation)")
    if phone:
        ip = lan_ip()
        say("")
        say("  PHONE TEST MODE (same Wi-Fi only):")
        say(f"     On your phone open:  http://{ip}:{config.PORT}" if ip else "     Could not find this computer's Wi-Fi address.")
        say("     If Windows asks about the firewall, click Allow (Private networks).")
    say("  Close this window (or press Ctrl+C) to stop the store.")
    say("=" * 60)
    if not os.environ.get("SADHANA_NO_BROWSER"):
        threading.Timer(1.5, lambda: webbrowser.open(f"{url}/")).start()
    app.run(host="0.0.0.0" if phone else "127.0.0.1", port=config.PORT, debug=False)


def main():
    args = set(sys.argv[1:])
    os.chdir(HERE)
    first_time = not os.path.exists(ENV_PATH)
    if "--reset-admin" in args and not first_time:
        reset_admin()
        sys.exit(0)
    if first_time:
        create_env()
    else:
        switch_to_new_db()
        drop_stripe_settings()
    ensure_push_keys()
    setup_database()

    if "--remove-demo" in args:
        import seed_demo
        seed_demo.remove_demo()
        say("Demo customers, orders and reviews removed. Products are kept: edit them in Admin > Products.")
        sys.exit(0)

    if "--test" in args or first_time:
        ok = run_tests()
        if "--test" in args:
            sys.exit(0 if ok else 1)

    if "--no-run" not in args:
        start_server(phone="--phone" in args)


if __name__ == "__main__":
    main()
