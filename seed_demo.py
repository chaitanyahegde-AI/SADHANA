"""Demo catalogue + demo activity for a FRESH, EMPTY database, so every page has
something to show (product grid, reviews, admin charts).

Called automatically by setup_sadhana.py only when the products table is empty.
Your real database (with products already in it) is never touched.

Before launch, remove the demo customers, reviews and orders (products stay;
edit their names, prices and photos as you like):

    python setup_sadhana.py --remove-demo

All demo customers use @example.com addresses, which is how they are found.
"""
import random
import secrets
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

CUSTOMERS = ["Asha Rao", "Vikram Hegde", "Meera Nair", "Rahul Shetty", "Divya Kulkarni", "Arjun Bhat",
             "Kavya Gowda", "Sanjay Iyer", "Priya Menon", "Nikhil Joshi", "Lakshmi Prasad", "Rohan Das"]
CITIES = [("Bengaluru", "Karnataka", "560038"), ("Mysuru", "Karnataka", "570009"), ("Mangaluru", "Karnataka", "575003"),
          ("Pune", "Maharashtra", "411004"), ("Chennai", "Tamil Nadu", "600020"), ("Hyderabad", "Telangana", "500034"),
          ("Kochi", "Kerala", "682016"), ("Mumbai", "Maharashtra", "400050")]
REVIEWS = [
    (5, "Thick and fragrant, nothing like the supermarket bottles. My parents finished the first one in two weeks."),
    (5, "You can taste the forest in it. It crystallised in winter, which they told me is a good sign."),
    (4, "Very good honey. Delivery took four days to Pune but the bottle was packed well."),
    (5, "We use it in lemon water every morning. Ordering the 1 litre from now on."),
    (4, "Lovely taste. Would like a glass bottle option."),
    (5, "Kokum syrup tastes exactly like the one my grandmother made in Sirsi."),
    (5, "Gifted the family pack to my in-laws. Everyone asked where it was from."),
    (4, "Good quality and honest pricing. The WhatsApp updates were helpful."),
    (5, "Light and floral, perfect with tea. Kids like it more than the wild one."),
    (3, "Good honey, but the bottle cap was slightly loose on arrival. Support replaced it quickly."),
]


