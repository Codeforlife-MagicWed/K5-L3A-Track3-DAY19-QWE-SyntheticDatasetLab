"""
LAB 19 - SQL Environment & Verifier (SQLite)
Components:
  - reset(seed): builds deterministic SQLite DB + selects a parameterized task
  - actions: model outputs a single read-only SQL query (SELECT / WITH)
  - verify(seed, model_output): runs query safely via SQLite authorizer & compares with reference
"""

from __future__ import annotations

import random
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from typing import Any


SCHEMA_SQL = """
CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    tier TEXT NOT NULL CHECK (tier IN ('bronze', 'silver', 'gold'))
);

CREATE TABLE products (
    product_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    unit_price REAL NOT NULL
);

CREATE TABLE orders (
    order_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    order_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('completed', 'cancelled', 'pending')),
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);

CREATE TABLE order_items (
    item_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    discount_pct REAL NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(order_id),
    FOREIGN KEY (product_id) REFERENCES products(product_id)
);
"""

SCHEMA_DESCRIPTION = """Tables in SQLite:
1. customers(customer_id, name, city, tier) -- tier in ('bronze', 'silver', 'gold')
2. products(product_id, name, category, unit_price)
3. orders(order_id, customer_id, order_date, status) -- order_date 'YYYY-MM-DD', status in ('completed', 'cancelled', 'pending')
4. order_items(item_id, order_id, product_id, quantity, discount_pct) -- discount_pct is 0..30 (percentage, e.g. 10 means 10% off)

Note: Line item net revenue = quantity * unit_price * (1.0 - discount_pct / 100.0).
Return ONLY a single SQLite SELECT (or WITH) query. Do not include explanations."""


@dataclass
class TaskSpec:
    task_id: str
    difficulty: str
    question: str
    reference_sql: str
    order_sensitive: bool = False


def _populate_db(conn: sqlite3.Connection, rng: random.Random) -> None:
    conn.executescript(SCHEMA_SQL)

    cities = ["Hanoi", "HCMC", "Da Nang", "Can Tho"]
    tiers = ["bronze", "silver", "gold"]
    first_names = ["An", "Binh", "Chi", "Dung", "Giang", "Ha", "Khanh", "Linh", "Minh", "Nam", "Phuong", "Trang"]
    last_names = ["Nguyen", "Tran", "Le", "Pham", "Hoang", "Vo"]

    customers = []
    for cid in range(1, 16):
        name = f"{rng.choice(last_names)} {rng.choice(first_names)} {cid}"
        customers.append((cid, name, rng.choice(cities), rng.choice(tiers)))
    conn.executemany("INSERT INTO customers VALUES (?, ?, ?, ?)", customers)

    categories = ["Electronics", "Books", "Home", "Fashion"]
    products = []
    for pid in range(1, 13):
        cat = categories[(pid - 1) % len(categories)]
        price = round(rng.uniform(10.0, 200.0), 2)
        products.append((pid, f"{cat}_Item_{pid}", cat, price))
    conn.executemany("INSERT INTO products VALUES (?, ?, ?, ?)", products)

    statuses = ["completed", "completed", "completed", "cancelled", "pending"]
    orders = []
    for oid in range(1, 41):
        # Leave customer 15 with fewer/no orders sometimes to test LEFT JOIN
        cid = rng.randint(1, 14) if rng.random() < 0.92 else 15
        month = rng.randint(1, 6)
        day = rng.randint(1, 28)
        orders.append((oid, cid, f"2026-{month:02d}-{day:02d}", rng.choice(statuses)))
    conn.executemany("INSERT INTO orders VALUES (?, ?, ?, ?)", orders)

    items = []
    iid = 1
    for oid in range(1, 41):
        for _ in range(rng.randint(1, 4)):
            pid = rng.randint(1, 12)
            qty = rng.randint(1, 5)
            disc = rng.choice([0.0, 5.0, 10.0, 15.0, 20.0])
            items.append((iid, oid, pid, qty, disc))
            iid += 1
    conn.executemany("INSERT INTO order_items VALUES (?, ?, ?, ?, ?)", items)
    conn.commit()


