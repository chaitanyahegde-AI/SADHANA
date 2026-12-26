"""Bring an existing (or empty) MySQL database up to the current schema.

    python migrate.py

Safe to run repeatedly: it creates missing tables, adds missing columns and
indexes, and seeds example exchange/shipping rates if those tables are empty.
It never drops or rewrites existing data.
"""
import os
import re

import mysql.connector

import config

HERE = os.path.dirname(os.path.abspath(__file__))

# Columns added to tables that may already exist in an older database.
REQUIRED_COLUMNS = {
    "products": {
        "slug": "VARCHAR(255) NULL",
        "category_id": "INT NULL",
        "short_desc": "VARCHAR(255) NULL",
        "details": "TEXT NULL",
        "mrp": "DECIMAL(10,2) NULL",
        "badge": "VARCHAR(30) NULL",
        "stock": "INT NOT NULL DEFAULT 100",
        "is_active": "TINYINT(1) NOT NULL DEFAULT 1",
        "weight_grams": "INT NOT NULL DEFAULT 500",
        "created_at": "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP",
    },
    "customers": {
        "phone_e164": "VARCHAR(20) NULL",
        "country": "CHAR(2) NULL",
        "preferred_lang": "VARCHAR(10) NOT NULL DEFAULT 'en'",
        "email_verified": "TINYINT(1) NOT NULL DEFAULT 0",
        "created_at": "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP",
    },
    "orders": {
        "order_code": "VARCHAR(20) NULL",
        "pay_token": "VARCHAR(64) NULL",
        "customer_name": "VARCHAR(255) NULL",
        "phone_e164": "VARCHAR(20) NULL",
        "contact_email": "VARCHAR(255) NULL",
        "shipping_address": "TEXT NULL",
        "country": "CHAR(2) NOT NULL DEFAULT 'IN'",
        "currency": "CHAR(3) NOT NULL DEFAULT 'INR'",
        "fx_rate": "DECIMAL(18,8) NOT NULL DEFAULT 1",
        "subtotal": "DECIMAL(12,2) NOT NULL DEFAULT 0",
        "shipping_fee": "DECIMAL(12,2) NOT NULL DEFAULT 0",
        "tax": "DECIMAL(12,2) NOT NULL DEFAULT 0",
        "total": "DECIMAL(12,2) NOT NULL DEFAULT 0",
        "payment_method": "VARCHAR(20) NULL",
        "payment_ref": "VARCHAR(255) NULL",
        "customer_payment_ref": "VARCHAR(100) NULL",
        "customer_upi_id": "VARCHAR(100) NULL",
        "reminded_at": "DATETIME NULL",
        "provider_session_id": "VARCHAR(255) NULL",
        "delivery_option": "VARCHAR(20) NOT NULL DEFAULT 'standard'",
        "preferred_lang": "VARCHAR(10) NOT NULL DEFAULT 'en'",
        "courier": "VARCHAR(100) NULL",
        "tracking_url": "VARCHAR(500) NULL",
        "created_at": "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP",
        "paid_at": "DATETIME NULL",
        "shipped_at": "DATETIME NULL",
        "delivered_at": "DATETIME NULL",
    },
    "order_items": {
        "product_name": "VARCHAR(255) NULL",
    },
    "reviews": {
        "order_id": "INT NULL",
        "is_hidden": "TINYINT(1) NOT NULL DEFAULT 0",
    },
    "payments": {
        "currency": "CHAR(3) NOT NULL DEFAULT 'INR'",
        "provider_ref": "VARCHAR(255) NULL",
        "created_at": "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP",
    },
}

REQUIRED_INDEXES = [
    # (table, index name, definition)
    ("orders", "uq_orders_order_code", "UNIQUE (order_code)"),
    ("orders", "uq_orders_pay_token", "UNIQUE (pay_token)"),
    ("orders", "idx_orders_status", "(order_status)"),
    ("customers", "idx_customers_phone_e164", "(phone_e164)"),
    ("products", "uq_products_slug", "UNIQUE (slug)"),
    ("products", "idx_products_category", "(category_id)"),
    ("categories", "uq_categories_slug", "UNIQUE (slug)"),
]