def seed(conn=None):
    own = conn is None
    conn = conn or get_db()
    cur = conn.cursor()
    rnd = random.Random(42)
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
            cur.execute("UPDATE products SET bottle_shape='jar', flavour_color='#B8741A', "
                        "flavour_notes='Waxy · Chewy · Straight from the frame' WHERE product_id=%s", (pid,))
        elif "with Honey" in name:
            cur.execute("UPDATE products SET flavour_color='#7E2A26', flavour_notes='Tangy · Honey-sweet · Cooling' "
                        "WHERE product_id=%s", (pid,))
        prod_ids.append((pid, Decimal(price), name))
        for i, g in enumerate(gallery):
            cur.execute("INSERT INTO product_images (product_id, image, sort_order) VALUES (%s,%s,%s)", (pid, g, i))

    cust_ids = []
    for i, name in enumerate(CUSTOMERS):
        email = name.lower().replace(" ", ".") + DEMO_EMAIL_DOMAIN
        phone = f"+9198450{10000 + i * 137:05d}"
        city, state, pin = CITIES[i % len(CITIES)]
        cur.execute("INSERT INTO customers (name, email, phone, phone_e164, address, country, wa_opt_in, created_at) "
                    "VALUES (%s,%s,%s,%s,%s,'IN',1,%s)",
                    (name, email, phone.lstrip("+"), phone, f"{12 + i} Main Road, {city}, {state} {pin}, India",
                     now - timedelta(days=rnd.randint(20, 200))))
        cust_ids.append((cur.lastrowid, name, phone, city, state, pin))

    # Reviews: spread over the products that have photos first.
    for i, (rating, text) in enumerate(REVIEWS * 2):
        pid = prod_ids[[0, 2, 3, 4, 6, 0, 2, 6, 3, 4][i % 10]][0]
        cid = cust_ids[i % len(cust_ids)][0]
        cur.execute("INSERT INTO reviews (customer_id, product_id, rating, comment, review_date) VALUES (%s,%s,%s,%s,%s)",
                    (cid, pid, rating if i < 10 else max(4, rating), text, now - timedelta(days=rnd.randint(1, 90))))

    # Orders over the last 45 days for the admin charts.
    statuses = ["delivered"] * 9 + ["shipped"] * 3 + ["paid"] * 3 + ["pending_payment"] * 3 + ["cancelled"]
    for n in range(36):
        cid, name, phone, city, state, pin = rnd.choice(cust_ids)
        created = now - timedelta(days=rnd.randint(0, 44), hours=rnd.randint(0, 20), minutes=rnd.randint(0, 59))
        status = rnd.choice(statuses) if created < now - timedelta(days=6) else rnd.choice(
            ["paid", "pending_payment", "shipped"])
        lines = rnd.sample(prod_ids[:9], rnd.choice([1, 1, 2, 2, 3]))
        qtys = [rnd.choice([1, 1, 1, 2]) for _ in lines]
        subtotal = sum(p * q for (_, p, _), q in zip(lines, qtys))
        express = rnd.random() < 0.2
        shipping = Decimal("250") if express else (Decimal("0") if subtotal >= 1499 else Decimal("150"))
        tax = (subtotal * Decimal("0.05")).quantize(Decimal("0.01"))
        total = subtotal + shipping + tax
        method = rnd.choice(["upi", "upi", "upi", "stripe"]) if status not in ("pending_payment", "cancelled") else None
        paid_at = created + timedelta(minutes=rnd.randint(5, 300)) if method else None
        shipped_at = created + timedelta(days=1, hours=3) if status in ("shipped", "delivered") else None
        delivered_at = created + timedelta(days=rnd.randint(3, 5)) if status == "delivered" else None
        cur.execute(
            "INSERT INTO orders (customer_id, order_status, pay_token, customer_name, phone_e164, shipping_address, "
            "country, currency, subtotal, shipping_fee, tax, total, delivery_option, payment_method, wa_consent, "
            "courier, tracking_url, created_at, paid_at, shipped_at, delivered_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,'IN','INR',%s,%s,%s,%s,%s,%s,1,%s,%s,%s,%s,%s,%s)",
            (cid, status, secrets.token_urlsafe(24), name, phone, f"{rnd.randint(2, 90)} Cross Road, {city}, {state} {pin}, India",
             subtotal, shipping, tax, total, "express" if express else "standard", method,
             "Delhivery" if shipped_at else None,
             "https://www.delhivery.com/" if shipped_at else None, created, paid_at, shipped_at, delivered_at))
        oid = cur.lastrowid
        cur.execute("UPDATE orders SET order_code=CONCAT('SAD', 1000 + order_id) WHERE order_id=%s", (oid,))
        for (pid, price, pname), q in zip(lines, qtys):
            cur.execute("INSERT INTO order_items (order_id, product_id, product_name, quantity, price_per_unit) "
                        "VALUES (%s,%s,%s,%s,%s)", (oid, pid, pname, q, price))
        events = [("pending_payment", "Order placed", created)]
        if paid_at:
            events.append(("paid", "Payment received", paid_at))
            cur.execute("INSERT INTO payments (order_id, payment_method, payment_status, amount, currency, created_at) "
                        "VALUES (%s,%s,'Completed',%s,'INR',%s)", (oid, method, total, paid_at))
        if status == "cancelled":
            events.append(("cancelled", "Cancelled: payment not received", created + timedelta(days=2)))
        if shipped_at:
            events.append(("shipped", "Shipped with Delhivery", shipped_at))
        if delivered_at:
            events.append(("delivered", "Delivered", delivered_at))
        cur.executemany("INSERT INTO order_events (order_id, status, note, created_at) VALUES (%s,%s,%s,%s)",
                        [(oid, s, note, t) for s, note, t in events])

    conn.commit()
    cur.close()
    if own:
        conn.close()
    return len(PRODUCTS)


def remove_demo():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT customer_id FROM customers WHERE email LIKE %s", ("%" + DEMO_EMAIL_DOMAIN,))
    ids = [r[0] for r in cur.fetchall()]
    if not ids:
        return 0
    marks = ",".join(["%s"] * len(ids))
    cur.execute(f"SELECT order_id FROM orders WHERE customer_id IN ({marks})", ids)
    oids = [r[0] for r in cur.fetchall()]
    if oids:
        om = ",".join(["%s"] * len(oids))
        for table in ("order_items", "payments", "order_events", "whatsapp_messages"):
            cur.execute(f"DELETE FROM {table} WHERE order_id IN ({om})", oids)
        cur.execute(f"DELETE FROM orders WHERE order_id IN ({om})", oids)
    for table in ("reviews", "wishlist", "addresses", "whatsapp_consents"):
        cur.execute(f"DELETE FROM {table} WHERE customer_id IN ({marks})", ids)
    cur.execute(f"DELETE FROM customers WHERE customer_id IN ({marks})", ids)
    conn.commit()
    cur.close()
    conn.close()
    return len(ids)
