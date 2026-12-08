"""One-click setup + start (called by START_SADHANA.bat / start.sh).

First run : asks ONLY for your MySQL password, writes .env (everything else is
            generated), creates the database + tables, adds sample products,
            runs the full test suite, then starts the store in your browser.
Later runs: checks the database is up to date and starts the store.

    python setup_sadhana.py           setup (if needed) + start
    python setup_sadhana.py --test    run the test suite only
    python setup_sadhana.py --no-run  setup only, don't start the server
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

SAMPLE_PRODUCTS = [
    ("Wild Forest Honey 500g", "Raw, unprocessed honey from the forests of the Western Ghats.", "499.00", "/static/mainhon.jpeg", 650),
    ("Ondu Hejje Honey 250g", "Small-batch honey, gently strained.", "299.00", "/static/onduhejje.jpeg", 350),
    ("Ondu Betta Honey 500g", "Hill honey with a rich floral taste.", "449.00", "/static/ondubetta.jpeg", 650),
    ("Ardha Betta Honey 250g", "Light, everyday honey.", "249.00", "/static/ardhabetta.jpeg", 350),
]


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


def create_env():
    say("First-time setup")
    say("----------------")
    say("Type your MySQL password (the one you use for the 'root' user in MySQL Workbench).")
    say("Just press Enter if your MySQL root user has no password.")
    password = input("MySQL password: ").strip()

    generated = {
        "FLASK_SECRET_KEY": secrets.token_hex(32),
        "PUBLIC_BASE_URL": "http://localhost:5000",
        "ADMIN_PASSWORD": secrets.token_urlsafe(9),
        "DB_PASSWORD": password,
        "WA_VERIFY_TOKEN": secrets.token_urlsafe(16),
        # Filled in later by you (see the notes in .env); empty = safe defaults.
        "OWNER_NUMBER": "",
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


def seed_products(cur):
    cur.execute("SELECT COUNT(*) FROM products")
    if cur.fetchone()[0]:
        return 0
    cur.executemany(
        "INSERT INTO products (product_name, description, price, image, weight_grams) VALUES (%s, %s, %s, %s, %s)",
        SAMPLE_PRODUCTS)
    return len(SAMPLE_PRODUCTS)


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
    cur = conn.cursor()
    added = seed_products(cur)
    conn.commit()
    cur.execute("SELECT COUNT(*) FROM products")
    products = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM orders")
    orders = cur.fetchone()[0]
    cur.close()
    conn.close()
    if added:
        say(f"Added {added} sample products (edit names/prices in the products table).")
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
def start_server():
    import config
    from app import app

    url = f"http://localhost:{config.PORT}"
    say("")
    say("=" * 60)
    say(f"  Sadhana Honey is running:  {url}/products")
    say(f"  Admin page:                {url}/admin")
    say(f"  Admin login:               {config.ADMIN_USERNAME} / {config.ADMIN_PASSWORD}")
    if config.WA_DRY_RUN:
        say("  WhatsApp: TEST MODE - messages are printed here, not sent.")
        say("            Fill WA_TOKEN, WA_PHONE_ID, OWNER_NUMBER in .env to send for real.")
    else:
        say(f"  WhatsApp: LIVE - owner alerts go to {config.OWNER_NUMBER or '(OWNER_NUMBER not set!)'}")
    if not config.UPI_VPA:
        say("  UPI: set UPI_VPA in .env to show the UPI pay button / QR.")
    say("  Close this window (or press Ctrl+C) to stop the store.")
    say("=" * 60)
    if not os.environ.get("SADHANA_NO_BROWSER"):
        threading.Timer(1.5, lambda: webbrowser.open(f"{url}/products")).start()
    app.run(host="127.0.0.1", port=config.PORT, debug=False)


def main():
    args = set(sys.argv[1:])
    os.chdir(HERE)
    first_time = not os.path.exists(ENV_PATH)
    if first_time:
        create_env()
    setup_database()

    if "--test" in args or first_time:
        ok = run_tests()
        if "--test" in args:
            sys.exit(0 if ok else 1)

    if "--no-run" not in args:
        start_server()


if __name__ == "__main__":
    main()
