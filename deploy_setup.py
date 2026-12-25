"""Run on every deploy (Render runs it after installing packages; see render.yaml).

Creates or upgrades the database tables (never drops anything) and, only if the shop has no
products yet, adds the starter categories and products. Safe to run again and again.
"""
import os
import sys

import config


def main():
    if config.DB_HOST in ("localhost", "127.0.0.1") and os.environ.get("RENDER"):
        sys.exit("DB_HOST is not set. Add your TiDB host, port, user and password in Render > Environment.")
    import migrate
    print(f"Database: {config.DB_HOST}:{config.DB_PORT}/{config.DB_NAME} (secure connection: "
          f"{'yes' if config.DB_SSL else 'no'})")
    migrate.main()

    from db import get_db
    import seed_demo
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM products")
    if not cur.fetchone()[0]:
        seed_demo.seed(conn)
        print("Empty shop: added the starter categories and products. Edit them in Admin > Products.")
    cur.execute("SELECT COUNT(*) FROM products")
    products = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM orders")
    orders = cur.fetchone()[0]
    cur.close()
    conn.close()
    print(f"Database ready: {products} products, {orders} orders.")
    if not config.ADMIN_PASSWORD:
        print("WARNING: ADMIN_PASSWORD is empty, so the admin page is locked. Set it in Render > Environment.")


if __name__ == "__main__":
    main()
