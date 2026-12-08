"""Read-only catalogue queries used by the store pages."""
import math
import re
from datetime import date, timedelta
from decimal import Decimal

from db import get_db

PER_PAGE = 9

SORTS = {
    "featured": ("Featured", "(p.badge IS NULL), review_count DESC, p.product_id"),
    "price_asc": ("Price: low to high", "p.price ASC, p.product_id"),
    "price_desc": ("Price: high to low", "p.price DESC, p.product_id"),
    "newest": ("Newest first", "p.created_at DESC, p.product_id DESC"),
    "rating": ("Top rated", "avg_rating DESC, review_count DESC, p.product_id"),
}

BASE_SELECT = """
    SELECT p.*, c.name AS category_name, c.slug AS category_slug,
           COALESCE(r.avg_rating, 0) AS avg_rating, COALESCE(r.n, 0) AS review_count
    FROM products p
    LEFT JOIN categories c ON c.category_id = p.category_id
    LEFT JOIN (SELECT product_id, AVG(rating) AS avg_rating, COUNT(*) AS n
               FROM reviews GROUP BY product_id) r ON r.product_id = p.product_id
"""


# 3D view defaults by category, used when a product has no flavour_color / flavour_notes of its own.
FLAVOURS = {
    "wild-honey": ("#8A4310", "Smoky · Bold · Forest flowers"),
    "hill-honey": ("#D18F1E", "Floral · Light · Clean finish"),
    "kokum-syrups": ("#7A1534", "Tangy · Cooling · Ruby red"),
    "combo-packs": ("#A9620F", "Wild, hill and kokum together"),
}
SIZE_RE = re.compile(r"([\d.]+\s*(?:ml|l|g|kg))\b", re.I)


def spin_data(p):
    """What the 3D bottle needs, as plain JSON for the page."""
    return {"id": p["product_id"], "name": p["name"], "slug": p["slug"], "notes": p["flavour_notes"],
            "color": p["flavour_color"], "shape": p["bottle_shape"], "size": p["size_label"],
            "label": _static(p.get("label_image")), "cutout": _static(p.get("cutout_image") or p.get("image")),
            "category": p.get("category_name") or "", "short": p["short_desc"], "in_stock": p["in_stock"]}


def _static(path):
    if not path:
        return None
    if path.startswith(("http://", "https://", "/")):
        return path
    return "/static/images/" + path


def _decorate(p):
    """Normalise a product row for templates."""
    if not p:
        return p
    p["name"] = p.get("product_name")
    p["slug"] = p.get("slug") or str(p["product_id"])
    price, mrp = Decimal(p.get("price") or 0), p.get("mrp")
    p["price"] = price
    p["mrp"] = Decimal(mrp) if mrp and Decimal(mrp) > price else None
    p["discount_pct"] = round((1 - price / p["mrp"]) * 100) if p["mrp"] else 0
    p["avg_rating"] = float(p.get("avg_rating") or 0)
    p["review_count"] = int(p.get("review_count") or 0)
    stock = p.get("stock")
    p["stock"] = 100 if stock is None else int(stock)
    p["in_stock"] = p["stock"] > 0
    p["low_stock"] = 0 < p["stock"] <= 10
    p["short_desc"] = p.get("short_desc") or ""
    # No photo set? Use static/images/products/<slug>.jpg if you add one (a placeholder shows otherwise).
    p["image"] = p.get("image") or f"products/{p['slug']}.jpg"
    color, notes = FLAVOURS.get(p.get("category_slug"), ("#C8821E", "Raw · Never heated"))
    p["flavour_color"] = p.get("flavour_color") or color
    p["flavour_notes"] = p.get("flavour_notes") or notes
    p["bottle_shape"] = p.get("bottle_shape") or ("jar" if "comb" in (p["name"] or "").lower() else "bottle")
    m = SIZE_RE.search(p["name"] or "")
    p["size_label"] = m.group(1).replace(" ", "") if m else ""
    return p


def _rows(cur):
    return [_decorate(r) for r in cur.fetchall()]


def categories(with_counts=True):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("""
            SELECT c.*, COUNT(p.product_id) AS product_count
            FROM categories c
            LEFT JOIN products p ON p.category_id = c.category_id AND COALESCE(p.is_active, 1) = 1
            GROUP BY c.category_id ORDER BY c.sort_order, c.name""")
        return cur.fetchall()
    finally:
        cur.close()
        conn.close()


def list_products(q="", cats=(), min_price=None, max_price=None, min_rating=None, in_stock=False,
                  sort="featured", page=1, per_page=PER_PAGE):
    where, params = ["COALESCE(p.is_active, 1) = 1"], []
    if q:
        where.append("(p.product_name LIKE %s OR p.short_desc LIKE %s OR p.description LIKE %s OR c.name LIKE %s)")
        params += [f"%{q}%"] * 4
    if cats:
        where.append("c.slug IN (" + ",".join(["%s"] * len(cats)) + ")")
        params += list(cats)
    if min_price is not None:
        where.append("p.price >= %s")
        params.append(min_price)
    if max_price is not None:
        where.append("p.price <= %s")
        params.append(max_price)
    if min_rating:
        where.append("COALESCE(r.avg_rating, 0) >= %s")
        params.append(min_rating)
    if in_stock:
        where.append("COALESCE(p.stock, 100) > 0")
    sql_where = " WHERE " + " AND ".join(where)
    order = SORTS.get(sort, SORTS["featured"])[1]

    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT COUNT(*) AS n FROM (" + BASE_SELECT + sql_where + ") t", params)
        total = cur.fetchone()["n"]
        pages = max(1, math.ceil(total / per_page))
        page = min(max(1, page), pages)
        cur.execute(BASE_SELECT + sql_where + f" ORDER BY {order} LIMIT %s OFFSET %s",
                    params + [per_page, (page - 1) * per_page])
        return {"items": _rows(cur), "total": total, "page": page, "pages": pages}
    finally:
        cur.close()
        conn.close()


