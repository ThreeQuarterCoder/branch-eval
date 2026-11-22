"""LiveSQLBench Base-Lite verifier. Assumption: `test_cases` may arrive as a
list of dicts (with any of the common key names), a list of strings, or a
list of pre-materialised row lists; the task-level `preprocess_sql` /
`clean_up_sql` scripts are used when present."""
from __future__ import annotations
import sqlite3
import shutil
import tempfile
import os
import time
from typing import Any

from swarm_forge import VerifyResult
from harness import sql_utils


def _iter_test_cases(task: dict) -> list[Any]:
    tcs = task.get("test_cases")
    if isinstance(tcs, list):
        return tcs
    if isinstance(tcs, dict):
        return list(tcs.values())
    if tcs:
        return [tcs]
    return []


def _first(d: dict, *keys: str) -> Any:
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return None


def _normalize_dict_case(tc: dict) -> dict:
    return {
        "test_sql": _first(tc, "test_sql", "test", "sql", "query", "select"),
        "expected": _first(tc, "expected", "expected_result", "expected_results",
                           "expected_output", "result", "rows"),
        "setup":    _first(tc, "setup", "preprocess_sql", "preprocess"),
        "cleanup":  _first(tc, "cleanup", "clean_up_sql", "clean_up"),
    }


class LiveSQLBenchVerifier:
    """
    Verifies a predicted SQL string against a task's gold data.

    Priority:
      1. If task["test_cases"] is non-empty: run each test case against a fresh
         temp copy of task["db_path"] (after the task-level preprocess) and
         require all to pass. Three shapes are accepted:
           a) list of dicts (normalized for common key names)
           b) list of strings (executed sequentially; any error = fail)
           c) list of row lists (treated as the expected rows for the
              predicted SQL's result set)
      2. Else if task["gold_sql"] is set: run predicted and gold SQL on fresh
         copies (both after the preprocess), compare result sets. Order-sensitive
         iff the gold SQL contains "ORDER BY" (case-insensitive).
      3. Else: fall back to execution-only check (ok == passed).
    """

    def __init__(self, *, timeout_s: int = 10) -> None:
        self.timeout_s = timeout_s

    def verify(self, task: dict, sql: str) -> VerifyResult:
        started = time.perf_counter()
        try:
            tcs = _iter_test_cases(task)
            if tcs:
                return self._verify_with_test_cases(task, sql, tcs, started)
            if task.get("gold_sql"):
                return self._verify_with_gold(task, sql, started)
            return self._verify_execution_only(task, sql, started)
        except Exception as e:
            return VerifyResult(
                passed=False, rows=None, error=str(e), error_kind="runtime",
                latency_ms=(time.perf_counter() - started) * 1000.0,
            )

    # --- test_cases mode -------------------------------------------------

    def _verify_with_test_cases(
        self, task: dict, sql: str, tcs: list[Any], started: float
    ) -> VerifyResult:
        first = tcs[0]
        if isinstance(first, (list, tuple)):
            return self._verify_against_expected_rows(task, sql, tcs, started)

        for i, raw in enumerate(tcs):
            if isinstance(raw, dict):
                case = _normalize_dict_case(raw)
                ok, err = self._run_dict_case(task, sql, case)
            elif isinstance(raw, str):
                ok, err = self._run_string_case(task, sql, raw)
            else:
                ok, err = False, f"unsupported test_case shape: {type(raw).__name__}"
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

    def _run_dict_case(
        self, task: dict, sql: str, case: dict
    ) -> tuple[bool, str | None]:
        db_path = task["db_path"]
        preprocess = case["setup"] or task.get("preprocess_sql") or ""
        cleanup = case["cleanup"] or task.get("clean_up_sql") or ""

        tmp = tempfile.mktemp(suffix=".sqlite")
        shutil.copy2(db_path, tmp)
        conn = sqlite3.connect(tmp, timeout=self.timeout_s)
        try:
            if preprocess:
                try:
                    conn.executescript(preprocess)
                except Exception as e:
                    return False, f"preprocess failed: {e}"

            try:
                pred = conn.execute(sql)
                if pred.description is not None:
                    pred.fetchall()
                conn.commit()
            except Exception as e:
                return False, f"predicted sql failed: {e}"

            test_sql = case["test_sql"]
            expected = case["expected"]
            if test_sql:
                try:
                    cur = conn.execute(test_sql)
                    got = cur.fetchall()
                except Exception as e:
                    return False, f"test_sql failed: {e}"
                if expected is not None:
                    got_list = [list(r) if isinstance(r, (list, tuple)) else r for r in got]
                    exp_list = [list(r) if isinstance(r, (list, tuple)) else r for r in expected]
                    if not sql_utils.compare_result_sets(got_list, exp_list):
                        return False, (
                            f"result mismatch (got {len(got)}, "
                            f"expected {len(expected)})"
                        )

            if cleanup:
                try:
                    conn.executescript(cleanup)
                except Exception:
                    pass
            return True, None
        finally:
            try:
                conn.close()
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def _run_string_case(
        self, task: dict, sql: str, test_sql: str
    ) -> tuple[bool, str | None]:
        db_path = task["db_path"]
        preprocess = task.get("preprocess_sql") or ""
        tmp = tempfile.mktemp(suffix=".sqlite")
        shutil.copy2(db_path, tmp)
        conn = sqlite3.connect(tmp, timeout=self.timeout_s)
        try:
            if preprocess:
                try:
                    conn.executescript(preprocess)
                except Exception as e:
                    return False, f"preprocess failed: {e}"
            try:
                pred = conn.execute(sql)
                if pred.description is not None:
                    pred.fetchall()
                conn.commit()
            except Exception as e:
                return False, f"predicted sql failed: {e}"
            try:
                conn.execute(test_sql).fetchall()
            except Exception as e:
                return False, f"test_sql failed: {e}"
            return True, None
        finally:
            try:
                conn.close()
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def _verify_against_expected_rows(
        self, task: dict, sql: str, expected_rows: list, started: float
    ) -> VerifyResult:
        preprocess = task.get("preprocess_sql") or ""
        ok, rows, _, err = sql_utils.run_sql_on_copy(
            task["db_path"], sql,
            timeout_s=self.timeout_s, setup_sql=preprocess,
        )
        if not ok:
            return VerifyResult(
                passed=False, rows=None, error=err, error_kind="runtime",
                latency_ms=(time.perf_counter() - started) * 1000.0,
            )
        passed = sql_utils.compare_result_sets(rows or [], expected_rows)
        return VerifyResult(
            passed=passed, rows=rows,
            error=None if passed else "result mismatch",
            error_kind=None if passed else "runtime",
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )

    # --- gold_sql mode ---------------------------------------------------

    def _verify_with_gold(
        self, task: dict, sql: str, started: float
    ) -> VerifyResult:
        gold = task["gold_sql"]
        preprocess = task.get("preprocess_sql") or ""

        ok_p, rows_p, _, err_p = sql_utils.run_sql_on_copy(
            task["db_path"], sql,
            timeout_s=self.timeout_s, setup_sql=preprocess,
        )
        if not ok_p:
            return VerifyResult(
                passed=False, rows=None, error=err_p, error_kind="runtime",
                latency_ms=(time.perf_counter() - started) * 1000.0,
            )
        ok_g, rows_g, _, err_g = sql_utils.run_sql_on_copy(
            task["db_path"], gold,
            timeout_s=self.timeout_s, setup_sql=preprocess,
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
        preprocess = task.get("preprocess_sql") or ""
        ok, rows, _, err = sql_utils.run_sql_on_copy(
            task["db_path"], sql,
            timeout_s=self.timeout_s, setup_sql=preprocess,
        )
        return VerifyResult(
            passed=ok, rows=rows, error=err,
            error_kind=None if ok else "runtime",
            latency_ms=(time.perf_counter() - started) * 1000.0,
        )
