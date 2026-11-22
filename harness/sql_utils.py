"""Small SQL helpers shared by the baseline and the verifier."""
import re
import sqlite3
import shutil
import tempfile
import os


def clean_sql(text: str) -> str:
    """Mirror of swarm_forge's internal clean_sql. Strips fences and trailing semicolon."""
    s = text.strip()
    fence_match = re.match(r"^```(?:sql)?\s*\n(.*?)\n```\s*$", s, re.DOTALL)
    if fence_match:
        s = fence_match.group(1).strip()
    if s.endswith(";") and "BEGIN" not in s.upper():
        s = s[:-1].rstrip()
    return s


def run_sql_on_copy(
    db_path: str, sql: str, *, timeout_s: int = 10
) -> tuple[bool, list | None, int | None, str | None]:
    """
    Execute sql against a temp copy of db_path.
    Returns (ok, rows, rowcount, error). rows is None for non-SELECT.
    Never mutates the original database file.
    """
    tmp = tempfile.mktemp(suffix=".sqlite")
    shutil.copy2(db_path, tmp)
    conn = sqlite3.connect(tmp, timeout=timeout_s)
    try:
        cur = conn.execute(sql)
        if cur.description is not None:
            rows = cur.fetchall()
            return True, rows, None, None
        return True, None, cur.rowcount, None
    except Exception as e:
        return False, None, None, str(e)
    finally:
        try:
            conn.close()
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass


def compare_result_sets(a: list, b: list, *, ordered: bool = False) -> bool:
    """
    Compare two result lists.
    - ordered=False: set equality on stringified tuples.
    - ordered=True: exact sequence equality.
    """
    if ordered:
        return [tuple(map(str, r)) for r in a] == [tuple(map(str, r)) for r in b]
    key = lambda r: tuple(map(str, r))  # noqa: E731
    return sorted(map(key, a)) == sorted(map(key, b))


def format_hkb(hkb: str) -> str:
    if not hkb:
        return ""
    return f"\nHistorical notes:\n{hkb}\n"


def summarize_verify(passed: bool, rows: list | None, error: str | None) -> str:
    if passed:
        n = len(rows) if rows is not None else 0
        return f"PASS ({n} rows)" if rows is not None else "PASS"
    if error:
        return f"FAIL ({error})"
    return "FAIL"