def featured(limit=8):
    return list_products(sort="featured", per_page=limit)["items"]


def get_product(slug_or_id):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(BASE_SELECT + " WHERE p.slug=%s", (slug_or_id,))
        p = cur.fetchone()
        if not p and str(slug_or_id).isdigit():
            cur.execute(BASE_SELECT + " WHERE p.product_id=%s", (int(slug_or_id),))
            p = cur.fetchone()
        if not p:
            return None
        p = _decorate(p)
        cur.execute("SELECT image FROM product_images WHERE product_id=%s ORDER BY sort_order, id", (p["product_id"],))
        gallery = [r["image"] for r in cur.fetchall()]
        p["images"] = [i for i in [p.get("image")] + gallery if i]
        p["details_list"] = [tuple(x.strip() for x in line.split(":", 1)) for line in (p.get("details") or "").splitlines()
                             if ":" in line]
        cur.execute("""SELECT r.rating, r.comment, r.review_date, c.name
                       FROM reviews r JOIN customers c ON c.customer_id = r.customer_id
                       WHERE r.product_id=%s ORDER BY r.review_date DESC LIMIT 30""", (p["product_id"],))
        p["reviews"] = cur.fetchall()
        dist = {i: 0 for i in range(1, 6)}
        for r in p["reviews"]:
            dist[int(r["rating"])] = dist.get(int(r["rating"]), 0) + 1
        p["rating_dist"] = dist
        return p
    finally:
        cur.close()
        conn.close()


def similar(product, limit=4):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(BASE_SELECT + """ WHERE COALESCE(p.is_active,1)=1 AND p.product_id <> %s
                    ORDER BY (p.category_id <=> %s) DESC, review_count DESC LIMIT %s""",
                    (product["product_id"], product.get("category_id"), limit))
        return _rows(cur)
    finally:
        cur.close()
        conn.close()


def products_by_ids(ids):
    if not ids:
        return []
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(BASE_SELECT + " WHERE p.product_id IN (" + ",".join(["%s"] * len(ids)) + ")", list(ids))
        by_id = {r["product_id"]: _decorate(r) for r in cur.fetchall()}
        return [by_id[i] for i in ids if i in by_id]
    finally:
        cur.close()
        conn.close()


def testimonials(limit=6):
    """Real reviews from the reviews table (4-5 stars, with a comment)."""
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("""SELECT r.rating, r.comment, c.name, p.product_name, c.address
                       FROM reviews r JOIN customers c ON c.customer_id = r.customer_id
                       JOIN products p ON p.product_id = r.product_id
                       WHERE r.rating >= 4 AND CHAR_LENGTH(r.comment) > 40
                       ORDER BY r.rating DESC, r.review_date DESC LIMIT %s""", (limit,))
        rows = cur.fetchall()
        for r in rows:
            parts = [x.strip() for x in (r.get("address") or "").split(",") if x.strip()]
            r["city"] = parts[-3] if len(parts) >= 3 else ""
        return rows
    finally:
        cur.close()
        conn.close()


def store_stats():
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT COUNT(*) n FROM products WHERE COALESCE(is_active,1)=1")
        products = cur.fetchone()["n"]
        cur.execute("SELECT COUNT(DISTINCT customer_id) n FROM orders WHERE order_status IN ('paid','shipped','delivered')")
        families = cur.fetchone()["n"]
        cur.execute("SELECT COALESCE(AVG(rating),0) a, COUNT(*) n FROM reviews")
        row = cur.fetchone()
        return {"products": products, "families": families,
                "avg_rating": round(float(row["a"]), 1), "reviews": row["n"]}
    finally:
        cur.close()
        conn.close()


PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")


def delivery_estimate(pincode, today=None):
    """Rough delivery window by Indian PIN code zone (adjust ZONES to your courier's real numbers)."""
    pincode = (pincode or "").strip()
    if not PINCODE_RE.match(pincode):
        return {"ok": False, "error": "Enter a valid 6-digit PIN code."}
    prefix = int(pincode[:2])
    if 56 <= prefix <= 59:
        lo, hi, zone = 2, 3, "Karnataka"
    elif 50 <= prefix <= 69:
        lo, hi, zone = 3, 5, "South India"
    elif 79 <= prefix <= 79:
        lo, hi, zone = 6, 9, "North-East"
    else:
        lo, hi, zone = 4, 7, "Rest of India"
    today = today or date.today()

    def add_days(d, n):
        while n > 0:
            d += timedelta(days=1)
            if d.weekday() != 6:  # couriers rarely deliver on Sundays
                n -= 1
        return d

    a, b = add_days(today, lo), add_days(today, hi)
    fmt = lambda d: d.strftime("%a, %d %b").replace(" 0", " ")  # noqa: E731
    return {"ok": True, "zone": zone, "days": f"{lo}-{hi}", "from": fmt(a), "to": fmt(b),
            "express": fmt(add_days(today, max(1, lo - 1)))}
