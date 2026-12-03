"""SQLite Query Synthesis Environment for LAB 19.

Provides a deterministic, self-contained SQLite environment with:
- reset(seed): creates an in-memory DB with deterministic data and selects a task
- actions: inspect_schema, run_sql, submit
- step(action): executes an action in read-only mode and returns observation
- reference_solve(): runs the ground-truth SQL query to verify task solvability
"""

from __future__ import annotations

import random
import sqlite3
from dataclasses import dataclass, field
from typing import Any


SCHEMA_SQL = """
CREATE TABLE customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    tier TEXT NOT NULL
);

CREATE TABLE products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price INTEGER NOT NULL
);

CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    status TEXT NOT NULL,
    order_month TEXT NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES customers(id),
    FOREIGN KEY (product_id) REFERENCES products(id)
);
"""


@dataclass(frozen=True)
class SQLTask:
    task_id: str
    difficulty: str
    question: str
    reference_sql: str
    order_sensitive: bool = False


TASKS: list[SQLTask] = [
    SQLTask(
        task_id="completed_spend_by_customer",
        difficulty="medium",
        question=(
            "List each customer's name and their total spending on 'completed' orders "
            "(sum of quantity * price). Only include customers with total spending > 0, "
            "ordered by total spending descending, then customer name ascending."
        ),
        reference_sql=(
            "SELECT c.name, SUM(o.quantity * p.price) AS total_spend "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "JOIN products p ON p.id = o.product_id "
            "WHERE o.status = 'completed' "
            "GROUP BY c.id, c.name "
            "HAVING SUM(o.quantity * p.price) > 0 "
            "ORDER BY total_spend DESC, c.name ASC"
        ),
        order_sensitive=True,
    ),
    SQLTask(
        task_id="zero_completed_customers",
        difficulty="medium",
        question=(
            "Find the names of customers who have NO 'completed' orders at all "
            "(either no orders, or only 'cancelled'/'pending' orders). "
            "Order by customer name ascending."
        ),
        reference_sql=(
            "SELECT c.name "
            "FROM customers c "
            "LEFT JOIN orders o ON o.customer_id = c.id AND o.status = 'completed' "
            "WHERE o.id IS NULL "
            "ORDER BY c.name ASC"
        ),
        order_sensitive=True,
    ),
    SQLTask(
        task_id="top_category_by_city",
        difficulty="medium",
        question=(
            "For each city, count the number of 'completed' orders and total quantity sold. "
            "Only include cities with at least 2 completed orders, ordered by completed order count descending, then city ascending."
        ),
        reference_sql=(
            "SELECT c.city, COUNT(o.id) AS completed_orders, SUM(o.quantity) AS total_qty "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "WHERE o.status = 'completed' "
            "GROUP BY c.city "
            "HAVING COUNT(o.id) >= 2 "
            "ORDER BY completed_orders DESC, c.city ASC"
        ),
        order_sensitive=True,
    ),
    SQLTask(
        task_id="category_revenue_share",
        difficulty="medium",
        question=(
            "Compute total completed revenue (quantity * price) per product category. "
            "Include categories with 0 completed revenue using LEFT JOIN. "
            "Order by revenue descending, then category ascending."
        ),
        reference_sql=(
            "SELECT p.category, COALESCE(SUM(CASE WHEN o.status = 'completed' THEN o.quantity * p.price ELSE 0 END), 0) AS revenue "
            "FROM products p "
            "LEFT JOIN orders o ON o.product_id = p.id "
            "GROUP BY p.category "
            "ORDER BY revenue DESC, p.category ASC"
        ),
        order_sensitive=True,
    ),
    SQLTask(
        task_id="repeat_vip_buyers",
        difficulty="medium",
        question=(
            "Find 'VIP' tier customers who placed at least 2 'completed' orders. "
            "Return customer name and their completed order count, ordered by count descending, then name ascending."
        ),
        reference_sql=(
            "SELECT c.name, COUNT(o.id) AS order_count "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "WHERE c.tier = 'VIP' AND o.status = 'completed' "
            "GROUP BY c.id, c.name "
            "HAVING COUNT(o.id) >= 2 "
            "ORDER BY order_count DESC, c.name ASC"
        ),
        order_sensitive=True,
    ),
    SQLTask(
        task_id="above_avg_price_orders",
        difficulty="medium",
        question=(
            "List distinct customer names who have a 'completed' order for a product "
            "whose price is strictly greater than the average product price. "
            "Order by customer name ascending."
        ),
        reference_sql=(
            "SELECT DISTINCT c.name "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "JOIN products p ON p.id = o.product_id "
            "WHERE o.status = 'completed' "
            "AND p.price > (SELECT AVG(price) FROM products) "
            "ORDER BY c.name ASC"
        ),
        order_sensitive=True,
    ),
]


