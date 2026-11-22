"""Tests for harness.verifier. Assumption: the test_cases branch uses SELECT-only
predicted SQL so `conn.rollback()` is a no-op in the default sqlite3 isolation mode."""
from __future__ import annotations
import os
import sqlite3
import tempfile
import unittest

from harness.verifier import LiveSQLBenchVerifier


class TestLiveSQLBenchVerifier(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.tmpdir.name, "toy.sqlite")
        conn = sqlite3.connect(cls.db_path)
        try:
            conn.executescript(
                "CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT);"
                "INSERT INTO t (id, name) VALUES (1, 'a'), (2, 'b');"
            )
            conn.commit()
        finally:
            conn.close()
        cls.verifier = LiveSQLBenchVerifier()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    def _base_task(self, **overrides: object) -> dict:
        task = {
            "task_id": "toy",
            "question": "q",
            "schema": "",
            "db_path": self.db_path,
            "hkb": "",
            "dialect": "sqlite",
            "gold_sql": None,
            "test_cases": [],
        }
        task.update(overrides)
        return task

    # --- test_cases mode -------------------------------------------------

    def test_test_cases_pass_and_fail(self) -> None:
        task = self._base_task(test_cases=[{
            "setup": (
                "CREATE TABLE IF NOT EXISTS check_t (x INTEGER);"
                "INSERT INTO check_t (x) VALUES (1), (2);"
            ),
            "test_sql": "SELECT COUNT(*) FROM check_t",
            "expected": [[2]],
        }])
        ok = self.verifier.verify(task, "SELECT id FROM t")
        self.assertTrue(ok.passed, msg=ok.error)

        bad = self.verifier.verify(task, "SELECT * FROM missing_table")
        self.assertFalse(bad.passed)

    # --- gold_sql mode ---------------------------------------------------

    def test_gold_sql_pass_and_fail(self) -> None:
        task = self._base_task(gold_sql="SELECT id FROM t WHERE id = 1")
        self.assertTrue(
            self.verifier.verify(task, "SELECT id FROM t WHERE id = 1").passed
        )
        self.assertFalse(
            self.verifier.verify(task, "SELECT id FROM t WHERE id = 2").passed
        )

    # --- execution-only mode ---------------------------------------------

    def test_execution_only(self) -> None:
        task = self._base_task()
        self.assertTrue(
            self.verifier.verify(task, "SELECT id FROM t").passed
        )
        self.assertFalse(
            self.verifier.verify(task, "SELECT * FROM missing_table").passed
        )


if __name__ == "__main__":
    unittest.main()
