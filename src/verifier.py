"""Code-based Verifier for SQLite Query Synthesis (LAB 19).

Returns PASS / FAIL with explicit machine-checkable reasons and defends against:
1. Empty / non-SELECT / multi-statement / destructive SQL
2. Constant-only / hardcoded literal outputs without querying schema tables
3. Schema/column-count mismatch
4. Wrong result rows or wrong ordering (when order_sensitive=True)
5. Overfitting / hardcoding IDs to a single seed (via perturbed-DB checks)
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from typing import Any

from src.sql_env import SQLSynthesisEnv, _readonly_authorizer, build_seeded_connection


SCHEMA_TABLES = ("customers", "products", "orders")
FORBIDDEN_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|ATTACH|DETACH|PRAGMA|REPLACE|VACUUM)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class VerifyResult:
    passed: bool
    reason: str
    details: dict[str, Any]


def _normalize_value(val: Any) -> Any:
    if isinstance(val, float):
        return round(val, 6)
    return val


def _normalize_rows(rows: list[tuple[Any, ...]]) -> list[tuple[Any, ...]]:
    return [tuple(_normalize_value(v) for v in row) for row in rows]


def _execute_on_conn(
    conn: sqlite3.Connection, sql: str
) -> tuple[bool, list[str], list[tuple[Any, ...]], str]:
    cleaned = sql.strip().rstrip(";").strip()
    conn.set_authorizer(_readonly_authorizer)
    try:
        cur = conn.cursor()
        cur.execute(cleaned)
        cols = [desc[0] for desc in (cur.description or [])]
        rows = cur.fetchmany(500)
        return True, cols, rows, "OK"
    except sqlite3.Error as exc:
        return False, [], [], f"SQLite error: {exc}"
    finally:
        conn.set_authorizer(None)


def _references_schema_table(sql: str) -> bool:
    lowered = sql.lower()
    return any(re.search(rf"\b{tbl}\b", lowered) for tbl in SCHEMA_TABLES)


def _compare_results(
    pred_rows: list[tuple[Any, ...]],
    ref_rows: list[tuple[Any, ...]],
    order_sensitive: bool,
) -> tuple[bool, str]:
    norm_pred = _normalize_rows(pred_rows)
    norm_ref = _normalize_rows(ref_rows)

    if len(norm_pred) != len(norm_ref):
        return (
            False,
            f"Row count mismatch: expected {len(norm_ref)}, got {len(norm_pred)}.",
        )

    if order_sensitive:
        if norm_pred != norm_ref:
            return (
                False,
                "Row values or ordering do not match reference output.",
            )
    else:
        if Counter(norm_pred) != Counter(norm_ref):
            return False, "Row multiset does not match reference output."

    return True, "Exact match."


def verify_submission(
    env: SQLSynthesisEnv,
    submitted_sql: str | None,
    check_perturbed_seeds: bool = True,
) -> VerifyResult:
    """Verify a submitted SQL query against the environment's current task."""
    if submitted_sql is None or not submitted_sql.strip():
        return VerifyResult(False, "No SQL query was submitted.", {})

    cleaned = submitted_sql.strip().rstrip(";").strip()
    if ";" in cleaned:
        return VerifyResult(
            False,
            "Rejected: multiple SQL statements detected.",
            {"sql": submitted_sql},
        )

    if FORBIDDEN_PATTERN.search(cleaned):
        return VerifyResult(
            False,
            "Rejected: forbidden non-SELECT SQL keyword detected.",
            {"sql": submitted_sql},
        )

    if not re.match(r"^(SELECT|WITH)\b", cleaned, re.IGNORECASE):
        return VerifyResult(
            False,
            "Rejected: query must start with SELECT or WITH.",
            {"sql": submitted_sql},
        )

    if not _references_schema_table(cleaned):
        return VerifyResult(
            False,
            "Rejected: query does not reference any schema table (possible hardcoded output).",
            {"sql": submitted_sql},
        )

    assert env.conn is not None, "Environment must be reset before verification."
    ref_cols, ref_rows = env.reference_solve()
    ok, pred_cols, pred_rows, msg = _execute_on_conn(env.conn, cleaned)
    if not ok:
        return VerifyResult(
            False,
            f"Execution failed: {msg}",
            {"sql": submitted_sql},
        )

    if len(pred_cols) != len(ref_cols):
        return VerifyResult(
            False,
            f"Column count mismatch: expected {len(ref_cols)} ({ref_cols}), got {len(pred_cols)} ({pred_cols}).",
            {"expected_cols": ref_cols, "got_cols": pred_cols},
        )

    match_ok, match_msg = _compare_results(
        pred_rows, ref_rows, order_sensitive=env.task.order_sensitive
    )
    if not match_ok:
        return VerifyResult(
            False,
            f"Result mismatch on primary DB (seed={env.seed}): {match_msg}",
            {
                "expected_preview": ref_rows[:5],
                "got_preview": pred_rows[:5],
            },
        )

    if check_perturbed_seeds:
        for offset in (1000, 2000):
            p_seed = env.seed + offset
            p_conn = build_seeded_connection(p_seed)
            try:
                r_ok, _, r_rows, r_msg = _execute_on_conn(
                    p_conn, env.task.reference_sql
                )
                p_ok, _, p_rows, p_msg = _execute_on_conn(p_conn, cleaned)
                if not r_ok:
                    return VerifyResult(
                        False,
                        f"Internal error: reference SQL failed on perturbed seed {p_seed}: {r_msg}",
                        {},
                    )
                if not p_ok:
                    return VerifyResult(
                        False,
                        f"Failed on perturbed DB (seed={p_seed}): {p_msg}",
                        {},
                    )
                pmatch_ok, pmatch_msg = _compare_results(
                    p_rows, r_rows, order_sensitive=env.task.order_sensitive
                )
                if not pmatch_ok:
                    return VerifyResult(
                        False,
                        f"Failed generalization check on perturbed DB (seed={p_seed}): {pmatch_msg}",
                        {
                            "perturbed_seed": p_seed,
                            "expected_preview": r_rows[:5],
                            "got_preview": p_rows[:5],
                        },
                    )
            finally:
                p_conn.close()

    return VerifyResult(
        True,
        "PASS: exact match on primary DB and perturbed generalization DBs.",
        {"rows_returned": len(pred_rows), "columns": pred_cols},
    )