FIRST_NAMES = [
    "An", "Binh", "Chi", "Dung", "Giang", "Ha", "Khanh", "Linh", "Minh", "Ngoc"
]
CITIES = ["Hanoi", "Danang", "HCMC", "Hue"]
TIERS = ["Standard", "VIP"]
PRODUCTS_POOL = [
    ("Keyboard", "Electronics", 50),
    ("Mouse", "Electronics", 25),
    ("Monitor", "Electronics", 200),
    ("Notebook", "Stationery", 10),
    ("Pen Set", "Stationery", 15),
    ("Desk Lamp", "Home", 45),
    ("Mug", "Home", 12),
    ("Backpack", "Accessories", 60),
]
STATUSES = ["completed", "completed", "completed", "cancelled", "pending"]
MONTHS = ["2026-01", "2026-02", "2026-03"]


def build_seeded_connection(seed: int) -> sqlite3.Connection:
    """Create a deterministic in-memory SQLite database populated from `seed`."""
    rng = random.Random(seed)
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA_SQL)

    num_customers = 6
    names = rng.sample(FIRST_NAMES, num_customers)
    for idx, name in enumerate(names, start=1):
        city = rng.choice(CITIES)
        tier = rng.choice(TIERS)
        conn.execute(
            "INSERT INTO customers (id, name, city, tier) VALUES (?, ?, ?, ?)",
            (idx, name, city, tier),
        )

    chosen_products = rng.sample(PRODUCTS_POOL, 6)
    for idx, (pname, cat, base_price) in enumerate(chosen_products, start=1):
        price = base_price + rng.choice([0, 5, 10])
        conn.execute(
            "INSERT INTO products (id, name, category, price) VALUES (?, ?, ?, ?)",
            (idx, pname, cat, price),
        )

    num_orders = 14
    for oid in range(1, num_orders + 1):
        # Leave at least customer #num_customers with fewer/no completed orders sometimes
        cid = rng.randint(1, num_customers)
        pid = rng.randint(1, len(chosen_products))
        qty = rng.randint(1, 4)
        status = rng.choice(STATUSES)
        month = rng.choice(MONTHS)
        conn.execute(
            "INSERT INTO orders (id, customer_id, product_id, quantity, status, order_month) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (oid, cid, pid, qty, status, month),
        )

    conn.commit()
    return conn


def _readonly_authorizer(
    action: int,
    arg1: str | None,
    arg2: str | None,
    db_name: str | None,
    trigger_name: str | None,
) -> int:
    """SQLite authorizer allowing only read-only SELECT operations."""
    allowed = {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
    }
    if action in allowed:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