def _build_task_bank(rng: random.Random) -> list[TaskSpec]:
    city = rng.choice(["Hanoi", "HCMC", "Da Nang", "Can Tho"])
    tier = rng.choice(["bronze", "silver", "gold"])
    category = rng.choice(["Electronics", "Books", "Home", "Fashion"])
    month_num = rng.randint(1, 6)
    month_str = f"2026-{month_num:02d}"
    min_orders = rng.randint(2, 3)

    return [
        TaskSpec(
            task_id="count_by_city",
            difficulty="easy",
            question="Count how many customers live in each city. Return (city, customer_count) ordered by customer_count DESC, city ASC.",
            reference_sql="""
                SELECT city, COUNT(*) AS customer_count
                FROM customers
                GROUP BY city
                ORDER BY customer_count DESC, city ASC
            """,
            order_sensitive=True,
        ),
        TaskSpec(
            task_id="completed_orders_month",
            difficulty="easy",
            question=f"List order_id and order_date of all 'completed' orders in {month_str}, ordered by order_id ASC.",
            reference_sql=f"""
                SELECT order_id, order_date
                FROM orders
                WHERE status = 'completed' AND order_date LIKE '{month_str}-%'
                ORDER BY order_id ASC
            """,
            order_sensitive=True,
        ),
        TaskSpec(
            task_id="top3_products_qty",
            difficulty="medium",
            question="Find the top 3 products by total quantity sold across 'completed' orders. Return (product_id, name, total_qty) ordered by total_qty DESC, product_id ASC.",
            reference_sql="""
                SELECT p.product_id, p.name, SUM(oi.quantity) AS total_qty
                FROM products p
                JOIN order_items oi ON p.product_id = oi.product_id
                JOIN orders o ON oi.order_id = o.order_id
                WHERE o.status = 'completed'
                GROUP BY p.product_id, p.name
                ORDER BY total_qty DESC, p.product_id ASC
                LIMIT 3
            """,
            order_sensitive=True,
        ),
        TaskSpec(
            task_id="customer_net_spend_city",
            difficulty="medium",
            question=f"For customers in '{city}', compute their total net revenue from 'completed' orders (including 0 for customers with no completed orders). Return (customer_id, name, ROUND(total_spend, 2)) ordered by customer_id ASC.",
            reference_sql=f"""
                SELECT c.customer_id, c.name,
                       ROUND(COALESCE(SUM(CASE WHEN o.status = 'completed'
                           THEN oi.quantity * p.unit_price * (1.0 - oi.discount_pct / 100.0)
                           ELSE 0 END), 0.0), 2) AS total_spend
                FROM customers c
                LEFT JOIN orders o ON c.customer_id = o.customer_id
                LEFT JOIN order_items oi ON o.order_id = oi.order_id
                LEFT JOIN products p ON oi.product_id = p.product_id
                WHERE c.city = '{city}'
                GROUP BY c.customer_id, c.name
                ORDER BY c.customer_id ASC
            """,
            order_sensitive=True,
        ),
        TaskSpec(
            task_id="tier_having_orders",
            difficulty="medium",
            question=f"Find customers of tier '{tier}' who have at least {min_orders} 'completed' orders. Return (customer_id, name, completed_count) ordered by completed_count DESC, customer_id ASC.",
            reference_sql=f"""
                SELECT c.customer_id, c.name, COUNT(o.order_id) AS completed_count
                FROM customers c
                JOIN orders o ON c.customer_id = o.customer_id
                WHERE c.tier = '{tier}' AND o.status = 'completed'
                GROUP BY c.customer_id, c.name
                HAVING COUNT(o.order_id) >= {min_orders}
                ORDER BY completed_count DESC, c.customer_id ASC
            """,
            order_sensitive=True,
        ),
        TaskSpec(
            task_id="category_revenue_share",
            difficulty="hard",
            question="For each product category, compute total net revenue from 'completed' orders and its percentage share of total completed net revenue (rounded to 2 decimals). Return (category, ROUND(revenue, 2), ROUND(share_pct, 2)) ordered by revenue DESC, category ASC.",
            reference_sql="""
                WITH cat_rev AS (
                    SELECT p.category,
                           SUM(oi.quantity * p.unit_price * (1.0 - oi.discount_pct / 100.0)) AS revenue
                    FROM products p
                    JOIN order_items oi ON p.product_id = oi.product_id
                    JOIN orders o ON oi.order_id = o.order_id
                    WHERE o.status = 'completed'
                    GROUP BY p.category
                ),
                tot AS (
                    SELECT SUM(revenue) AS total_rev FROM cat_rev
                )
                SELECT c.category,
                       ROUND(c.revenue, 2) AS revenue,
                       ROUND(100.0 * c.revenue / t.total_rev, 2) AS share_pct
                FROM cat_rev c, tot t
                ORDER BY c.revenue DESC, c.category ASC
            """,
            order_sensitive=True,
        ),
        TaskSpec(
            task_id="above_avg_order_value",
            difficulty="hard",
            question="Find all 'completed' orders whose net order total is strictly greater than the average net order total of all 'completed' orders. Return (order_id, ROUND(order_total, 2)) ordered by order_total DESC, order_id ASC.",
            reference_sql="""
                WITH order_totals AS (
                    SELECT o.order_id,
                           SUM(oi.quantity * p.unit_price * (1.0 - oi.discount_pct / 100.0)) AS order_total
                    FROM orders o
                    JOIN order_items oi ON o.order_id = oi.order_id
                    JOIN products p ON oi.product_id = p.product_id
                    WHERE o.status = 'completed'
                    GROUP BY o.order_id
                )
                SELECT order_id, ROUND(order_total, 2) AS order_total
                FROM order_totals
                WHERE order_total > (SELECT AVG(order_total) FROM order_totals)
                ORDER BY order_total DESC, order_id ASC
            """,
            order_sensitive=True,
        ),
        TaskSpec(
            task_id="never_ordered_category",
            difficulty="hard",
            question=f"Find customers who have NEVER placed a 'completed' order containing any product in category '{category}'. Return (customer_id, name) ordered by customer_id ASC.",
            reference_sql=f"""
                SELECT c.customer_id, c.name
                FROM customers c
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM orders o
                    JOIN order_items oi ON o.order_id = oi.order_id
                    JOIN products p ON oi.product_id = p.product_id
                    WHERE o.customer_id = c.customer_id
                      AND o.status = 'completed'
                      AND p.category = '{category}'
                )
                ORDER BY c.customer_id ASC
            """,
            order_sensitive=True,
        ),
        TaskSpec(
            task_id="top_customer_per_city",
            difficulty="hard",
            question="For each city, find the customer(s) with the highest total net revenue from 'completed' orders (use DENSE_RANK; if a city has ties, return all tied top customers). Return (city, customer_id, name, ROUND(total_spend, 2)) ordered by city ASC, customer_id ASC.",
            reference_sql="""
                WITH cust_spend AS (
                    SELECT c.city, c.customer_id, c.name,
                           SUM(oi.quantity * p.unit_price * (1.0 - oi.discount_pct / 100.0)) AS total_spend
                    FROM customers c
                    JOIN orders o ON c.customer_id = o.customer_id
                    JOIN order_items oi ON o.order_id = oi.order_id
                    JOIN products p ON oi.product_id = p.product_id
                    WHERE o.status = 'completed'
                    GROUP BY c.city, c.customer_id, c.name
                ),
                ranked AS (
                    SELECT *, DENSE_RANK() OVER (PARTITION BY city ORDER BY total_spend DESC) AS rnk
                    FROM cust_spend
                )
                SELECT city, customer_id, name, ROUND(total_spend, 2) AS total_spend
                FROM ranked
                WHERE rnk = 1
                ORDER BY city ASC, customer_id ASC
            """,
            order_sensitive=True,
        ),
        TaskSpec(
            task_id="copurchased_product_pairs",
            difficulty="hard",
            question="Find pairs of distinct products (p1_id < p2_id) that were bought together in at least 2 different 'completed' orders. Return (p1_id, p2_id, together_order_count) ordered by together_order_count DESC, p1_id ASC, p2_id ASC.",
            reference_sql="""
                SELECT oi1.product_id AS p1_id,
                       oi2.product_id AS p2_id,
                       COUNT(DISTINCT oi1.order_id) AS together_order_count
                FROM order_items oi1
                JOIN order_items oi2
                  ON oi1.order_id = oi2.order_id
                 AND oi1.product_id < oi2.product_id
                JOIN orders o ON oi1.order_id = o.order_id
                WHERE o.status = 'completed'
                GROUP BY oi1.product_id, oi2.product_id
                HAVING COUNT(DISTINCT oi1.order_id) >= 2
                ORDER BY together_order_count DESC, p1_id ASC, p2_id ASC
            """,
            order_sensitive=True,
        ),
        TaskSpec(
            task_id="monthly_running_revenue",
            difficulty="hard",
            question="Compute monthly net revenue from 'completed' orders (month formatted as 'YYYY-MM') and the cumulative running total across months. Return (month, ROUND(monthly_rev, 2), ROUND(running_rev, 2)) ordered by month ASC.",
            reference_sql="""
                WITH monthly AS (
                    SELECT SUBSTR(o.order_date, 1, 7) AS month,
                           SUM(oi.quantity * p.unit_price * (1.0 - oi.discount_pct / 100.0)) AS monthly_rev
                    FROM orders o
                    JOIN order_items oi ON o.order_id = oi.order_id
                    JOIN products p ON oi.product_id = p.product_id
                    WHERE o.status = 'completed'
                    GROUP BY SUBSTR(o.order_date, 1, 7)
                )
                SELECT month,
                       ROUND(monthly_rev, 2) AS monthly_rev,
                       ROUND(SUM(monthly_rev) OVER (ORDER BY month ASC), 2) AS running_rev
                FROM monthly
                ORDER BY month ASC
            """,
            order_sensitive=True,
        ),
        TaskSpec(
            task_id="only_cancelled_or_pending",
            difficulty="hard",
            question="Find customers who have placed at least 1 order, yet have ZERO 'completed' orders, along with their total number of orders. Return (customer_id, name, total_orders) ordered by customer_id ASC.",
            reference_sql="""
                SELECT c.customer_id, c.name, COUNT(o.order_id) AS total_orders
                FROM customers c
                JOIN orders o ON c.customer_id = o.customer_id
                GROUP BY c.customer_id, c.name
                HAVING SUM(CASE WHEN o.status = 'completed' THEN 1 ELSE 0 END) = 0
                ORDER BY c.customer_id ASC
            """,
            order_sensitive=True,
        ),
        TaskSpec(
            task_id="discount_leakage_orders",
            difficulty="hard",
            question="Find 'completed' orders where total discount amount (gross minus net) is at least 15% of the order's gross revenue AND the order has at least 2 distinct products. Return (order_id, ROUND(gross_rev, 2), ROUND(net_rev, 2)) ordered by order_id ASC.",
            reference_sql="""
                SELECT o.order_id,
                       ROUND(SUM(oi.quantity * p.unit_price), 2) AS gross_rev,
                       ROUND(SUM(oi.quantity * p.unit_price * (1.0 - oi.discount_pct / 100.0)), 2) AS net_rev
                FROM orders o
                JOIN order_items oi ON o.order_id = oi.order_id
                JOIN products p ON oi.product_id = p.product_id
                WHERE o.status = 'completed'
                GROUP BY o.order_id
                HAVING COUNT(DISTINCT oi.product_id) >= 2
                   AND SUM(oi.quantity * p.unit_price * (oi.discount_pct / 100.0)) >= 0.15 * SUM(oi.quantity * p.unit_price)
                ORDER BY o.order_id ASC
            """,
            order_sensitive=True,
        ),
    ]


