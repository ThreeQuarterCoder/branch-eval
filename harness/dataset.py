"""Dataset loader. Assumption: `data_root/schema.json`, if present, is a dict mapping
`db_id` -> DDL string; unknown db_ids fall back to live introspection."""
from __future__ import annotations
import json
from pathlib import Path

from swarm_forge import introspect, render_schema


def _collect_rows(data_file: Path) -> list[dict]:
    if data_file.suffix == ".jsonl":
        rows: list[dict] = []
        with open(data_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
        return rows
    with open(data_file, "r", encoding="utf-8") as f:
        loaded = json.load(f)
    if isinstance(loaded, list):
        return list(loaded)
    if isinstance(loaded, dict):
        for key in ("data", "tasks", "examples"):
            if isinstance(loaded.get(key), list):
                return list(loaded[key])
        return [loaded]
    raise ValueError(f"unexpected JSON shape in {data_file}")


def load_tasks(data_root: str, *, limit: int | None = None) -> list[dict]:
    """
    Load LiveSQLBench Base-Lite SQLite tasks from a directory.

    Expected layout under data_root:
      - one or more *.jsonl or *.json files
      - a dbs/ subdirectory containing <db_id>.sqlite files
      - optionally a schema.json mapping db_id -> DDL string
    """
    root = Path(data_root)
    if not root.is_dir():
        raise FileNotFoundError(f"dataset root not found: {data_root}")

    jsonl_candidates = sorted(root.rglob("*.jsonl"))
    json_candidates = sorted(root.rglob("*.json"))
    if jsonl_candidates:
        data_file = jsonl_candidates[0]
    elif json_candidates:
        data_file = json_candidates[0]
    else:
        raise FileNotFoundError(f"no *.jsonl or *.json under {data_root}")

    if (root / "dbs").is_dir():
        db_root = root / "dbs"
    elif any(root.rglob("*.sqlite")):
        db_root = root
    else:
        raise FileNotFoundError(f"no *.sqlite files under {data_root}")

    schema_path = root / "schema.json"
    schema_map: dict[str, str] = {}
    if schema_path.exists():
        with open(schema_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            schema_map = {str(k): str(v) for k, v in raw.items()}

    schema_cache: dict[str, str] = {}

    def _schema_for(db_id: str, db_path: Path) -> str:
        if db_id in schema_cache:
            return schema_cache[db_id]
        if db_id in schema_map:
            text = schema_map[db_id]
        else:
            text = render_schema(introspect(str(db_path)))
        schema_cache[db_id] = text
        return text

    rows = _collect_rows(data_file)
    tasks: list[dict] = []
    for idx, row in enumerate(rows):
        raw_id = row.get("question_id") or row.get("id")
        task_id = str(raw_id) if raw_id is not None else str(idx)

        raw_db_id = row.get("db_id") or row.get("db")
        if not raw_db_id:
            candidate = row.get("db_path") or ""
            raw_db_id = Path(str(candidate)).name.removesuffix(".sqlite")
        db_id = str(raw_db_id) if raw_db_id else ""
        if not db_id:
            raise FileNotFoundError(
                f"task {task_id!r} in {data_file} has no db_id/db/db_path"
            )

        db_path = db_root / f"{db_id}.sqlite"
        if not db_path.exists():
            raise FileNotFoundError(
                f"missing database file for db_id={db_id!r}: {db_path}"
            )

        tasks.append({
            "task_id": task_id,
            "question": row.get("question", ""),
            "schema": _schema_for(db_id, db_path),
            "db_path": str(db_path),
            "hkb": row.get("evidence") or "",
            "dialect": "sqlite",
            "gold_sql": row.get("SQL"),
            "test_cases": row.get("test_cases") or [],
        })

    if limit is not None:
        tasks = tasks[:limit]

    print(f"Loaded {len(tasks)} tasks from {data_file}")
    return tasks
