"""LiveSQLBench Base-Lite verifier. Assumption: `test_cases[*]` entries may use
`test_sql`/`test` and `expected`/`expected_result` interchangeably; the predicted
SQL is executed first for validation and rolled back before the test SELECT runs."""
from __future__ import annotations
import sqlite3
import shutil
import tempfile
import os
import time

from swarm_forge import VerifyResult
from harness import sql_utils


class LiveSQLBenchVerifier:
    """
    Verifies a predicted SQL string against a task's gold data.

    Priority:
      1. If task["test_cases"] is non-empty: run each test case against a fresh
         temp copy of task["db_path"] and require all to pass.
      2. Else if task["gold_sql"] is set: run the predicted SQL and the gold SQL
         on two fresh copies, compare result sets. Order-sensitive iff the gold
         SQL contains "ORDER BY" (case-insensitive).
      3. Else: fall back to execution-only check (ok == passed).
    """

    def __init__(self, *, timeout_s: int = 10) -> None:
        self.timeout_s = timeout_s

    def verify(self, task: dict, sql: str) -> VerifyResult:
        started = time.perf_counter()
        try:
            if task.get("test_cases"):
                return self._verify_with_test_cases(task, sql, started)
            if task.get("gold_sql"):
                return self._verify_with_gold(task, sql, started)
            return self._verify_execution_only(task, sql, started)
        except Exception as e:
            return VerifyResult(
                passed=False, rows=None, error=str(e), error_kind="runtime",
                latency_ms=(time.perf_counter() - started) * 1000.0,
            )

    def _verify_with_test_cases(
        self, task: dict, sql: str, started: float
    ) -> VerifyResult:
        db_path = task["db_path"]
        for i, tc in enumerate(task["test_cases"]):
            ok, err = self._run_one_case(db_path, sql, tc)
            if not ok:
                return VerifyResult(
                    passed=False, rows=None,
                    error=f"test_case[{i}]: {err}", error_kind="runtime",
                    latency_ms=(time.perf_counter() - started) * 1000.0,
                )
        return VerifyResult(
            passed=True, rows=None, error=None, error_kind=None,
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )

    def _run_one_case(
        self, db_path: str, sql: str, tc: dict
    ) -> tuple[bool, str | None]:
        tmp = tempfile.mktemp(suffix=".sqlite")
        shutil.copy2(db_path, tmp)
        conn = sqlite3.connect(tmp, timeout=self.timeout_s)
        try:
            setup = tc.get("setup")
            if setup:
                conn.executescript(setup)
            try:
                pred = conn.execute(sql)
                if pred.description is not None:
                    pred.fetchall()
                conn.rollback()
            except Exception as e:
                return False, f"predicted sql failed: {e}"

            test_sql = tc.get("test_sql") or tc.get("test")
            expected = tc.get("expected") or tc.get("expected_result") or []
            if test_sql:
                cur = conn.execute(test_sql)
                got = cur.fetchall()
                if not sql_utils.compare_result_sets(
                    [list(r) for r in got], [list(r) for r in expected]
                ):
                    return False, (
                        f"result mismatch (got {len(got)} rows, "
                        f"expected {len(expected)})"
                    )
            cleanup = tc.get("cleanup")
            if cleanup:
                conn.executescript(cleanup)
            return True, None
        finally:
            try:
                conn.close()
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def _verify_with_gold(
        self, task: dict, sql: str, started: float
    ) -> VerifyResult:
        gold = task["gold_sql"]
        db_path = task["db_path"]

        ok_p, rows_p, _, err_p = sql_utils.run_sql_on_copy(
            db_path, sql, timeout_s=self.timeout_s
        )
        if not ok_p:
            return VerifyResult(
                passed=False, rows=None, error=err_p, error_kind="runtime",
                latency_ms=(time.perf_counter() - started) * 1000.0,
            )
        ok_g, rows_g, _, err_g = sql_utils.run_sql_on_copy(
            db_path, gold, timeout_s=self.timeout_s
        )
        if not ok_g:
            return VerifyResult(
                passed=False, rows=rows_p, error=f"gold failed: {err_g}",
                error_kind="runtime",
                latency_ms=(time.perf_counter() - started) * 1000.0,
            )

        ordered = "order by" in gold.lower()
        passed = sql_utils.compare_result_sets(
            rows_p or [], rows_g or [], ordered=ordered
        )
        return VerifyResult(
            passed=passed, rows=rows_p,
            error=None if passed else "result mismatch",
            error_kind=None if passed else "runtime",
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )

    def _verify_execution_only(
        self, task: dict, sql: str, started: float
    ) -> VerifyResult:
        ok, rows, _, err = sql_utils.run_sql_on_copy(
            task["db_path"], sql, timeout_s=self.timeout_s
        )
        return VerifyResult(
            passed=ok, rows=rows, error=err,
            error_kind=None if ok else "runtime",
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )
