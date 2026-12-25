"""Starter catalogue for a FRESH, EMPTY database: categories and products, so the
shop has something to show. Edit names, prices and photos in Admin > Products.

Called automatically by setup_sadhana.py only when the products table is empty.
No fake customers, orders or reviews are created.

Older versions also added demo customers (@example.com), orders and reviews.
Remove them with the button on the admin dashboard, or:

    python setup_sadhana.py --remove-demo
"""
from datetime import datetime, timedelta
from decimal import Decimal

from db import get_db

DEMO_EMAIL_DOMAIN = "@example.com"

CATEGORIES = [
    # name, slug, description, image
    ("Wild Honey", "wild-honey", "Rock-bee honey gathered from forest cliffs and tall trees.", "/static/images/category-wild-honey.jpg"),
    ("Hill Honey", "hill-honey", "Smooth, floral honey from hill-side hives.", "/static/images/category-hill-honey.jpg"),
    ("Kokum & Syrups", "kokum-syrups", "Coolers made from Malnad kokum.", "/static/images/category-kokum-syrups.jpg"),
    ("Combo Packs", "combo-packs", "Bundles for families and gifting.", "/static/images/category-combo-packs.jpg"),
]

P = "/static/images/products/"
PRODUCTS = [
    # name, category slug, short line, price, mrp, badge, stock, image, gallery, weight g, days_old
    ("Hejjenu Wild Rock-Bee Honey, 1 L", "wild-honey", "Dark, bold forest honey from rock-bee colonies",
     "899", "1050", "Bestseller", 64, P + "onduhejje.jpg", [P + "sidehon.jpg", P + "mainhon.jpg"], 1450, 120),
    ("Hejjenu Wild Rock-Bee Honey, 500 ml", "wild-honey", "The same wild harvest in an everyday size",
     "479", "550", None, 80, None, [], 750, 90),
    ("Betta Hill Honey, 1 L", "hill-honey", "Light, floral honey with a clean finish",
     "749", "850", None, 52, P + "ondubetta.jpg", [P + "sidehon.jpg"], 1450, 110),
    ("Betta Hill Honey, 500 ml", "hill-honey", "Our smooth hill honey for the breakfast table",
     "399", "450", "New", 95, P + "ardhabetta.jpg", [P + "sidehon.jpg"], 750, 12),
    ("Malnad Kokum Syrup, 750 ml", "kokum-syrups", "Tangy kokum cooler, just add chilled water",
     "249", "290", None, 70, P + "kokkum.jpg", [], 950, 60),
    ("Kokum Syrup with Honey, 750 ml", "kokum-syrups", "Kokum sweetened with Sadhana honey instead of sugar",
     "299", None, "New", 40, None, [], 950, 8),
    ("Sadhana Family Pack, 5 bottles", "combo-packs", "Wild, hill and kokum: a month for the whole family",
     "2999", "3450", "Best value", 18, P + "mainhon.jpg", [P + "sidehon.jpg", P + "onduhejje.jpg", P + "kokkum.jpg"], 5200, 150),
    ("Honey Duo Gift Box", "combo-packs", "Wild and hill honey, 500 ml each, in a gift box",
     "899", "1000", None, 25, None, [], 1600, 45),
    ("Kokum and Honey Summer Combo", "combo-packs", "One kokum syrup and one hill honey, 500 ml",
     "599", "689", None, 30, None, [], 1700, 30),
    ("Raw Honeycomb Slab, 400 g", "wild-honey", "Cut straight from the frame, wax and all",
     "649", None, None, 0, None, [], 500, 20),
]

DETAILS = {
    "wild-honey": "Source: Wild rock-bee colonies, Malnad forests, Karnataka\nProcessing: Raw, strained through cloth, never heated\nTaste: Bold, slightly smoky, rich\nShelf life: Best within 24 months\nStorage: Room temperature, away from sunlight. Crystallising is natural.",
    "hill-honey": "Source: Hill-side hives, Malnad region, Karnataka\nProcessing: Raw, strained, never heated\nTaste: Light, floral, smooth\nShelf life: Best within 24 months\nStorage: Room temperature, away from sunlight. Crystallising is natural.",
    "kokum-syrups": "Source: Garcinia indica (kokum) fruit, Malnad region\nMix: 1 part syrup to 5 parts chilled water\nShelf life: 12 months unopened; refrigerate after opening",
    "combo-packs": "Contents: See product name\nPacking: Leak-sealed bottles, padded box\nGood for: Families, gifting, festivals",
}