def reset(seed: int) -> dict[str, Any]:
    """Build deterministic DB and pick a task for this seed."""
    rng = random.Random(seed)
    conn = sqlite3.connect(":memory:")
    _populate_db(conn, rng)
    tasks = _build_task_bank(rng)
    task = tasks[seed % len(tasks)]
    return {
        "seed": seed,
        "conn": conn,
        "task": task,
        "prompt": f"{SCHEMA_DESCRIPTION}\n\nTask: {task.question}",
    }


def extract_sql(raw_output: str) -> tuple[str | None, str | None]:
    """Extract a single SQL statement from model output. Returns (sql, error)."""
    if not raw_output or not raw_output.strip():
        return None, "empty_output"

    text = raw_output.strip()
    fence_match = re.search(r"```[a-zA-Z0-9_-]*\s*(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()

    # Strip trailing semicolon only; reject multiple statements
    text = re.sub(r";\s*$", "", text).strip()
    if ";" in text:
        return None, "multiple_statements_not_allowed"

    first_token = text.split(None, 1)[0].upper() if text else ""
    if first_token not in {"SELECT", "WITH"}:
        return None, f"forbidden_statement_type:{first_token}"

    return text, None


def _readonly_authorizer(action: int, arg1: str | None, arg2: str | None, db_name: str | None, trigger_name: str | None) -> int:
    allowed = {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
    }
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


def _execute_safe(conn: sqlite3.Connection, sql: str, step_limit: int = 200_000) -> tuple[list[tuple[Any, ...]] | None, str | None]:
    steps = 0

    def progress() -> int:
        nonlocal steps
        steps += 1000
        return 1 if steps > step_limit else 0

    conn.set_authorizer(_readonly_authorizer)
    conn.set_progress_handler(progress, 1000)
    try:
        cur = conn.execute(sql)
        rows = cur.fetchall()
        return rows, None
    except sqlite3.OperationalError as exc:
        msg = str(exc).lower()
        if "interrupted" in msg:
            return None, "query_timeout_step_limit"
        if "not authorized" in msg:
            return None, "unauthorized_sql_operation"
        return None, f"sql_operational_error:{exc}"
    except sqlite3.Error as exc:
        return None, f"sql_error:{exc}"
    finally:
        conn.set_authorizer(None)
        conn.set_progress_handler(None, 0)


def _normalize_cell(val: Any) -> Any:
    if isinstance(val, bool):
        return int(val)
    if isinstance(val, int):
        return float(val)
    if isinstance(val, float):
        return round(val, 2)
    return val


def _normalize_rows(rows: list[tuple[Any, ...]]) -> list[tuple[Any, ...]]:
    return [tuple(_normalize_cell(v) for v in row) for row in rows]


def verify(seed: int, model_output: str) -> dict[str, Any]:
    """Verify model SQL output against reference SQL on the deterministic DB."""
    env = reset(seed)
    conn: sqlite3.Connection = env["conn"]
    task: TaskSpec = env["task"]

    try:
        ref_rows_raw, ref_err = _execute_safe(conn, task.reference_sql)
        if ref_err or ref_rows_raw is None:
            return {"passed": False, "reason": f"reference_error:{ref_err}", "task_id": task.task_id}

        sql, extract_err = extract_sql(model_output)
        if extract_err or sql is None:
            return {"passed": False, "reason": extract_err, "task_id": task.task_id}

        model_rows_raw, exec_err = _execute_safe(conn, sql)
        if exec_err or model_rows_raw is None:
            return {"passed": False, "reason": exec_err, "task_id": task.task_id}

        ref_rows = _normalize_rows(ref_rows_raw)
        model_rows = _normalize_rows(model_rows_raw)

        if len(model_rows) != len(ref_rows):
            return {
                "passed": False,
                "reason": f"row_count_mismatch:got_{len(model_rows)}_expected_{len(ref_rows)}",
                "task_id": task.task_id,
            }

        if ref_rows and model_rows and len(model_rows[0]) != len(ref_rows[0]):
            return {
                "passed": False,
                "reason": f"col_count_mismatch:got_{len(model_rows[0])}_expected_{len(ref_rows[0])}",
                "task_id": task.task_id,
            }

        if task.order_sensitive:
            ok = model_rows == ref_rows
            reason = "PASS" if ok else "row_values_or_order_mismatch"
        else:
            ok = Counter(model_rows) == Counter(ref_rows)
            reason = "PASS" if ok else "row_values_mismatch"

        return {
            "passed": ok,
            "reason": reason,
            "task_id": task.task_id,
            "difficulty": task.difficulty,
            "extracted_sql": sql,
            "num_rows": len(model_rows),
        }
    finally:
        conn.close()