@dataclass
class SQLSynthesisEnv:
    """Interactive environment for SQL synthesis on a small SQLite database."""

    max_steps: int = 5
    seed: int = 0
    task: SQLTask = field(init=False)
    conn: sqlite3.Connection | None = field(default=None, init=False, repr=False)
    steps_taken: int = field(default=0, init=False)
    done: bool = field(default=False, init=False)
    submitted_sql: str | None = field(default=None, init=False)
    trajectory: list[dict[str, Any]] = field(default_factory=list, init=False)

    def reset(self, seed: int = 0, task_index: int | None = None) -> dict[str, Any]:
        """Reset environment state deterministically for the given seed."""
        if self.conn is not None:
            self.conn.close()
        self.seed = seed
        self.conn = build_seeded_connection(seed)
        if task_index is None:
            idx = seed % len(TASKS)
        else:
            idx = task_index % len(TASKS)
        self.task = TASKS[idx]
        self.steps_taken = 0
        self.done = False
        self.submitted_sql = None
        self.trajectory = []

        return {
            "seed": self.seed,
            "task_id": self.task.task_id,
            "difficulty": self.task.difficulty,
            "question": self.task.question,
            "available_actions": ["inspect_schema", "run_sql", "submit"],
            "max_steps": self.max_steps,
        }

    def inspect_schema(self) -> dict[str, Any]:
        """Return table schemas and row counts."""
        assert self.conn is not None, "Call reset() before inspect_schema()."
        tables: dict[str, Any] = {}
        cur = self.conn.cursor()
        for table_name in ("customers", "products", "orders"):
            cols = cur.execute(f"PRAGMA table_info({table_name})").fetchall()
            count = cur.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
            tables[table_name] = {
                "columns": [{"name": c[1], "type": c[2]} for c in cols],
                "row_count": count,
            }
        return tables

    def execute_readonly(self, sql: str) -> tuple[bool, list[str], list[tuple[Any, ...]], str]:
        """Execute a single SELECT query with read-only authorizer."""
        assert self.conn is not None, "Call reset() before executing SQL."
        cleaned = sql.strip().rstrip(";").strip()
        if not cleaned:
            return False, [], [], "Empty SQL query."
        if ";" in cleaned:
            return False, [], [], "Multiple SQL statements are not allowed."

        self.conn.set_authorizer(_readonly_authorizer)
        try:
            cur = self.conn.cursor()
            cur.execute(cleaned)
            cols = [desc[0] for desc in (cur.description or [])]
            rows = cur.fetchmany(200)
            return True, cols, rows, "OK"
        except sqlite3.Error as exc:
            return False, [], [], f"SQLite error: {exc}"
        finally:
            self.conn.set_authorizer(None)

    def step(self, action: dict[str, Any]) -> dict[str, Any]:
        """Apply one agent action and update trajectory."""
        if self.done:
            return {"error": "Episode already finished.", "done": True}

        self.steps_taken += 1
        act_type = action.get("type", "")
        obs: dict[str, Any]

        if act_type == "inspect_schema":
            obs = {"type": "schema", "schema": self.inspect_schema()}
        elif act_type == "run_sql":
            sql = str(action.get("sql", ""))
            ok, cols, rows, msg = self.execute_readonly(sql)
            obs = {
                "type": "sql_result",
                "ok": ok,
                "columns": cols,
                "rows": rows[:10],
                "total_rows_previewed": len(rows),
                "message": msg,
            }
        elif act_type == "submit":
            sql = str(action.get("sql", ""))
            self.submitted_sql = sql
            self.done = True
            obs = {"type": "submitted", "sql": sql}
        else:
            obs = {"type": "invalid_action", "message": f"Unknown action: {act_type}"}

        if self.steps_taken >= self.max_steps and not self.done:
            self.done = True
            obs["truncated"] = True

        self.trajectory.append(
            {"step": self.steps_taken, "action": action, "observation": obs}
        )
        obs["steps_taken"] = self.steps_taken
        obs["done"] = self.done
        return obs

    def reference_solve(self) -> tuple[list[str], list[tuple[Any, ...]]]:
        """Execute the ground-truth reference SQL on the current DB."""
        ok, cols, rows, msg = self.execute_readonly(self.task.reference_sql)
        if not ok:
            raise RuntimeError(f"Reference SQL failed for {self.task.task_id}: {msg}")
        return cols, rows

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None