DESCRIPTIONS = {
    "wild-honey": "Rock bees build their combs high on cliffs and forest trees. Our harvesters collect them by hand, strain the honey through cloth and bottle it without heating, so the taste of the forest stays in every spoon.",
    "hill-honey": "Gathered from hives kept on the hill slopes around Malnad villages. Light and floral, it suits tea, lemon water and a spoon straight from the bottle.",
    "kokum-syrups": "Kokum has cooled Malnad summers for generations. We make our syrup in small batches from sun-dried kokum. Mix with chilled water for a tangy, refreshing drink.",
    "combo-packs": "A thoughtful bundle of our everyday favourites, packed carefully so it reaches you in perfect condition. Lovely as a gift, or to stock the family kitchen.",
}

def seed(conn=None):
    own = conn is None
    conn = conn or get_db()
    cur = conn.cursor()
    now = datetime.now().replace(microsecond=0)

    cat_ids = {}
    for i, (name, slug, desc, img) in enumerate(CATEGORIES):
        cur.execute("INSERT INTO categories (name, slug, description, image, sort_order) VALUES (%s,%s,%s,%s,%s)",
                    (name, slug, desc, img, i))
        cat_ids[slug] = cur.lastrowid

    prod_ids = []
    for (name, cat, short, price, mrp, badge, stock, image, gallery, grams, days_old) in PRODUCTS:
        slug = "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-")
        while "--" in slug:
            slug = slug.replace("--", "-")
        cur.execute(
            "INSERT INTO products (product_name, slug, category_id, short_desc, description, details, price, mrp, "
            "badge, stock, image, weight_grams, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (name, slug, cat_ids[cat], short, DESCRIPTIONS[cat], DETAILS[cat], price, mrp, badge, stock, image,
             grams, now - timedelta(days=days_old)))
        pid = cur.lastrowid
        if "Honeycomb" in name:
            cur.execute("UPDATE products SET flavour_color='#B8741A', "
                        "flavour_notes='Waxy · Chewy · Straight from the frame' WHERE product_id=%s", (pid,))
        elif "with Honey" in name:
            cur.execute("UPDATE products SET flavour_color='#7E2A26', flavour_notes='Tangy · Honey-sweet · Cooling' "
                        "WHERE product_id=%s", (pid,))
        prod_ids.append((pid, Decimal(price), name))
        for i, g in enumerate(gallery):
            cur.execute("INSERT INTO product_images (product_id, image, sort_order) VALUES (%s,%s,%s)", (pid, g, i))

    conn.commit()
    cur.close()
    if own:
        conn.close()
    return len(PRODUCTS)


def _demo_ids(cur):
    cur.execute("SELECT customer_id FROM customers WHERE email LIKE %s", ("%" + DEMO_EMAIL_DOMAIN,))
    ids = [r[0] for r in cur.fetchall()]
    oids = []
    if ids:
        cur.execute(f"SELECT order_id FROM orders WHERE customer_id IN ({','.join(['%s'] * len(ids))})", ids)
        oids = [r[0] for r in cur.fetchall()]
    return ids, oids


def demo_counts():
    """{'customers', 'orders', 'reviews'} still left from the old demo data, or None if there is none."""
    conn = get_db()
    cur = conn.cursor()
    try:
        ids, oids = _demo_ids(cur)
        if not ids:
            return None
        cur.execute(f"SELECT COUNT(*) FROM reviews WHERE customer_id IN ({','.join(['%s'] * len(ids))})", ids)
        return {"customers": len(ids), "orders": len(oids), "reviews": cur.fetchone()[0]}
    finally:
        cur.close()
        conn.close()


def _delete(cur, table, column, values):
    try:
        cur.execute(f"DELETE FROM {table} WHERE {column} IN ({','.join(['%s'] * len(values))})", values)
    except Exception:  # table from an older version that this database never had
        pass


def remove_demo():
    """Delete the old demo customers (@example.com) with their orders, reviews and messages. Products stay."""
    conn = get_db()
    cur = conn.cursor()
    try:
        ids, oids = _demo_ids(cur)
        if not ids:
            return 0
        if oids:
            for table in ("order_items", "payments", "order_events", "messages", "whatsapp_messages"):
                _delete(cur, table, "order_id", oids)
            _delete(cur, "reviews", "order_id", oids)
            _delete(cur, "orders", "order_id", oids)
        for table in ("reviews", "wishlist", "addresses", "whatsapp_consents"):
            _delete(cur, table, "customer_id", ids)
        _delete(cur, "customers", "customer_id", ids)
        conn.commit()
        return len(ids)
    finally:
        cur.close()
        conn.close()
