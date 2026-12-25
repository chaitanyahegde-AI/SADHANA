"""Messages between the shop and a customer: one thread per order.

Customers see their thread on the order page (/track/<token>, works for guests too).
The shop sees every thread in Admin > Messages. Automatic updates (order placed,
payment received, shipped, delivered, cancelled) are posted here as well.
"""
from db import get_db

MAX_LEN = 1000


def post(order_id, sender, body, auto=False):
    """sender: 'store' or 'customer'. Returns the new message id, or None for an empty body."""
    body = (body or "").strip()[:MAX_LEN]
    if not body or sender not in ("store", "customer"):
        return None
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO messages (order_id, sender, body, is_auto, read_by_store, read_by_customer) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (order_id, sender, body, int(auto), int(sender == "store"), int(sender == "customer")))
        conn.commit()
        return cur.lastrowid
    finally:
        cur.close()
        conn.close()


def thread(order_id, viewer):
    """All messages of an order, oldest first. Marks them read for the viewer ('store' or 'customer')."""
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id, sender, body, is_auto, created_at FROM messages WHERE order_id=%s ORDER BY id",
                    (order_id,))
        rows = cur.fetchall()
        col = "read_by_store" if viewer == "store" else "read_by_customer"
        cur.execute(f"UPDATE messages SET {col}=1 WHERE order_id=%s AND {col}=0", (order_id,))
        conn.commit()
        return rows
    finally:
        cur.close()
        conn.close()


def unread_for_store():
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("SELECT COUNT(*) FROM messages WHERE read_by_store=0")
        return cur.fetchone()[0]
    finally:
        cur.close()
        conn.close()


def unread_for_customer(order_id):
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("SELECT COUNT(*) FROM messages WHERE order_id=%s AND read_by_customer=0", (order_id,))
        return cur.fetchone()[0]
    finally:
        cur.close()
        conn.close()


def inbox(limit=300):
    """One row per order that has messages, newest activity first (for Admin > Messages)."""
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("""
            SELECT o.order_id, o.order_code, o.customer_name, o.phone_e164, o.order_status, o.pay_token,
                   t.last_id, t.unread, t.customer_msgs, m.body AS last_body, m.sender AS last_sender,
                   m.created_at AS last_at
            FROM (SELECT order_id, MAX(id) last_id, SUM(read_by_store=0) unread,
                         SUM(sender='customer') customer_msgs
                  FROM messages GROUP BY order_id) t
            JOIN orders o ON o.order_id = t.order_id
            JOIN messages m ON m.id = t.last_id
            ORDER BY t.last_id DESC LIMIT %s""", (limit,))
        return cur.fetchall()
    finally:
        cur.close()
        conn.close()
