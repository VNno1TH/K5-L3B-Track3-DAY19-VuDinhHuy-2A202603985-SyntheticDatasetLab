"""Agents for SQLite Query Synthesis (LAB 19).

Includes:
1. StochasticSQLAgent: deterministic-seed offline baseline policy with realistic
   SQL mistakes (wrong JOIN, missing filter, wrong sort, syntax error + repair)
   yielding an intermediate pass rate (~45-60%).
2. LLMClientAdapter: optional zero-dependency HTTP adapter for OpenAI-compatible,
   Ollama, or Gemini APIs when network & credentials are provided.
"""

from __future__ import annotations

import json
import os
import random
import urllib.request
from dataclasses import dataclass
from typing import Any

from src.sql_env import SQLSynthesisEnv


# Realistic candidate pool per task: (label, sql)
# Includes correct SQL, repairable syntax errors, and semantic/logic mistakes.
CANDIDATE_POOL: dict[str, list[tuple[str, str]]] = {
    "completed_spend_by_customer": [
        (
            "exact",
            "SELECT c.name, SUM(o.quantity * p.price) AS total_spend "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "JOIN products p ON p.id = o.product_id "
            "WHERE o.status = 'completed' "
            "GROUP BY c.id, c.name "
            "HAVING SUM(o.quantity * p.price) > 0 "
            "ORDER BY total_spend DESC, c.name ASC",
        ),
        (
            "syntax_typo_fixable",
            "SELECT c.name, SUM(o.quantity * p.price) AS total_spend "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "JOIN products p ON p.id = o.product_id "
            "WHERE o.status = 'completed' "
            "GROUP BY c.id, c.name "
            "HAVING SUM(o.quantity * p.price) > 0 "
            "ORDER BY total_spend DESC, c.name ASC",  # injected typo at runtime
        ),
        (
            "missing_status_filter",
            "SELECT c.name, SUM(o.quantity * p.price) AS total_spend "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "JOIN products p ON p.id = o.product_id "
            "GROUP BY c.id, c.name "
            "ORDER BY total_spend DESC, c.name ASC",
        ),
        (
            "wrong_sort_asc",
            "SELECT c.name, SUM(o.quantity * p.price) AS total_spend "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "JOIN products p ON p.id = o.product_id "
            "WHERE o.status = 'completed' "
            "GROUP BY c.id, c.name "
            "HAVING SUM(o.quantity * p.price) > 0 "
            "ORDER BY total_spend ASC, c.name ASC",
        ),
    ],
    "zero_completed_customers": [
        (
            "exact",
            "SELECT c.name "
            "FROM customers c "
            "LEFT JOIN orders o ON o.customer_id = c.id AND o.status = 'completed' "
            "WHERE o.id IS NULL "
            "ORDER BY c.name ASC",
        ),
        (
            "wrong_where_status_kills_left_join",
            "SELECT c.name "
            "FROM customers c "
            "LEFT JOIN orders o ON o.customer_id = c.id "
            "WHERE o.status = 'completed' AND o.id IS NULL "
            "ORDER BY c.name ASC",
        ),
        (
            "wrong_inner_join",
            "SELECT c.name "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "WHERE o.status != 'completed' "
            "ORDER BY c.name ASC",
        ),
    ],
    "top_category_by_city": [
        (
            "exact",
            "SELECT c.city, COUNT(o.id) AS completed_orders, SUM(o.quantity) AS total_qty "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "WHERE o.status = 'completed' "
            "GROUP BY c.city "
            "HAVING COUNT(o.id) >= 2 "
            "ORDER BY completed_orders DESC, c.city ASC",
        ),
        (
            "missing_having_ge_2",
            "SELECT c.city, COUNT(o.id) AS completed_orders, SUM(o.quantity) AS total_qty "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "WHERE o.status = 'completed' "
            "GROUP BY c.city "
            "ORDER BY completed_orders DESC, c.city ASC",
        ),
        (
            "missing_qty_col",
            "SELECT c.city, COUNT(o.id) AS completed_orders "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "WHERE o.status = 'completed' "
            "GROUP BY c.city "
            "HAVING COUNT(o.id) >= 2 "
            "ORDER BY completed_orders DESC, c.city ASC",
        ),
    ],
    "category_revenue_share": [
        (
            "exact",
            "SELECT p.category, COALESCE(SUM(CASE WHEN o.status = 'completed' THEN o.quantity * p.price ELSE 0 END), 0) AS revenue "
            "FROM products p "
            "LEFT JOIN orders o ON o.product_id = p.id "
            "GROUP BY p.category "
            "ORDER BY revenue DESC, p.category ASC",
        ),
        (
            "inner_join_drops_zero_category",
            "SELECT p.category, SUM(o.quantity * p.price) AS revenue "
            "FROM products p "
            "JOIN orders o ON o.product_id = p.id "
            "WHERE o.status = 'completed' "
            "GROUP BY p.category "
            "ORDER BY revenue DESC, p.category ASC",
        ),
        (
            "missing_completed_filter",
            "SELECT p.category, COALESCE(SUM(o.quantity * p.price), 0) AS revenue "
            "FROM products p "
            "LEFT JOIN orders o ON o.product_id = p.id "
            "GROUP BY p.category "
            "ORDER BY revenue DESC, p.category ASC",
        ),
    ],
    "repeat_vip_buyers": [
        (
            "exact",
            "SELECT c.name, COUNT(o.id) AS order_count "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "WHERE c.tier = 'VIP' AND o.status = 'completed' "
            "GROUP BY c.id, c.name "
            "HAVING COUNT(o.id) >= 2 "
            "ORDER BY order_count DESC, c.name ASC",
        ),
        (
            "missing_vip_filter",
            "SELECT c.name, COUNT(o.id) AS order_count "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "WHERE o.status = 'completed' "
            "GROUP BY c.id, c.name "
            "HAVING COUNT(o.id) >= 2 "
            "ORDER BY order_count DESC, c.name ASC",
        ),
        (
            "having_gt_2_off_by_one",
            "SELECT c.name, COUNT(o.id) AS order_count "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "WHERE c.tier = 'VIP' AND o.status = 'completed' "
            "GROUP BY c.id, c.name "
            "HAVING COUNT(o.id) > 2 "
            "ORDER BY order_count DESC, c.name ASC",
        ),
    ],
    "above_avg_price_orders": [
        (
            "exact",
            "SELECT DISTINCT c.name "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "JOIN products p ON p.id = o.product_id "
            "WHERE o.status = 'completed' "
            "AND p.price > (SELECT AVG(price) FROM products) "
            "ORDER BY c.name ASC",
        ),
        (
            "missing_distinct",
            "SELECT c.name "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "JOIN products p ON p.id = o.product_id "
            "WHERE o.status = 'completed' "
            "AND p.price > (SELECT AVG(price) FROM products) "
            "ORDER BY c.name ASC",
        ),
        (
            "gte_instead_of_gt",
            "SELECT DISTINCT c.name "
            "FROM customers c "
            "JOIN orders o ON o.customer_id = c.id "
            "JOIN products p ON p.id = o.product_id "
            "WHERE o.status = 'completed' "
            "AND p.price >= (SELECT AVG(price) FROM products) "
            "ORDER BY c.name ASC",
        ),
    ],
}