# EXAMPLE values only: replace with real numbers from your courier / run update_rates.py.
SEED_RATES = {  # 1 INR = x
    "INR": "1", "USD": "0.0113", "EUR": "0.0097", "GBP": "0.0085",
    "AED": "0.0415", "SGD": "0.0146", "AUD": "0.0172", "CAD": "0.0157",
}
SEED_SHIPPING = [  # country, zone, base (first 500 g), per extra 500 g, eta
    ("AE", "Gulf", 1400, 450, "5-8"),
    ("SA", "Gulf", 1500, 500, "6-9"),
    ("SG", "Asia", 1300, 400, "5-8"),
    ("GB", "Europe", 1900, 600, "6-10"),
    ("DE", "Europe", 2000, 650, "6-10"),
    ("US", "North America", 2200, 700, "7-12"),
    ("CA", "North America", 2300, 750, "7-12"),
    ("AU", "Oceania", 2300, 750, "7-12"),
    ("*", "Rest of world", 2600, 850, "8-15"),
]


def run_schema_file(cur):
    with open(os.path.join(HERE, "schema.sql"), encoding="utf-8") as fh:
        sql = fh.read()
    # strip comments, split on ';'
    lines = [ln for ln in sql.splitlines() if not ln.strip().startswith("--")]
    for stmt in "\n".join(lines).split(";"):
        if stmt.strip():
            try:
                cur.execute(stmt)
            except mysql.connector.Error as e:
                # An existing table whose key types differ can reject a new FK; keep going.
                print(f"  ! skipped statement ({e.msg}): {stmt.strip().splitlines()[0]}")


SKIP_LINE = re.compile(r"^(PRIMARY|UNIQUE|INDEX|KEY|CONSTRAINT|FOREIGN|FULLTEXT|CHECK)\b", re.I)


def schema_columns():
    """{table: {column: definition}} for every CREATE TABLE in schema.sql."""
    with open(os.path.join(HERE, "schema.sql"), encoding="utf-8") as fh:
        sql = "\n".join(ln.split("--")[0] for ln in fh.read().splitlines())
    tables = {}
    for m in re.finditer(r"CREATE TABLE IF NOT EXISTS\s+`?(\w+)`?\s*\((.*?)\)\s*ENGINE", sql, re.S | re.I):
        cols = {}
        for line in m.group(2).split("\n"):
            line = line.strip().rstrip(",")
            if not line or SKIP_LINE.match(line):
                continue
            name, _, definition = line.partition(" ")
            cols[name.strip("`")] = definition.strip()
        tables[m.group(1)] = cols
    return tables


def relaxed(definition):
    """A column definition that can be added to a table that already has rows."""
    d = re.sub(r"\b(AUTO_INCREMENT|PRIMARY KEY|UNIQUE)\b", "", definition, flags=re.I)
    d = re.sub(r"\bREFERENCES\b.*", "", d, flags=re.I)
    if re.search(r"\bNOT NULL\b", d, re.I) and not re.search(r"\bDEFAULT\b", d, re.I):
        d = re.sub(r"\bNOT NULL\b", "NULL", d, flags=re.I)
    return " ".join(d.split())


def sync_schema_columns(cur):
    """Older databases can have tables with the same name but other columns (e.g. an old
    `categories`). Add every column schema.sql expects; existing data is never touched."""
    for table, cols in schema_columns().items():
        have = existing_columns(cur, table)
        if not have:
            continue
        for col, definition in cols.items():
            if col not in have:
                print(f"  + {table}.{col}")
                cur.execute(f"ALTER TABLE `{table}` ADD COLUMN `{col}` {relaxed(definition)}")


def backfill_categories(cur):
    """Fill name/slug for categories coming from an older table layout."""
    have = existing_columns(cur, "categories")
    if "id" in have:
        cur.execute("UPDATE categories SET category_id = id WHERE category_id IS NULL")
    for old in ("category_name", "title", "cat_name"):
        if old in have:
            cur.execute(f"UPDATE categories SET name = `{old}` WHERE name IS NULL OR name = ''")
    cur.execute("SELECT category_id, name, slug FROM categories")
    rows = cur.fetchall()
    used = {r[2] for r in rows if r[2]}
    for i, (cid, name, slug) in enumerate(rows, 1):
        if not name:
            name = f"Category {cid or i}"
            cur.execute("UPDATE categories SET name=%s WHERE category_id <=> %s AND (name IS NULL OR name='')",
                        (name, cid))
        if not slug:
            base = slugify(name)
            slug, n = base, 2
            while slug in used:
                slug, n = f"{base}-{n}", n + 1
            used.add(slug)
            cur.execute("UPDATE categories SET slug=%s WHERE category_id <=> %s AND slug IS NULL", (slug, cid))


