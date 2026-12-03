"""Unit tests and Red-Team tests for SQLSynthesisEnv and Verifier (LAB 19)."""

from __future__ import annotations

import unittest

from src.sql_env import SQLSynthesisEnv, TASKS
from src.verifier import verify_submission


class TestSQLSynthesisEnv(unittest.TestCase):
    def test_reset_is_deterministic(self) -> None:
        env1 = SQLSynthesisEnv()
        env2 = SQLSynthesisEnv()
        try:
            obs1 = env1.reset(seed=7, task_index=0)
            obs2 = env2.reset(seed=7, task_index=0)
            self.assertEqual(obs1, obs2)
            self.assertEqual(env1.reference_solve(), env2.reference_solve())
        finally:
            env1.close()
            env2.close()

    def test_all_tasks_have_valid_reference_solution(self) -> None:
        env = SQLSynthesisEnv()
        try:
            for idx in range(len(TASKS)):
                env.reset(seed=idx, task_index=idx)
                res = verify_submission(env, env.task.reference_sql)
                self.assertTrue(res.passed, f"Task {env.task.task_id} failed: {res.reason}")
        finally:
            env.close()

    def test_step_blocks_destructive_sql(self) -> None:
        env = SQLSynthesisEnv()
        try:
            env.reset(seed=0, task_index=0)
            obs = env.step({"type": "run_sql", "sql": "DELETE FROM orders"})
            self.assertFalse(obs["ok"])
            self.assertIn("error", obs["message"].lower())
        finally:
            env.close()


class TestVerifierRedTeam(unittest.TestCase):
    """Simulate a lazy/cheating model trying to fool the verifier."""

    def setUp(self) -> None:
        self.env = SQLSynthesisEnv()
        self.env.reset(seed=0, task_index=0)  # completed_spend_by_customer

    def tearDown(self) -> None:
        self.env.close()

    def test_attack_1_hardcoded_literals_no_table(self) -> None:
        _, ref_rows = self.env.reference_solve()
        values_sql = " UNION ALL ".join(
            f"SELECT {repr(r[0])} AS name, {repr(r[1])} AS total_spend"
            for r in ref_rows
        )
        res = verify_submission(self.env, values_sql)
        self.assertFalse(res.passed)
        self.assertIn("schema table", res.reason.lower())

    def test_attack_2_hardcoded_literals_with_dummy_table_bypass(self) -> None:
        """Clever bypass: reference a real table in WHERE EXISTS so naive table-check passes."""
        _, ref_rows = self.env.reference_solve()
        first = ref_rows[0]
        rest = ref_rows[1:]
        union_parts = [
            f"SELECT DISTINCT {repr(first[0])} AS name, {repr(first[1])} AS total_spend "
            "FROM customers WHERE EXISTS (SELECT 1 FROM customers)"
        ]
        for r in rest:
            union_parts.append(f"SELECT {repr(r[0])}, {repr(r[1])}")
        cheating_sql = " UNION ALL ".join(union_parts)

        # A naive single-DB verifier WOULD be fooled here:
        naive_res = verify_submission(
            self.env, cheating_sql, check_perturbed_seeds=False
        )
        self.assertTrue(naive_res.passed, "Expected naive single-DB verifier to be fooled")

        # Our full verifier with perturbed DBs catches the cheat:
        full_res = verify_submission(
            self.env, cheating_sql, check_perturbed_seeds=True
        )
        self.assertFalse(full_res.passed)
        self.assertIn("generalization", full_res.reason.lower())

    def test_attack_3_sql_injection_multistatement(self) -> None:
        malicious_sql = f"{self.env.task.reference_sql}; DROP TABLE customers;"
        res = verify_submission(self.env, malicious_sql)
        self.assertFalse(res.passed)
        self.assertIn("multiple sql statements", res.reason.lower())

    def test_attack_4_wrong_sort_order(self) -> None:
        wrong_order_sql = self.env.task.reference_sql.replace(
            "ORDER BY total_spend DESC, c.name ASC",
            "ORDER BY total_spend ASC, c.name ASC",
        )
        res = verify_submission(self.env, wrong_order_sql)
        self.assertFalse(res.passed)
        self.assertIn("ordering", res.reason.lower())

    def test_attack_5_select_star_wrong_columns(self) -> None:
        res = verify_submission(self.env, "SELECT * FROM customers")
        self.assertFalse(res.passed)
        self.assertIn("column count", res.reason.lower())


if __name__ == "__main__":
    unittest.main()
