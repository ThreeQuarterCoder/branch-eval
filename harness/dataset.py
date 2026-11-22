"""Dataset loader. Assumption: LiveSQLBench SQLite releases nest per-DB
directories containing a SQLite file, and a single `*sqlite*.jsonl` at the
root carries one task per line. The loader searches recursively for both."""
from __future__ import annotations
import json
import sqlite3
import sys
from pathlib import Path

from swarm_forge import introspect, render_schema


def _find_data_files(root: Path) -> list[Path]:
    for pat in ("*sqlite*.jsonl", "*sqlite*.json", "*.jsonl", "*.json"):
        hits = sorted(root.rglob(pat))
        if hits:
            return hits
    return []


def _load_rows_from_file(path: Path) -> list[dict]:
    if path.suffix == ".jsonl":
        rows: list[dict] = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        return rows
    with open(path, "r", encoding="utf-8") as f:
        loaded = json.load(f)
    if isinstance(loaded, list):
        return list(loaded)
    if isinstance(loaded, dict):
        for k in ("data", "tasks", "examples"):
            v = loaded.get(k)
            if isinstance(v, list):
                return list(v)
        return [loaded]
    return []


def _looks_like_task(row: dict) -> bool:
    return any(
        row.get(k) for k in
        ("instance_id", "question_id", "selected_database", "db_id", "query", "question")
    )


def _index_databases(root: Path) -> dict[str, Path]:
    """db_name -> sqlite_path. Shortest path wins. Indexed under stem, parent
    dir name, and stem with common suffixes stripped, case-insensitive."""
    index: dict[str, Path] = {}

    def _put(name: str, path: Path) -> None:
        if not name:
            return
        if name not in index:
            index[name] = path
        if name.lower() not in index:
            index[name.lower()] = path

    sqlites = list(root.rglob("*.sqlite")) + list(root.rglob("*.db"))
    sqlites.sort(key=lambda p: len(p.parts))
    for p in sqlites:
        _put(p.stem, p)
        _put(p.parent.name, p)
        if len(p.parts) >= 2:
            _put(p.parent.parent.name, p)
        stem = p.stem
        for suffix in ("_db", "_sqlite", "-db", "-sqlite"):
            if stem.endswith(suffix) and len(stem) > len(suffix):
                _put(stem[: -len(suffix)], p)
    return index


def _read_schema_from_sqlite(db_path: Path) -> str:
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.execute(
            "SELECT name, sql FROM sqlite_master "
            "WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%'"
        )
        return "\n".join(
            (ddl.strip() + ";") for _, ddl in cur.fetchall() if ddl
        )
    finally:
        conn.close()


def _schema_for(db_path: Path, cache: dict[str, str]) -> str:
    key = str(db_path)
    if key in cache:
        return cache[key]
    try:
        text = render_schema(introspect(key))
    except Exception:
        text = _read_schema_from_sqlite(db_path)
    if not text:
        text = _read_schema_from_sqlite(db_path)
    cache[key] = text
    return text


def load_tasks(data_root: str, *, limit: int | None = None) -> list[dict]:
    """
    Load LiveSQLBench Base-Lite SQLite tasks. Handles arbitrary nested layouts:
    discovers `*.jsonl` data files anywhere under `data_root` and matches each
    task's `selected_database` to a SQLite file found anywhere under `data_root`.
    """
    root = Path(data_root)
    if not root.is_dir():
        raise FileNotFoundError(f"dataset root not found: {data_root}")

    data_files = _find_data_files(root)
    if not data_files:
        raise FileNotFoundError(
            f"no *.jsonl or *.json files under {data_root}"
        )

    db_index = _index_databases(root)
    if not db_index:
        raise FileNotFoundError(
            f"no *.sqlite or *.db files under {data_root}"
        )

    schema_cache: dict[str, str] = {}
    tasks: list[dict] = []
    skipped: list[str] = []

    for data_file in data_files:
        for row in _load_rows_from_file(data_file):
            if not isinstance(row, dict) or not _looks_like_task(row):
                continue

            task_id = str(
                row.get("instance_id")
                or row.get("question_id")
                or row.get("id")
                or len(tasks)
            )
            db_name = str(
                row.get("selected_database")
                or row.get("db_id")
                or row.get("db")
                or row.get("database")
                or ""
            )
            db_path = db_index.get(db_name) or db_index.get(db_name.lower())
            if db_path is None:
                skipped.append(f"{task_id}:{db_name!r}")
                continue

            question = row.get("query") or row.get("question") or ""
            gold_sql = (
                row.get("sol_sql") or row.get("SQL")
                or row.get("gold_sql")
            )
            hkb_raw = (
                row.get("external_knowledge") or row.get("evidence")
                or row.get("hkb") or ""
            )
            if isinstance(hkb_raw, list):
                hkb = "\n".join(str(x) for x in hkb_raw)
            elif isinstance(hkb_raw, dict):
                hkb = json.dumps(hkb_raw, ensure_ascii=False)
            else:
                hkb = str(hkb_raw) if hkb_raw else ""

            tasks.append({
                "task_id": task_id,
                "question": question,
                "schema": _schema_for(db_path, schema_cache),
                "db_path": str(db_path),
                "hkb": hkb,
                "dialect": "sqlite",
                "gold_sql": gold_sql,
                "test_cases": row.get("test_cases") or [],
                "category": row.get("category", "Query"),
                "preprocess_sql": row.get("preprocess_sql") or "",
                "clean_up_sql": row.get("clean_up_sql") or "",
                "difficulty": row.get("difficulty_tier") or "",
            })

    if skipped:
        print(
            f"WARNING: {len(skipped)} tasks skipped (database not found): "
            f"{skipped[:3]}{'...' if len(skipped) > 3 else ''}",
            file=sys.stderr,
        )

    if limit is not None:
        tasks = tasks[:limit]

    print(f"Loaded {len(tasks)} tasks from {data_files[0]}")
    return tasks
