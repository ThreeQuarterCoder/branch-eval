"""Single-call baseline. Assumption: OpenRouterClient.chat accepts a messages
list with `temperature` and `max_tokens`; the prompt below is tuned for small
instruction-following models (Qwen-class) on SQLite text-to-SQL."""
from __future__ import annotations
from swarm_forge import OpenRouterClient
from harness import sql_utils

BASELINE_PROMPT = """### Role
You are an expert SQLite developer.

### Task
Given a SQLite database schema, write the SQL statement that correctly answers the question below.

### Database dialect
SQLite

### Schema
{schema}
{hkb}
### Question
{question}

### Output format
Return ONLY the raw SQL statement. No markdown fences. No explanations, comments, or preamble.

### SQL rules
- Target SQLite syntax (LIMIT, ||, IIF, strftime, ROUND).
- Only reference tables and columns present in the schema.
- Include ORDER BY when the question implies ordering.
- Include GROUP BY when aggregating per group.
- End the statement with a semicolon.

### Hint
{hint}

### SQL
"""

_HINT_QUERY = (
    "The task is a SELECT (Business-Intelligence) query. "
    "Produce exactly one SELECT statement."
)
_HINT_MGMT = (
    "The task is a DBA/CRUD task. "
    "Produce the single DML or DDL statement the question asks for "
    "(INSERT / UPDATE / DELETE / CREATE / ALTER / DROP)."
)


def _category_hint(category: str) -> str:
    if category and category.lower() == "management":
        return _HINT_MGMT
    return _HINT_QUERY


def run_baseline_task(
    task: dict,
    *,
    client: OpenRouterClient,
    verifier,
    run_meta: dict,
) -> dict:
    """
    Single-call baseline: one model call per task, verified with the shared verifier.
    Returns a dict matching swarm_sentinel.normalize_baseline's expectations.
    """
    prompt = BASELINE_PROMPT.format(
        schema=task["schema"],
        hkb=sql_utils.format_hkb(task.get("hkb", "")),
        question=task["question"],
        hint=_category_hint(task.get("category", "Query")),
    )
    try:
        chat = client.chat(
            [{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=1024,
        )
    except Exception as e:
        return {
            "task_id": task["task_id"], "sql": "", "passed": False,
            "error": str(e), "error_kind": "runtime",
            "calls": 1, "tokens_in": 0, "tokens_out": 0,
            "cost_usd": 0.0, "latency_ms": 0.0, "wallclock_s": 0.0,
        }
    sql = sql_utils.clean_sql(chat.content)
    v = verifier.verify(task, sql)
    return {
        "task_id": task["task_id"],
        "sql": sql,
        "passed": v.passed,
        "error": v.error,
        "error_kind": v.error_kind,
        "calls": 1,
        "tokens_in": chat.tokens_in,
        "tokens_out": chat.tokens_out,
        "cost_usd": chat.cost_usd,
        "latency_ms": chat.latency_ms,
        "wallclock_s": chat.latency_ms / 1000.0,
    }