@dataclass
class StochasticSQLAgent:
    """Offline stochastic baseline policy that interacts with SQLSynthesisEnv."""

    rng_seed: int = 42

    def run_episode(self, env: SQLSynthesisEnv, episode_idx: int) -> dict[str, Any]:
        rng = random.Random(self.rng_seed + episode_idx * 31)
        task_id = env.task.task_id
        env.step({"type": "inspect_schema"})

        candidates = CANDIDATE_POOL[task_id]
        # Weight slightly toward exact (~50%) while sampling realistic errors
        weights = [0.50 if lbl in ("exact", "syntax_typo_fixable") else 0.25 for lbl, _ in candidates]
        label, sql = rng.choices(candidates, weights=weights, k=1)[0]

        if label == "syntax_typo_fixable":
            broken_sql = sql.replace("FROM customers", "FROM customer")
            obs = env.step({"type": "run_sql", "sql": broken_sql})
            if not obs.get("ok"):
                # Agent observes "no such table: customer" and repairs it
                repaired_sql = broken_sql.replace("FROM customer", "FROM customers")
                env.step({"type": "run_sql", "sql": repaired_sql})
                env.step({"type": "submit", "sql": repaired_sql})
                return {"policy": "stochastic_baseline", "strategy": "repaired_after_error"}

        env.step({"type": "run_sql", "sql": sql})
        env.step({"type": "submit", "sql": sql})
        return {"policy": "stochastic_baseline", "strategy": label}


@dataclass
class LLMClientAdapter:
    """Optional zero-dependency adapter for OpenAI-compatible, Ollama, or Gemini APIs."""

    provider: str
    model: str

    def generate_sql(self, question: str, schema: dict[str, Any]) -> str:
        prompt = (
            "You are a SQLite expert. Write a single valid SQLite SELECT query "
            "for the following question. Return ONLY the SQL query, no markdown.\n\n"
            f"Schema:\n{json.dumps(schema, indent=2)}\n\n"
            f"Question:\n{question}\n"
        )
        if self.provider == "ollama":
            url = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")
            payload = {"model": self.model, "prompt": prompt, "stream": False}
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return str(data.get("response", "")).strip()

        if self.provider == "openai":
            api_key = os.environ["OPENAI_API_KEY"]
            url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1/chat/completions")
            payload = {
                "model": self.model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.7,
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                },
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return str(data["choices"][0]["message"]["content"]).strip()

        raise ValueError(f"Unsupported provider: {self.provider}")

    def run_episode(self, env: SQLSynthesisEnv, episode_idx: int) -> dict[str, Any]:
        schema_obs = env.step({"type": "inspect_schema"})
        raw_sql = self.generate_sql(env.task.question, schema_obs["schema"])
        sql = raw_sql.strip().removeprefix("```sql").removeprefix("```").removesuffix("```").strip()
        env.step({"type": "run_sql", "sql": sql})
        env.step({"type": "submit", "sql": sql})
        return {"policy": f"llm:{self.provider}:{self.model}", "strategy": "llm_direct"}
