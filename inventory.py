"""Inventory rules, kept apart from the web layer so they can be tested on their own."""
import sqlite3
from datetime import date, datetime, timedelta

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    sku TEXT UNIQUE,
    category TEXT NOT NULL DEFAULT '',
    quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    reorder_level INTEGER NOT NULL DEFAULT 10 CHECK (reorder_level >= 0),
    cost_price REAL NOT NULL DEFAULT 0 CHECK (cost_price >= 0),
    unit_price REAL NOT NULL DEFAULT 0 CHECK (unit_price >= 0),
    expiry_date TEXT
);
CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER,
    product_name TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price REAL NOT NULL,
    unit_cost REAL NOT NULL,
    sold_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_profit_resets (
    reset_date TEXT PRIMARY KEY,
    reset_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_sales_resets (
    reset_date TEXT PRIMARY KEY,
    reset_at TEXT NOT NULL
);
"""


class InventoryError(ValueError):
    """A problem the user can fix, such as selling more than is in stock."""


def init_db(db):
    db.executescript(SCHEMA)
    db.commit()


def _whole_number(value, field, minimum=0):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise InventoryError(f"{field} must be a whole number.")
    if number < minimum:
        raise InventoryError(f"{field} must be at least {minimum}.")
    return number


def _money(value, field):
    try:
        number = round(float(value), 2)
    except (TypeError, ValueError):
        raise InventoryError(f"{field} must be a number.")
    if number < 0:
        raise InventoryError(f"{field} cannot be negative.")
    return number


def _expiry(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise InventoryError("Expiry date must look like 2027-03-31.")


def get_product(db, product_id):
    row = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    if row is None:
        raise InventoryError("Product not found.")
    return row


def add_product(db, name, sku, category, quantity, reorder_level, cost_price, unit_price, expiry_date):
    name = (name or "").strip()
    if not name:
        raise InventoryError("Product name is required.")
    sku = (sku or "").strip().upper() or None
    values = (
        name,
        sku,
        (category or "").strip(),
        _whole_number(quantity, "Quantity"),
        _whole_number(reorder_level, "Reorder level"),
        _money(cost_price, "Cost price"),
        _money(unit_price, "Selling price"),
        _expiry(expiry_date),
    )
    try:
        cur = db.execute(
            "INSERT INTO products (name, sku, category, quantity, reorder_level, cost_price, unit_price, expiry_date)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            values,
        )
    except sqlite3.IntegrityError:
        raise InventoryError(f"A product with SKU {sku} already exists.")
    db.commit()
    return cur.lastrowid


def record_sale(db, product_id, quantity, today=None):
    qty = _whole_number(quantity, "Quantity", minimum=1)
    product = get_product(db, product_id)
    today = today or date.today()
    if product["expiry_date"] and product["expiry_date"] < today.isoformat():
        raise InventoryError(f"{product['name']} is expired and cannot be sold.")
    if product["quantity"] < qty:
        raise InventoryError(f"Only {product['quantity']} of {product['name']} in stock.")
    cur = db.execute(
        "UPDATE products SET quantity = quantity - ? WHERE id = ? AND quantity >= ?",
        (qty, product_id, qty),
    )
    if cur.rowcount != 1:
        db.rollback()
        raise InventoryError("Stock changed while selling. Try again.")
    db.execute(
        "INSERT INTO sales (product_id, product_name, quantity, unit_price, unit_cost, sold_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (
            product_id,
            product["name"],
            qty,
            product["unit_price"],
            product["cost_price"],
            datetime.now().isoformat(timespec="microseconds"),
        ),
    )
    db.commit()


def restock(db, product_id, quantity):
    qty = _whole_number(quantity, "Quantity", minimum=1)
    get_product(db, product_id)
    db.execute("UPDATE products SET quantity = quantity + ? WHERE id = ?", (qty, product_id))
    db.commit()


def delete_product(db, product_id):
    get_product(db, product_id)
    db.execute("DELETE FROM products WHERE id = ?", (product_id,))
    db.commit()


def _flags(product, today, warning_days):
    soon = (today + timedelta(days=warning_days)).isoformat()
    expiry = product["expiry_date"]
    product["is_expired"] = bool(expiry and expiry < today.isoformat())
    product["is_expiring"] = bool(expiry and today.isoformat() <= expiry <= soon)
    product["is_out"] = product["quantity"] == 0
    product["is_low"] = 0 < product["quantity"] <= product["reorder_level"]
    if product["is_expired"]:
        product["status_key"], product["status"] = "expired", "Expired"
    elif product["is_out"]:
        product["status_key"], product["status"] = "out", "Out of stock"
    elif product["is_low"]:
        product["status_key"], product["status"] = "low", "Low stock"
    elif product["is_expiring"]:
        product["status_key"], product["status"] = "expiring", "Expiring soon"
    else:
        product["status_key"], product["status"] = "ok", "In stock"
    return product


def list_products(db, query="", status="all", today=None, warning_days=60):
    today = today or date.today()
    like = f"%{query.strip()}%"
    rows = db.execute(
        "SELECT * FROM products WHERE name LIKE ? OR sku LIKE ? OR category LIKE ? ORDER BY name COLLATE NOCASE",
        (like, like, like),
    ).fetchall()
    products = [_flags(dict(r), today, warning_days) for r in rows]
    if status == "low":
        products = [p for p in products if p["is_low"] or p["is_out"]]
    elif status == "expiring":
        products = [p for p in products if p["is_expiring"] or p["is_expired"]]
    return products


def summary(db, today=None, warning_days=60):
    products = list_products(db, today=today, warning_days=warning_days)
    return {
        "products": len(products),
        "stock_value": sum(p["quantity"] * p["cost_price"] for p in products),
        "needs_reorder": sum(1 for p in products if p["is_low"] or p["is_out"]),
        "expiry_alerts": sum(1 for p in products if p["is_expiring"] or p["is_expired"]),
    }


def sales_today(db, today=None):
    today = (today or date.today()).isoformat()
    row = db.execute(
        "SELECT COUNT(*) AS count, COALESCE(SUM(s.quantity * s.unit_price), 0) AS revenue,"
        " COALESCE(SUM(CASE WHEN sr.reset_at IS NULL OR s.sold_at > sr.reset_at"
        " THEN s.quantity * s.unit_price ELSE 0 END), 0) AS revenue_since_reset,"
        " COALESCE(SUM(CASE WHEN r.reset_at IS NULL OR s.sold_at > r.reset_at"
        " THEN s.quantity * (s.unit_price - s.unit_cost) ELSE 0 END), 0) AS profit"
        " FROM sales s LEFT JOIN daily_profit_resets r ON r.reset_date = ?"
        " LEFT JOIN daily_sales_resets sr ON sr.reset_date = ? WHERE date(s.sold_at) = ?",
        (today, today, today),
    ).fetchone()
    return dict(row)


def clear_daily_profit(db, today=None, reset_at=None):
    """Start a new profit total for today while preserving all sales records."""
    today = (today or date.today()).isoformat()
    reset_at = reset_at or datetime.now().isoformat(timespec="microseconds")
    db.execute(
        "INSERT INTO daily_profit_resets (reset_date, reset_at) VALUES (?, ?)"
        " ON CONFLICT(reset_date) DO UPDATE SET reset_at = excluded.reset_at",
        (today, reset_at),
    )
    db.commit()


def reset_daily_sales_total(db, today=None, reset_at=None):
    """Start a new sales total for today without deleting any sale records."""
    today = (today or date.today()).isoformat()
    reset_at = reset_at or datetime.now().isoformat(timespec="microseconds")
    db.execute(
        "INSERT INTO daily_sales_resets (reset_date, reset_at) VALUES (?, ?)"
        " ON CONFLICT(reset_date) DO UPDATE SET reset_at = excluded.reset_at",
        (today, reset_at),
    )
    db.commit()


def business_analytics(db, today=None, days=14):
    """Recorded sales performance over the requested inclusive date range."""
    end = today or date.today()
    start = end - timedelta(days=max(1, days) - 1)
    rows = db.execute(
        "SELECT date(sold_at) AS day, SUM(quantity * unit_price) AS revenue,"
        " SUM(quantity * (unit_price - unit_cost)) AS profit"
        " FROM sales WHERE date(sold_at) BETWEEN ? AND ? GROUP BY date(sold_at)",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    by_day = {r["day"]: dict(r) for r in rows}
    daily = []
    for offset in range(max(1, days)):
        current = start + timedelta(days=offset)
        data = by_day.get(current.isoformat(), {})
        daily.append({
            "day": current.isoformat(),
            "revenue": data.get("revenue", 0) or 0,
            "profit": data.get("profit", 0) or 0,
        })
    totals = db.execute(
        "SELECT COUNT(*) AS transactions, COALESCE(SUM(quantity), 0) AS units,"
        " COALESCE(SUM(quantity * unit_price), 0) AS revenue,"
        " COALESCE(SUM(quantity * (unit_price - unit_cost)), 0) AS profit"
        " FROM sales WHERE date(sold_at) BETWEEN ? AND ?",
        (start.isoformat(), end.isoformat()),
    ).fetchone()
    top_products = db.execute(
        "SELECT product_name AS name, SUM(quantity) AS units,"
        " SUM(quantity * unit_price) AS revenue FROM sales"
        " WHERE date(sold_at) BETWEEN ? AND ? GROUP BY product_name ORDER BY units DESC, revenue DESC LIMIT 5",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    return {
        "start": start.isoformat(), "end": end.isoformat(), "daily": daily,
        "totals": dict(totals), "top_products": [dict(r) for r in top_products],
    }


def recent_sales(db, limit=100):
    return [dict(r) for r in db.execute("SELECT * FROM sales ORDER BY id DESC LIMIT ?", (limit,))]
