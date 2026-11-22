"""Tests for harness.sql_utils."""
import unittest

from harness import sql_utils


class TestCleanSql(unittest.TestCase):
    def test_strips_fence(self) -> None:
        raw = "```sql\nSELECT 1 FROM t;\n```"
        self.assertEqual(sql_utils.clean_sql(raw), "SELECT 1 FROM t")

    def test_strips_trailing_semicolon(self) -> None:
        self.assertEqual(sql_utils.clean_sql("SELECT 1;"), "SELECT 1")

    def test_keeps_semicolon_with_begin(self) -> None:
        raw = "BEGIN; SELECT 1;"
        self.assertEqual(sql_utils.clean_sql(raw), "BEGIN; SELECT 1;")


class TestCompareResultSets(unittest.TestCase):
    def test_set_equality_ignores_order(self) -> None:
        a = [(1, "x"), (2, "y")]
        b = [(2, "y"), (1, "x")]
        self.assertTrue(sql_utils.compare_result_sets(a, b, ordered=False))

    def test_ordered_respects_sequence(self) -> None:
        a = [(1,), (2,)]
        b = [(2,), (1,)]
        self.assertFalse(sql_utils.compare_result_sets(a, b, ordered=True))
        self.assertTrue(sql_utils.compare_result_sets(a, a, ordered=True))


class TestFormatHkb(unittest.TestCase):
    def test_empty(self) -> None:
        self.assertEqual(sql_utils.format_hkb(""), "")

    def test_non_empty(self) -> None:
        out = sql_utils.format_hkb("some note")
        self.assertIn("Historical notes:", out)
        self.assertIn("some note", out)


if __name__ == "__main__":
    unittest.main()
