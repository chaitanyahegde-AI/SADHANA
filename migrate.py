"""Bring an existing (or empty) MySQL database up to the current schema.

    python migrate.py

Safe to run repeatedly: it creates missing tables, adds missing columns and
indexes, and seeds example exchange/shipping rates if those tables are empty.
It never drops or rewrites existing data.
"""
import os

import mysql.connector

import config

HERE = os.path.dirname(os.path.abspath(__file__))

# Columns added to tables that may already exist in an older database.
REQUIRED_COLUMNS = {
    "products": {
        "weight_grams": "INT NOT NULL DEFAULT 500",
    },
    "customers": {
        "phone_e164": "VARCHAR(20) NULL",
        "country": "CHAR(2) NULL",
        "preferred_lang": "VARCHAR(10) NOT NULL DEFAULT 'en'",
        "wa_opt_in": "TINYINT(1) NOT NULL DEFAULT 0",
        "wa_opt_in_at": "DATETIME NULL",
        "created_at": "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP",
    },
    "orders": {
        "order_code": "VARCHAR(20) NULL",
        "pay_token": "VARCHAR(64) NULL",
        "customer_name": "VARCHAR(255) NULL",
        "phone_e164": "VARCHAR(20) NULL",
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
        "provider_session_id": "VARCHAR(255) NULL",
        "wa_consent": "TINYINT(1) NOT NULL DEFAULT 0",
        "preferred_lang": "VARCHAR(10) NOT NULL DEFAULT 'en'",
        "courier": "VARCHAR(100) NULL",
        "tracking_url": "VARCHAR(500) NULL",
        "created_at": "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP",
        "paid_at": "DATETIME NULL",
        "shipped_at": "DATETIME NULL",
    },
    "order_items": {
        "product_name": "VARCHAR(255) NULL",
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


def main():
    conn = mysql.connector.connect(
        host=config.DB_HOST, port=config.DB_PORT, user=config.DB_USER, password=config.DB_PASSWORD
    )
    cur = conn.cursor()
    cur.execute(f"CREATE DATABASE IF NOT EXISTS `{config.DB_NAME}` CHARACTER SET utf8mb4")
    cur.execute(f"USE `{config.DB_NAME}`")

    print("Creating missing tables ...")
    run_schema_file(cur)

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