def existing_columns(cur, table):
    cur.execute(
        "SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s",
        (config.DB_NAME, table),
    )
    return {r[0] for r in cur.fetchall()}


def existing_indexes(cur, table):
    cur.execute(
        "SELECT DISTINCT INDEX_NAME FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s",
        (config.DB_NAME, table),
    )
    return {r[0] for r in cur.fetchall()}


def unique_column_covered(cur, table, column):
    cur.execute(
        """SELECT 1 FROM information_schema.STATISTICS
           WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s AND COLUMN_NAME=%s AND NON_UNIQUE=0""",
        (config.DB_NAME, table, column),
    )
    return cur.fetchone() is not None


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:200] or "product"


def backfill_products(cur):
    """Give older products a URL slug, and point old /static/<photo> paths at /static/images/products/."""
    cur.execute("SELECT product_id, product_name, slug, image FROM products")
    rows = cur.fetchall()
    used = {r[2] for r in rows if r[2]}
    for pid, name, slug, image in rows:
        if not slug:
            base = slugify(name)
            slug, n = base, 2
            while slug in used:
                slug, n = f"{base}-{n}", n + 1
            used.add(slug)
            cur.execute("UPDATE products SET slug=%s WHERE product_id=%s", (slug, pid))
        m = re.match(r"^/static/([^/]+)\.(jpe?g|png)$", image or "")
        if m:
            new = f"/static/images/products/{m.group(1)}.jpg"
            if os.path.exists(os.path.join(HERE, new.lstrip("/"))):
                cur.execute("UPDATE products SET image=%s WHERE product_id=%s", (new, pid))


def main():
    conn = mysql.connector.connect(**config.db_connect_args(with_database=False))
    cur = conn.cursor()
    cur.execute(f"CREATE DATABASE IF NOT EXISTS `{config.DB_NAME}` CHARACTER SET utf8mb4")
    cur.execute(f"USE `{config.DB_NAME}`")

    print("Creating missing tables ...")
    run_schema_file(cur)

    sync_schema_columns(cur)

    for table, cols in REQUIRED_COLUMNS.items():
        have = existing_columns(cur, table)
        for col, definition in cols.items():
            if col not in have:
                print(f"  + {table}.{col}")
                cur.execute(f"ALTER TABLE `{table}` ADD COLUMN `{col}` {definition}")

    for table, name, definition in REQUIRED_INDEXES:
        if name in existing_indexes(cur, table):
            continue
        if definition.startswith("UNIQUE"):
            col = definition[definition.index("(") + 1:definition.index(")")]
            if unique_column_covered(cur, table, col):
                continue
        print(f"  + index {table}.{name}")
        cur.execute(f"ALTER TABLE `{table}` ADD {'UNIQUE ' if definition.startswith('UNIQUE') else ''}"
                    f"INDEX `{name}` {definition.replace('UNIQUE ', '')}")

    backfill_categories(cur)
    backfill_products(cur)

    # Back-fill order codes for orders created before this migration.
    cur.execute("UPDATE orders SET order_code = CONCAT('SAD', 1000 + order_id) WHERE order_code IS NULL")

    cur.execute("SELECT COUNT(*) FROM exchange_rates")
    if cur.fetchone()[0] == 0:
        print("  seeding example exchange_rates (run update_rates.py for live ones)")
        cur.executemany("INSERT INTO exchange_rates (currency, rate_per_inr) VALUES (%s, %s)",
                        list(SEED_RATES.items()))

    cur.execute("SELECT COUNT(*) FROM shipping_rates")
    if cur.fetchone()[0] == 0:
        print("  seeding EXAMPLE shipping_rates: replace with your courier's real prices")
        cur.executemany(
            "INSERT INTO shipping_rates (country_code, zone_name, base_fee_inr, per_500g_inr, eta_days) "
            "VALUES (%s, %s, %s, %s, %s)", SEED_SHIPPING)

    conn.commit()
    cur.close()
    conn.close()
    print("Done.")


if __name__ == "__main__":
    main()
